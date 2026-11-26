"""Benchmark index of a market (its regime and closes) and BIST sector indices, loaded once per
session."""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

import pandas as pd
import structlog

from app.core.cache import AsyncTTLCache
from app.core.errors import AppError, ProviderUnavailableError
from app.domain.indicators.engine import SNAPSHOT_WARMUP
from app.domain.market_hours import completed_bars, last_session
from app.domain.periods import fetch_start
from app.domain.symbols import Symbol, parse_symbol
from app.regime.rules import Regime, classify
from app.schemas.common import Interval, Market, Range
from app.services.price_service import PriceService

log = structlog.get_logger(__name__)

XU100, SPY = parse_symbol("BIST:XU100"), parse_symbol("NYSE:SPY")
# TEFAS funds hold very different assets: no single index speaks for them.
BENCHMARKS: dict[Market, tuple[Symbol, str]] = {
    Market.BIST: (XU100, "BIST 100"),
    Market.NASDAQ: (SPY, "S&P 500"),
    Market.NYSE: (SPY, "S&P 500"),
}
BUDGET_SECONDS = 10.0
RETRY_AFTER = timedelta(hours=1)  # a session's bar is missing: a holiday, or not published yet
MAX_AGE = timedelta(days=12)


@dataclass(frozen=True, slots=True)
class Benchmark:
    symbol: Symbol
    name: str
    closes: pd.Series  # completed sessions, oldest first
    regime: Regime | None
    loaded_at: datetime

    @property
    def as_of(self) -> datetime:
        as_of: datetime = self.closes.index[-1].to_pydatetime()
        return as_of


class RegimeService:
    def __init__(self, prices: PriceService, *, clock: Callable[[], datetime]) -> None:
        self._prices = prices
        self._clock = clock
        self._cache: AsyncTTLCache[Benchmark] = AsyncTTLCache(
            maxsize=48, ttl_seconds=MAX_AGE.total_seconds()
        )

    async def get(self, market: Market) -> Benchmark | None:
        """None when the market has no benchmark or its prices are unavailable: never raises."""
        if market not in BENCHMARKS:
            return None
        symbol, name = BENCHMARKS[market]
        return await self.index(symbol, name)

    async def index(self, symbol: Symbol, name: str) -> Benchmark | None:
        """Any index (BIST sector indices): None when its prices are unavailable, never raises."""
        now = self._clock()
        session = last_session(symbol.market, now)

        def fresh(b: Benchmark) -> bool:
            return b.as_of.date() >= session or now - b.loaded_at < RETRY_AFTER

        try:
            async with asyncio.timeout(BUDGET_SECONDS):
                benchmark = await self._cache.get_or_set(
                    symbol.canonical, lambda: self._load(symbol, name), fresh=fresh
                )
        except (AppError, TimeoutError) as exc:
            log.info("regime_unavailable", benchmark=symbol.canonical, error=repr(exc))
            return None
        except Exception:  # a broken series must not cost the report
            log.exception("regime_failed", benchmark=symbol.canonical)
            return None
        if now - benchmark.as_of > MAX_AGE:
            return None
        return benchmark

    async def _load(self, symbol: Symbol, name: str) -> Benchmark:
        today, now = self._prices.today(), self._clock()
        frame, _ = await self._prices.get_frame(
            symbol,
            Interval.D1,
            fetch_start(today, Interval.D1, Range.Y1, SNAPSHOT_WARMUP),
            today,
            bulk=True,
        )
        bars = completed_bars(frame.bars.dropna(subset=["close"]), symbol.market, now)
        if bars.empty:
            raise ProviderUnavailableError(f"No price data for {symbol.canonical}")
        return Benchmark(symbol, name, bars["close"], classify(bars), now)
