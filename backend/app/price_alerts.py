"""Price and RSI thresholds per device (table price_alerts). A background job compares them with the
latest daily bar; each alert is reported once, through /alerts."""

import asyncio
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

import structlog
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.disclaimer import get_disclaimer
from app.core.errors import AppError, ProviderUnavailableError, RateLimitedError, ValidationAppError
from app.db.models import PriceAlertRow
from app.domain.indicators.rsi import rsi
from app.domain.symbols import Symbol, parse_symbol
from app.providers.base import CURRENCY, PriceFrame
from app.schemas.common import Interval
from app.schemas.price_alerts import PriceAlert, PriceAlertInput, PriceAlertList
from app.services.price_service import PriceService, price_decimals

log = structlog.get_logger(__name__)

ADD_BUDGET_SECONDS = 20.0
CHECK_CONCURRENCY = 4
CHECK_BUDGET_SECONDS = 60.0  # per symbol
RETENTION = timedelta(days=30)  # of triggered alerts
RSI_DECIMALS = 2


@dataclass(frozen=True, slots=True)
class Reading:
    """Latest price and RSI(14) of the daily bars."""

    at: datetime
    price: float
    rsi: float | None  # None: too few bars

    def value(self, kind: str) -> float | None:
        return self.rsi if kind.startswith("rsi") else self.price


def read_frame(frame: PriceFrame) -> Reading | None:
    close = frame.bars["close"].dropna()
    if close.empty:
        return None
    strength = float(rsi(close).iloc[-1])
    return Reading(
        at=close.index[-1].to_pydatetime(),
        price=round(float(close.iloc[-1]), price_decimals(frame)),
        rsi=round(strength, RSI_DECIMALS) if math.isfinite(strength) else None,
    )


def is_met(kind: str, threshold: float, value: float) -> bool:
    return value >= threshold if kind.endswith("above") else value <= threshold


class PriceAlertRepository:
    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession]) -> None:
        self._sessionmaker = sessionmaker

    async def list_items(self, device_id: str) -> list[PriceAlertRow]:
        """Waiting first, then triggered; newest first."""
        stmt = (
            select(PriceAlertRow)
            .where(PriceAlertRow.device_id == device_id)
            .order_by(
                PriceAlertRow.triggered_at.is_not(None),
                PriceAlertRow.triggered_at.desc(),
                PriceAlertRow.id.desc(),
            )
        )
        async with self._sessionmaker() as session:
            return list((await session.scalars(stmt)).all())

    async def add(
        self,
        device_id: str,
        symbol: Symbol,
        body: PriceAlertInput,
        *,
        at: datetime,
        baseline: datetime,
    ) -> None:
        row = PriceAlertRow(
            device_id=device_id,
            symbol=symbol.canonical,
            kind=body.kind,
            threshold=body.threshold,
            created_at=at,
            baseline_at=baseline,
        )
        try:
            async with self._sessionmaker() as session, session.begin():
                session.add(row)
        except IntegrityError:  # the same request twice at once
            log.info("price_alert_exists", symbol=symbol.canonical)

    async def remove(self, device_id: str, alert_id: int) -> None:
        async with self._sessionmaker() as session, session.begin():
            await session.execute(
                delete(PriceAlertRow).where(
                    PriceAlertRow.device_id == device_id, PriceAlertRow.id == alert_id
                )
            )

    async def waiting(self) -> list[PriceAlertRow]:
        stmt = select(PriceAlertRow).where(PriceAlertRow.triggered_at.is_(None))
        async with self._sessionmaker() as session:
            return list((await session.scalars(stmt.order_by(PriceAlertRow.id))).all())

    async def waiting_symbols(self) -> list[Symbol]:
        stmt = select(PriceAlertRow.symbol).where(PriceAlertRow.triggered_at.is_(None)).distinct()
        async with self._sessionmaker() as session:
            return [parse_symbol(raw) for raw in sorted((await session.scalars(stmt)).all())]

    async def trigger(self, alert_id: int, *, at: datetime, value: float, bar: datetime) -> bool:
        async with self._sessionmaker() as session, session.begin():
            row = await session.get(PriceAlertRow, alert_id)
            if row is None or row.triggered_at is not None:
                return False  # deleted meanwhile
            row.triggered_at, row.triggered_value, row.data_as_of = at, value, bar
            return True

    async def triggered(self, device_id: str, *, since: datetime) -> list[PriceAlertRow]:
        stmt = select(PriceAlertRow).where(
            PriceAlertRow.device_id == device_id, PriceAlertRow.triggered_at > since
        )
        async with self._sessionmaker() as session:
            return list((await session.scalars(stmt)).all())

    async def prune(self, older_than: datetime) -> None:
        async with self._sessionmaker() as session, session.begin():
            await session.execute(
                delete(PriceAlertRow).where(PriceAlertRow.triggered_at < older_than)
            )


class PriceAlertService:
    def __init__(
        self,
        repo: PriceAlertRepository,
        *,
        prices: PriceService,
        max_items: int,
        clock: Callable[[], datetime],
    ) -> None:
        self._repo = repo
        self._prices = prices
        self._max_items = max_items
        self._clock = clock

    async def get(self, device_id: str) -> PriceAlertList:
        return PriceAlertList(
            items=[to_schema(r) for r in await self._repo.list_items(device_id)],
            max_items=self._max_items,
            disclaimer=get_disclaimer(),
        )

    async def add(self, device_id: str, body: PriceAlertInput) -> PriceAlertList:
        symbol = parse_symbol(body.symbol)
        waiting = [r for r in await self._repo.list_items(device_id) if r.triggered_at is None]
        wanted = (symbol.canonical, body.kind, body.threshold)
        if wanted in {(r.symbol, r.kind, r.threshold) for r in waiting}:
            return await self.get(device_id)
        if len(waiting) >= self._max_items:
            raise ValidationAppError(
                f"Too many alerts ({self._max_items})",
                details={"max_items": self._max_items, "list": "price_alerts"},
            )
        try:  # 404 SYMBOL_NOT_FOUND / 422 before storing
            async with asyncio.timeout(ADD_BUDGET_SECONDS):
                reading = read_frame(await self._prices.get_recent(symbol))
        except TimeoutError:
            raise ProviderUnavailableError("Price provider is too slow") from None
        value = reading.value(body.kind) if reading else None
        if reading is None or value is None:
            raise ValidationAppError("Not enough price data", details={"reason": "no_data"})
        if is_met(body.kind, body.threshold, value):
            # Such an alert would fire at once and say nothing new.
            raise ValidationAppError(
                "The condition is met already",
                details={"reason": "already_met", "current_value": value},
            )
        await self._repo.add(device_id, symbol, body, at=self._clock(), baseline=reading.at)
        return await self.get(device_id)

    async def remove(self, device_id: str, alert_id: int) -> PriceAlertList:
        await self._repo.remove(device_id, alert_id)  # idempotent
        return await self.get(device_id)

    async def check(self) -> int:
        """Scheduler job: returns how many alerts were triggered."""
        by_symbol: dict[str, list[PriceAlertRow]] = {}
        for row in await self._repo.waiting():
            by_symbol.setdefault(row.symbol, []).append(row)
        sem = asyncio.Semaphore(CHECK_CONCURRENCY)
        throttled: set[str] = set()  # providers that asked us to slow down

        async def read(symbol: Symbol) -> Reading | None:
            async with sem:
                provider = self._prices.provider_name(symbol, Interval.D1)
                if provider in throttled:
                    return None
                try:
                    async with asyncio.timeout(CHECK_BUDGET_SECONDS):
                        return read_frame(await self._prices.get_recent(symbol))
                except RateLimitedError:
                    throttled.add(provider)
                except (AppError, TimeoutError) as exc:
                    log.info(
                        "price_alert_unchecked", symbol=symbol.canonical, error=type(exc).__name__
                    )
                return None

        async def check_symbol(raw: str, rows: Sequence[PriceAlertRow]) -> int:
            try:
                reading = await read(parse_symbol(raw))
                return await self._apply(rows, reading) if reading else 0
            except Exception:  # one broken series must not end the check
                log.exception("price_alert_check_failed", symbol=raw)
                return 0

        fired = sum(await asyncio.gather(*(check_symbol(s, rows) for s, rows in by_symbol.items())))
        if by_symbol:
            log.info("price_alerts_checked", symbols=len(by_symbol), triggered=fired)
        return fired

    async def prune(self) -> None:
        await self._repo.prune(self._clock() - RETENTION)

    async def _apply(self, rows: Sequence[PriceAlertRow], reading: Reading) -> int:
        fired = 0
        for row in rows:
            value = reading.value(row.kind)
            if value is None or reading.at < row.baseline_at:
                continue
            if is_met(row.kind, row.threshold, value):
                fired += await self._repo.trigger(
                    row.id, at=self._clock(), value=value, bar=reading.at
                )
        return fired


def to_schema(row: PriceAlertRow) -> PriceAlert:
    market = parse_symbol(row.symbol).market
    return PriceAlert.model_validate(
        {
            "id": row.id,
            "symbol": row.symbol,
            "market": market,
            "kind": row.kind,
            "threshold": row.threshold,
            "currency": CURRENCY[market],
            "created_at": row.created_at,
            "triggered_at": row.triggered_at,
            "triggered_value": row.triggered_value,
            "data_as_of": row.data_as_of,
        }
    )
