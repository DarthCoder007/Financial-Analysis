"""Buy/sell/dividend log of one device (table portfolio_transactions).

A buy or sell changes the position in the same database transaction. Editing a position directly
(PUT/DELETE /portfolio/{symbol}) stays possible and is not logged: the next entry starts from the
position as it is then.
"""

import asyncio
import math
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.disclaimer import get_disclaimer
from app.core.errors import AppError, ErrorCode, ValidationAppError
from app.db.models import PortfolioPositionRow, PortfolioTransactionRow
from app.domain import ledger
from app.domain.ledger import Holding, InsufficientQuantityError
from app.domain.symbols import Symbol, parse_symbol
from app.portfolio.service import PortfolioService
from app.schemas.backup import BackupTransaction
from app.schemas.portfolio import (
    MAX_QUANTITY,
    MAX_TRANSACTIONS,
    Transaction,
    TransactionInput,
    TransactionKind,
    TransactionLog,
    TransactionTotal,
)

TZ_TR = ZoneInfo("Europe/Istanbul")
RATIO_DECIMALS = 6
# Not by id alone: a restored backup adds older entries after newer ones.
NEWEST_FIRST = (
    PortfolioTransactionRow.executed_on.desc(),
    PortfolioTransactionRow.created_at.desc(),
    PortfolioTransactionRow.id.desc(),
)


class TransactionNotFoundError(AppError):
    status_code = 404
    code = ErrorCode.NOT_FOUND


def _rejected(reason: str, message: str, **details: object) -> ValidationAppError:
    return ValidationAppError(message, details={"reason": reason, **details})


@dataclass(frozen=True, slots=True)
class _Entry:
    device_id: str
    symbol: str
    body: TransactionInput
    executed_on: date
    currency: str
    max_positions: int
    at: datetime


class TransactionRepository:
    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession]) -> None:
        self._sessionmaker = sessionmaker

    async def list(
        self, device_id: str, symbol: str | None = None
    ) -> list[PortfolioTransactionRow]:
        """Newest first."""
        row = PortfolioTransactionRow
        stmt = select(row).where(row.device_id == device_id)
        if symbol is not None:
            stmt = stmt.where(row.symbol == symbol)
        async with self._sessionmaker() as session:
            rows = await session.scalars(stmt.order_by(*NEWEST_FIRST))
            return list(rows.all())

    async def positions(self, device_id: str) -> dict[str, Holding]:
        stmt = select(PortfolioPositionRow).where(PortfolioPositionRow.device_id == device_id)
        async with self._sessionmaker() as session:
            rows = (await session.scalars(stmt)).all()
        return {r.symbol: Holding(r.quantity, r.average_cost) for r in rows}

    async def record(self, entry: _Entry) -> None:
        async with self._sessionmaker() as session, session.begin():
            await _check_room(session, entry.device_id)
            position = await _position(session, entry.device_id, entry.symbol)
            before = _holding(position)
            last = await _last_trade(session, entry.device_id, entry.symbol)
            body = entry.body
            if body.kind is TransactionKind.DIVIDEND:
                if before is None and last is None:
                    raise _rejected("no_position", "The asset is not in the portfolio")
            elif last is not None and entry.executed_on < last.executed_on:
                raise _rejected(
                    "out_of_order",
                    "Buys and sells must be entered in date order",
                    last_date=last.executed_on.isoformat(),
                )
            row = _row(
                entry.device_id,
                entry.symbol,
                body,
                before,
                executed_on=entry.executed_on,
                currency=entry.currency,
                at=entry.at,
            )
            if body.kind is not TransactionKind.DIVIDEND:
                await _apply(session, entry, position, _after(row))
            session.add(row)

    async def undo(
        self, device_id: str, transaction_id: int, *, max_positions: int, at: datetime
    ) -> str:
        """Removes an entry and restores the position it changed; returns the symbol."""
        async with self._sessionmaker() as session, session.begin():
            row = await session.get(PortfolioTransactionRow, transaction_id)
            if row is None or row.device_id != device_id:
                raise TransactionNotFoundError("Transaction not found")
            if row.kind != TransactionKind.DIVIDEND:
                position = await _position(session, device_id, row.symbol)
                last = await _last_trade(session, device_id, row.symbol)
                if last is None or last.id != row.id:
                    raise _rejected("not_latest", "Only the latest buy or sell can be undone")
                if not _same(_holding(position), _after(row)):
                    raise _rejected("position_changed", "The position was edited afterwards")
                entry = _Undo(device_id, row.symbol, max_positions, at)
                await _apply(session, entry, position, _before(row))
            symbol = row.symbol
            await session.execute(
                delete(PortfolioTransactionRow).where(PortfolioTransactionRow.id == transaction_id)
            )
            return symbol


@dataclass(frozen=True, slots=True)
class _Undo:
    device_id: str
    symbol: str
    max_positions: int
    at: datetime


def _row(
    device_id: str,
    symbol: str,
    body: TransactionInput,
    before: Holding | None,
    *,
    executed_on: date,
    currency: str,
    at: datetime,
) -> PortfolioTransactionRow:
    """The log entry with everything that follows from the position it starts from."""
    quantity, price = body.quantity or 0.0, body.price or 0.0
    after, realized = before, None
    if body.kind is TransactionKind.BUY:
        after = ledger.buy(before, quantity, price)
        if after.quantity > MAX_QUANTITY:
            raise _rejected("quantity_limit", "The position would be too large")
    elif body.kind is TransactionKind.SELL:
        try:
            sale = ledger.sell(before, quantity, price)
        except InsufficientQuantityError:
            raise _rejected(
                "insufficient_quantity",
                "More is sold than is held",
                available=before.quantity if before else 0,
            ) from None
        after, realized = sale.remaining, sale.realized
    return PortfolioTransactionRow(
        device_id=device_id,
        symbol=symbol,
        kind=body.kind.value,
        executed_on=executed_on,
        currency=currency,
        quantity=body.quantity,
        price=body.price,
        amount=ledger.amount(quantity, price) if body.amount is None else body.amount,
        realized_pnl=realized,
        quantity_before=before.quantity if before else None,
        average_cost_before=before.average_cost if before else None,
        quantity_after=after.quantity if after else None,
        average_cost_after=after.average_cost if after else None,
        created_at=at,
    )


# ── backup ───────────────────────────────────────────
def to_backup(row: PortfolioTransactionRow) -> BackupTransaction:
    dividend = row.kind == TransactionKind.DIVIDEND
    return BackupTransaction(
        symbol=row.symbol,
        kind=TransactionKind(row.kind),
        quantity=row.quantity,
        price=row.price,
        amount=row.amount if dividend else None,
        executed_on=row.executed_on,
        currency=row.currency,
        quantity_before=row.quantity_before,
        average_cost_before=row.average_cost_before,
        created_at=row.created_at,
    )


def missing_rows(
    device_id: str,
    entries: Iterable[tuple[str, BackupTransaction]],
    known: Iterable[PortfolioTransactionRow],
    *,
    today: date,
) -> list[PortfolioTransactionRow]:
    """Entries (canonical symbol, newest first) of a backup that the log does not have, oldest
    first. Equal entries are counted, so that a file never adds what is there already."""
    left = Counter(_identity(r) for r in known)
    rows: list[PortfolioTransactionRow] = []
    for symbol, entry in entries:
        if entry.executed_on > today:
            raise _rejected("invalid_transaction", "The backup contains a future transaction")
        before = _pair(entry.quantity_before, entry.average_cost_before)
        try:
            row = _row(
                device_id,
                symbol,
                entry,
                before,
                executed_on=entry.executed_on,
                currency=entry.currency,
                at=entry.created_at,
            )
        except ValidationAppError:
            raise _rejected(
                "invalid_transaction", "The backup contains an impossible transaction"
            ) from None
        key = _identity(row)
        if left[key] > 0:
            left[key] -= 1
        else:
            rows.append(row)
    return rows[::-1]


def _identity(row: PortfolioTransactionRow) -> tuple[object, ...]:
    return (
        row.symbol,
        row.kind,
        row.executed_on,
        row.quantity,
        row.price,
        row.amount,
        row.created_at,
    )


async def _position(
    session: AsyncSession, device_id: str, symbol: str
) -> PortfolioPositionRow | None:
    return await session.get(PortfolioPositionRow, (device_id, symbol), with_for_update=True)


async def _last_trade(
    session: AsyncSession, device_id: str, symbol: str
) -> PortfolioTransactionRow | None:
    row = PortfolioTransactionRow
    stmt = (
        select(row)
        .where(
            row.device_id == device_id,
            row.symbol == symbol,
            row.kind != TransactionKind.DIVIDEND.value,
        )
        .order_by(*NEWEST_FIRST)
        .limit(1)
    )
    found: PortfolioTransactionRow | None = await session.scalar(stmt)
    return found


async def _check_room(session: AsyncSession, device_id: str) -> None:
    count = await session.scalar(
        select(func.count())
        .select_from(PortfolioTransactionRow)
        .where(PortfolioTransactionRow.device_id == device_id)
    )
    if int(count or 0) >= MAX_TRANSACTIONS:
        raise _rejected("log_full", "The transaction log is full", max_items=MAX_TRANSACTIONS)


async def _apply(
    session: AsyncSession,
    entry: _Entry | _Undo,
    position: PortfolioPositionRow | None,
    after: Holding | None,
) -> None:
    if after is None:
        if position is not None:
            await session.delete(position)
        return
    if position is None:
        count = await session.scalar(
            select(func.count())
            .select_from(PortfolioPositionRow)
            .where(PortfolioPositionRow.device_id == entry.device_id)
        )
        if int(count or 0) >= entry.max_positions:
            raise ValidationAppError(
                f"Portfolio is full ({entry.max_positions} items)",
                details={"max_items": entry.max_positions, "list": "portfolio"},
            )
        position = PortfolioPositionRow(
            device_id=entry.device_id, symbol=entry.symbol, created_at=entry.at
        )
        session.add(position)
    position.quantity, position.average_cost = after.quantity, after.average_cost
    position.updated_at = entry.at


def _holding(row: PortfolioPositionRow | None) -> Holding | None:
    return None if row is None else Holding(row.quantity, row.average_cost)


def _pair(quantity: float | None, cost: float | None) -> Holding | None:
    return None if quantity is None or cost is None else Holding(quantity, cost)


def _before(row: PortfolioTransactionRow) -> Holding | None:
    return _pair(row.quantity_before, row.average_cost_before)


def _after(row: PortfolioTransactionRow) -> Holding | None:
    return _pair(row.quantity_after, row.average_cost_after)


def _same(a: Holding | None, b: Holding | None) -> bool:
    if a is None or b is None:
        return a is b
    return math.isclose(a.quantity, b.quantity, rel_tol=1e-9) and math.isclose(
        a.average_cost, b.average_cost, rel_tol=1e-9
    )


class TransactionService:
    def __init__(
        self,
        repo: TransactionRepository,
        *,
        portfolio: PortfolioService,
        max_positions: int,
        clock: Callable[[], datetime],
        lock: asyncio.Lock,
    ) -> None:
        self._repo = repo
        self._portfolio = portfolio
        self._max_positions = max_positions
        self._clock = clock
        self._lock = lock  # read-modify-write of a position; shared with the restore of a backup

    async def log(
        self, device_id: str, symbol: Symbol | None = None, *, limit: int = 200
    ) -> TransactionLog:
        key = symbol.canonical if symbol else None
        rows = await self._repo.list(device_id, key)
        positions = await self._repo.positions(device_id)
        removable = _removable(rows, positions)
        return TransactionLog(
            symbol=key,
            transactions=[_transaction(r, r.id in removable) for r in rows[:limit]],
            count=len(rows),
            totals=_totals(rows),
            disclaimer=get_disclaimer(),
        )

    async def record(self, device_id: str, body: TransactionInput) -> TransactionLog:
        symbol = parse_symbol(body.symbol)
        now = self._clock()
        today = now.astimezone(TZ_TR).date()
        executed_on = body.executed_on or today
        if executed_on > today:
            raise _rejected("future_date", "The date is in the future", today=today.isoformat())
        if body.kind is TransactionKind.BUY:
            await self._portfolio.ensure_can_add(device_id, symbol)
        currency = await self._portfolio.currency(symbol)
        async with self._lock:
            await self._repo.record(
                _Entry(
                    device_id=device_id,
                    symbol=symbol.canonical,
                    body=body,
                    executed_on=executed_on,
                    currency=currency,
                    max_positions=self._max_positions,
                    at=now,
                )
            )
        self._portfolio.follow(symbol)
        return await self.log(device_id, symbol)

    async def undo(self, device_id: str, transaction_id: int) -> TransactionLog:
        async with self._lock:
            symbol = await self._repo.undo(
                device_id, transaction_id, max_positions=self._max_positions, at=self._clock()
            )
        return await self.log(device_id, parse_symbol(symbol))


def _removable(rows: Sequence[PortfolioTransactionRow], positions: dict[str, Holding]) -> set[int]:
    """Dividends always; of the buys and sells of an asset the latest, if the position is still
    the one it left behind."""
    found = {r.id for r in rows if r.kind == TransactionKind.DIVIDEND}
    latest: dict[str, PortfolioTransactionRow] = {}
    for r in rows:  # newest first
        if r.kind != TransactionKind.DIVIDEND:
            latest.setdefault(r.symbol, r)
    found |= {r.id for r in latest.values() if _same(positions.get(r.symbol), _after(r))}
    return found


def _transaction(row: PortfolioTransactionRow, removable: bool) -> Transaction:
    ratio = None
    if row.kind == TransactionKind.SELL and row.price is not None and row.average_cost_before:
        ratio = round(row.price / row.average_cost_before - 1, RATIO_DECIMALS)
    return Transaction(
        id=row.id,
        symbol=row.symbol,
        kind=TransactionKind(row.kind),
        executed_on=row.executed_on,
        currency=row.currency,
        quantity=row.quantity,
        price=row.price,
        amount=row.amount,
        realized_pnl=row.realized_pnl,
        realized_pnl_ratio=ratio,
        quantity_after=row.quantity_after or 0.0,
        average_cost_after=row.average_cost_after,
        removable=removable,
        created_at=row.created_at,
    )


def _totals(rows: Sequence[PortfolioTransactionRow]) -> list[TransactionTotal]:
    return [
        TransactionTotal(
            currency=currency,
            realized_pnl=ledger.total(
                [r.realized_pnl for r in rows if r.currency == currency and r.realized_pnl]
            ),
            dividends=ledger.total(
                [
                    r.amount
                    for r in rows
                    if r.currency == currency and r.kind == TransactionKind.DIVIDEND
                ]
            ),
        )
        for currency in sorted({r.currency for r in rows})
    ]
