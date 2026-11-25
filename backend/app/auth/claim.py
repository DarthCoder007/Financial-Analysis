"""Moves the guest data of a device to an account, without listing anything twice.

- Watchlist, price alerts, log: what the account has already is dropped, the rest moves as it is
  (same ids, dates and badges).
- Positions: a symbol only the guest holds moves with its log. The same position in both is kept
  once. With another quantity or cost nothing can be added up safely (one holding entered twice, or
  two holdings?): the account's stays, the guest's and its log stay on the device.
- Digests are derived data: the account's own wins.

Everything happens in one database transaction, and repeating it changes nothing.
"""

import asyncio
import math
from collections import Counter
from collections.abc import Sequence, Sized
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Delete, Update, delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.models import (
    MorningDigestRow,
    PortfolioPositionRow,
    PortfolioTransactionRow,
    PriceAlertRow,
    WatchlistItemRow,
)
from app.domain.owners import user_owner
from app.schemas.auth import GuestClaimResult
from app.schemas.backup import BACKUP_MAX_ITEMS
from app.schemas.portfolio import MAX_TRANSACTIONS

# The merged lists may exceed the limits for adding items (nothing is lost), but not what a backup
# can hold: the rest stays on the device.
MAX_ITEMS = BACKUP_MAX_ITEMS


class GuestClaimService:
    def __init__(
        self, sessionmaker: async_sessionmaker[AsyncSession], *, lock: asyncio.Lock
    ) -> None:
        self._sessionmaker = sessionmaker
        self._lock = lock  # positions and log belong together (see TransactionService)

    async def claim(self, user_id: str, device_id: str) -> GuestClaimResult:
        async with self._lock, self._sessionmaker() as session, session.begin():
            move = _Move(session, device_id, user_id)
            watchlist = await _watchlist(move)
            positions, conflicts = await _positions(move)
            transactions = await _transactions(move, conflicts)
            alerts = await _price_alerts(move)
            await _digests(move)
        return GuestClaimResult(
            watchlist_added=watchlist.added,
            watchlist_kept=watchlist.kept,
            positions_added=positions.added,
            positions_kept=positions.kept,
            positions_conflicting=conflicts,
            transactions_added=transactions.added,
            transactions_kept=transactions.kept,
            price_alerts_added=alerts.added,
            price_alerts_kept=alerts.kept,
        )


@dataclass(frozen=True, slots=True)
class _Count:
    added: int
    kept: int


@dataclass(frozen=True, slots=True)
class _Move:
    session: AsyncSession
    device_id: str
    user_id: str

    @property
    def account(self) -> str:
        return user_owner(self.user_id)

    @property
    def target(self) -> dict[str, str]:
        return {"device_id": self.account, "user_id": self.user_id}

    async def run(self, stmt: Update | Delete) -> None:
        await self.session.execute(stmt.execution_options(synchronize_session=False))


async def _watchlist(m: _Move) -> _Count:
    row = WatchlistItemRow
    of_guest = row.device_id == m.device_id
    stmt = select(row).where(of_guest).order_by(row.added_at.desc())
    rows = (await m.session.scalars(stmt)).all()
    own = (await m.session.scalars(select(row).where(row.device_id == m.account))).all()
    mine = {r.symbol: r for r in own}
    both = [r for r in rows if r.symbol in mine]
    for r in both:
        # Followed since the earlier date; a disclosure opened on either side has been seen.
        kept = mine[r.symbol]
        kept.added_at = min(kept.added_at, r.added_at)
        kept.kap_seen_at = _latest(kept.kap_seen_at, r.kap_seen_at)
    new = [r.symbol for r in rows if r.symbol not in mine][: _room(MAX_ITEMS, mine)]
    await m.run(update(row).where(of_guest, row.symbol.in_(new)).values(**m.target))
    await m.run(delete(row).where(of_guest, row.symbol.in_([r.symbol for r in both])))
    return _Count(len(new), len(both))


async def _positions(m: _Move) -> tuple[_Count, list[str]]:
    """Also returns the symbols whose position stays on the device."""
    row = PortfolioPositionRow
    of_guest = row.device_id == m.device_id
    stmt = select(row).where(of_guest).order_by(row.created_at.desc())
    rows = (await m.session.scalars(stmt)).all()
    own = (await m.session.scalars(select(row).where(row.device_id == m.account))).all()
    mine = {r.symbol: r for r in own}
    same = [r for r in rows if r.symbol in mine and _equal(r, mine[r.symbol])]
    for r in same:
        kept = mine[r.symbol]
        kept.created_at = min(kept.created_at, r.created_at)
        kept.alerts_seen_at = _latest(kept.alerts_seen_at, r.alerts_seen_at)
    new = [r.symbol for r in rows if r.symbol not in mine][: _room(MAX_ITEMS, mine)]
    gone = {*new, *(r.symbol for r in same)}
    await m.run(update(row).where(of_guest, row.symbol.in_(new)).values(**m.target))
    await m.run(delete(row).where(of_guest, row.symbol.in_([r.symbol for r in same])))
    return _Count(len(new), len(same)), sorted(r.symbol for r in rows if r.symbol not in gone)


async def _transactions(m: _Move, conflicts: Sequence[str]) -> _Count:
    """The same trade entered on both sides is one trade, whenever it was typed in. Equal trades
    of one side are counted: two of them stay two."""
    row = PortfolioTransactionRow
    of_guest = row.device_id == m.device_id
    stmt = select(row).where(of_guest, row.symbol.not_in(conflicts)).order_by(row.id)
    rows = (await m.session.scalars(stmt)).all()
    mine = (await m.session.scalars(select(row).where(row.device_id == m.account))).all()
    known = Counter(_trade(r) for r in mine)
    new: list[int] = []
    kept: list[int] = []
    for r in rows:
        key = _trade(r)
        if known[key] > 0:
            known[key] -= 1
            kept.append(r.id)
        else:
            new.append(r.id)
    new = new[: _room(MAX_TRANSACTIONS, mine)]
    await m.run(update(row).where(of_guest, row.id.in_(new)).values(**m.target))
    await m.run(delete(row).where(of_guest, row.id.in_(kept)))
    return _Count(len(new), len(kept))


async def _price_alerts(m: _Move) -> _Count:
    """Rows keep their id: phones remember which alerts they have shown."""
    row = PriceAlertRow
    of_guest = row.device_id == m.device_id
    rows = (await m.session.scalars(select(row).where(of_guest).order_by(row.id.desc()))).all()
    mine = (await m.session.scalars(select(row).where(row.device_id == m.account))).all()
    waiting = {_condition(r) for r in mine if r.triggered_at is None}
    kept = [r.id for r in rows if r.triggered_at is None and _condition(r) in waiting]
    new = [r.id for r in rows if r.id not in kept][: _room(MAX_ITEMS, mine)]
    await m.run(update(row).where(of_guest, row.id.in_(new)).values(**m.target))
    await m.run(delete(row).where(of_guest, row.id.in_(kept)))
    return _Count(len(new), len(kept))


async def _digests(m: _Move) -> None:
    row = MorningDigestRow
    of_guest = row.device_id == m.device_id
    own = (await m.session.scalars(select(row.date).where(row.device_id == m.account))).all()
    await m.run(delete(row).where(of_guest, row.date.in_(own)))
    await m.run(update(row).where(of_guest).values(**m.target))


def _room(limit: int, existing: Sized) -> int:
    return max(0, limit - len(existing))


def _latest(a: datetime | None, b: datetime | None) -> datetime | None:
    return max((t for t in (a, b) if t is not None), default=None)


def _equal(a: PortfolioPositionRow, b: PortfolioPositionRow) -> bool:
    return math.isclose(a.quantity, b.quantity, rel_tol=1e-9) and math.isclose(
        a.average_cost, b.average_cost, rel_tol=1e-9
    )


def _trade(r: PortfolioTransactionRow) -> tuple[object, ...]:
    return (r.symbol, r.kind, r.executed_on, r.currency, r.quantity, r.price, r.amount)


def _condition(r: PriceAlertRow) -> tuple[str, str, float]:
    return (r.symbol, r.kind, r.threshold)
