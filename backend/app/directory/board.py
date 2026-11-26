"""Latest price and direction of many stocks, loaded in batches and kept in memory.

- A row is loaded again when its market can have moved (`price_refresh_due`) and it is older than
  `ttl`; until then, and while the source is down, the last one is served.
- Requests and the background job share loads: a symbol is never requested twice at the same time.
- A symbol missing in an answer is not traded (leasing companies, unlisted banks). It is asked for
  again after a day, and whenever it already has a price that price stays.
"""

import asyncio
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

import structlog

from app.core.errors import AppError, RateLimitedError
from app.core.language import Localized, both
from app.directory import text
from app.domain.market_hours import price_refresh_due
from app.domain.symbols import Symbol
from app.domain.trend import from_closes, since_break
from app.providers.bulk import BulkQuotes, BulkSeries
from app.schemas.common import Market, Trend

log = structlog.get_logger(__name__)

CONCURRENCY = 3
UNTRADED_RETRY = timedelta(hours=24)
STALE_AFTER = timedelta(days=12)
THROTTLED_PAUSE = timedelta(minutes=10)
FAILED_PAUSE = timedelta(seconds=30)
# A whole batch without an answer is an outage, not twenty companies that are not traded.
MIN_PLAUSIBLE = 8
# One day's close over the one before. Borsa Istanbul limits a day's move to a tenth (a fifth in
# some segments); US prices are free, and three times leveraged ones move by 40 %.
_BIST_STEP = (0.75, 1.3)
_US_STEP = (0.4, 2.5)


@dataclass(frozen=True, slots=True)
class Snapshot:
    price: float
    change_1d: float | None
    currency: str | None
    at: datetime
    volume: int | None
    trend: Trend | None
    summary: Localized  # both languages: one load serves every reader
    loaded_at: datetime


def snapshot(symbol: Symbol, series: BulkSeries, now: datetime) -> Snapshot:
    stale = now - series.at > STALE_AFTER
    closes = [c for _, c in series.closes]
    usable = since_break(closes, *(_BIST_STEP if symbol.market is Market.BIST else _US_STEP))
    facts = None if stale else from_closes(usable)
    missing = text.NO_DATA if len(usable) == len(closes) else text.BROKEN
    if stale:
        missing = text.STALE
    change = None if stale or len(usable) < 2 else usable[-1] / usable[-2] - 1
    return Snapshot(
        price=series.price,
        change_1d=change,
        currency=series.currency,
        at=series.at,
        volume=series.volume,
        trend=facts.trend if facts else None,
        summary=both(lambda: text.for_prices(facts)) if facts else missing,
        loaded_at=now,
    )


class SnapshotBoard:
    def __init__(
        self, source: BulkQuotes, *, ttl: timedelta, clock: Callable[[], datetime]
    ) -> None:
        self._source = source
        self._ttl = ttl
        self._clock = clock
        self._rows: dict[Symbol, Snapshot] = {}
        self._untraded: dict[Symbol, datetime] = {}
        self._loads: dict[Symbol, asyncio.Task[None]] = {}
        self._slots = asyncio.Semaphore(CONCURRENCY)
        self._paused_until: datetime | None = None

    def get(self, symbol: Symbol) -> Snapshot | None:
        return self._rows.get(symbol)

    def untraded(self, symbol: Symbol) -> bool:
        return symbol in self._untraded

    def known(self, symbol: Symbol) -> bool:
        return symbol in self._rows or symbol in self._untraded

    def paused(self) -> bool:
        return self._paused_until is not None and self._clock() < self._paused_until

    def _due(self, symbol: Symbol, now: datetime) -> bool:
        if (seen := self._untraded.get(symbol)) is not None:
            return now - seen >= UNTRADED_RETRY
        row = self._rows.get(symbol)
        if row is None:
            return True
        return now - row.loaded_at >= self._ttl and price_refresh_due(
            symbol.market, now, row.loaded_at
        )

    async def refresh(self, symbols: Sequence[Symbol], budget_seconds: float | None) -> None:
        """Loads what is due. Past the budget the loads go on in the background."""
        now = self._clock()
        due = [s for s in dict.fromkeys(symbols) if self._due(s, now)]
        if not self.paused():
            fresh = [s for s in due if s not in self._loads]
            size = self._source.batch_size
            for i in range(0, len(fresh), size):
                self._start(fresh[i : i + size])
        tasks = {self._loads[s] for s in due if s in self._loads}
        if tasks:
            await asyncio.wait(tasks, timeout=budget_seconds)

    def _start(self, batch: list[Symbol]) -> None:
        task = asyncio.create_task(self._load(batch))
        for symbol in batch:
            self._loads[symbol] = task

    async def _load(self, batch: list[Symbol]) -> None:
        try:
            async with self._slots:
                if self.paused():
                    return  # an earlier batch failed while this one waited
                found = await self._source.stocks(batch)
            self._store(batch, found)
        except AppError as exc:
            pause = THROTTLED_PAUSE if isinstance(exc, RateLimitedError) else FAILED_PAUSE
            self._paused_until = self._clock() + pause
            log.warning("directory_prices_failed", error=exc.code.value, symbols=len(batch))
        except Exception:
            self._paused_until = self._clock() + FAILED_PAUSE
            log.exception("directory_prices_failed", symbols=len(batch))
        finally:
            for symbol in batch:
                self._loads.pop(symbol, None)

    def _store(self, batch: list[Symbol], found: dict[Symbol, BulkSeries]) -> None:
        now = self._clock()
        for symbol, series in found.items():
            self._rows[symbol] = snapshot(symbol, series, now)
            self._untraded.pop(symbol, None)
        if not found and len(batch) >= MIN_PLAUSIBLE:
            self._paused_until = now + FAILED_PAUSE
            log.warning("directory_prices_empty", symbols=len(batch))
            return
        for symbol in batch:
            if symbol not in found and symbol not in self._rows:
                self._untraded[symbol] = now

    async def aclose(self) -> None:
        tasks = set(self._loads.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
