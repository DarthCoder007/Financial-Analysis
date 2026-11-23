"""Fetches and caches normalized price frames and builds the PriceSeries response."""

import math
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any  # itertuples rows are dynamically typed namedtuples

import pandas as pd

from app.core.cache import AsyncTTLCache
from app.domain.market_hours import is_open
from app.domain.periods import fetch_start, range_start, validate_interval_range
from app.domain.symbols import Symbol
from app.providers.base import SOURCE_LABEL, PriceFrame
from app.providers.registry import ProviderRegistry
from app.schemas.common import DataProvenance, Interval, Range
from app.schemas.prices import PriceBar, PriceSeries

Clock = Callable[[], datetime]
PRICE_DECIMALS = 4
RECENT = Range.M6  # long enough for SMA50 and a settled RSI/MACD
NAV_DECIMALS = 6  # TEFAS publishes unit prices with 6 decimals (e.g. 0.859138)


def utc_now() -> datetime:
    return datetime.now(UTC)


def price_decimals(frame: PriceFrame) -> int:
    return NAV_DECIMALS if frame.price_kind == "nav" else PRICE_DECIMALS


class PriceService:
    def __init__(
        self,
        registry: ProviderRegistry,
        *,
        cache_ttl_seconds: float,
        realtime_ttl_seconds: float = 60,
        clock: Clock = utc_now,
    ) -> None:
        self._registry = registry
        self._cache: AsyncTTLCache[tuple[PriceFrame, datetime]] = AsyncTTLCache(
            ttl_seconds=cache_ttl_seconds
        )
        self._realtime_ttl = timedelta(seconds=realtime_ttl_seconds)
        self._clock = clock

    def today(self) -> date:
        return self._clock().date()

    def provider_name(self, symbol: Symbol, interval: Interval, *, bulk: bool = False) -> str:
        return self._registry.price_provider_for(symbol, interval, bulk=bulk).name

    async def get_frame(
        self,
        symbol: Symbol,
        interval: Interval,
        start: date,
        end: date,
        *,
        refresh: bool = False,
        live: bool = False,
        bulk: bool = False,
    ) -> tuple[PriceFrame, datetime]:
        """Returns the provider frame and the time it was fetched (cached per window).

        `live` reloads a real-time frame older than the real-time TTL, and a fallback's frame
        once the preferred provider can be asked again. Lists do not ask for it: one request per
        row would exhaust a per-minute quota. `bulk` (background scans) avoids
        providers with a quota altogether.
        """
        provider = self._registry.price_provider_for(symbol, interval, bulk=bulk)

        async def load() -> tuple[PriceFrame, datetime]:
            frame = await provider.get_bars(symbol, interval, start, end)
            return frame, self._clock()

        key = (provider.name, symbol.canonical, interval.value, start, end)
        if refresh:
            return await self._cache.refresh(key, load)
        if live:
            recovered = self._registry.is_available(provider)
            return await self._cache.get_or_set(
                key, load, fresh=lambda cached: self._is_fresh(cached, recovered)
            )
        return await self._cache.get_or_set(key, load)

    def _is_fresh(self, cached: tuple[PriceFrame, datetime], recovered: bool) -> bool:
        frame, fetched_at = cached
        now = self._clock()
        ticking = frame.realtime and is_open(frame.symbol.market, now)
        replaceable = frame.provisional and recovered
        return not (ticking or replaceable) or now - fetched_at <= self._realtime_ttl

    async def get_recent(self, symbol: Symbol, *, refresh: bool = False) -> PriceFrame:
        """Daily bars of the window every short daily chart (sparklines too) is cut from."""
        today = self.today()
        start = fetch_start(today, Interval.D1, RECENT, warmup=0)
        frame, _ = await self.get_frame(symbol, Interval.D1, start, today, refresh=refresh)
        return frame

    async def get_series(self, symbol: Symbol, interval: Interval, range_: Range) -> PriceSeries:
        validate_interval_range(interval, range_)
        today = self.today()
        # Short daily ranges share one download with the watchlist.
        window = RECENT if interval is Interval.D1 and range_ in (Range.M1, Range.M3) else range_
        frame, fetched_at = await self.get_frame(
            symbol, interval, fetch_start(today, interval, window, warmup=0), today, live=True
        )
        bars = trim_to_range(frame.bars, range_start(today, range_))
        return PriceSeries(
            symbol=symbol.canonical,
            market=symbol.market,
            provider_symbol=frame.provider_symbol,
            name=frame.name,
            currency=frame.currency,
            exchange_timezone=frame.exchange_timezone,
            interval=interval,
            range=range_,
            provenance=provenance(frame, bars, fetched_at),
            bars=[_to_bar(row, price_decimals(frame)) for row in bars.itertuples()],
        )


def trim_to_range(bars: pd.DataFrame, start: date) -> pd.DataFrame:
    cutoff = pd.Timestamp(start, tz="UTC")
    return bars.loc[bars.index >= cutoff]


def provenance(frame: PriceFrame, bars: pd.DataFrame, fetched_at: datetime) -> DataProvenance:
    last = bars.index[-1].to_pydatetime() if not bars.empty else None
    return DataProvenance(
        source=frame.source,
        provider_source=SOURCE_LABEL.get(frame.source, frame.source),
        is_realtime=frame.realtime and is_open(frame.symbol.market, fetched_at),
        delayed_minutes=frame.delayed_minutes,
        adjusted=frame.adjusted,
        price_kind=frame.price_kind,
        data_as_of=last,
        fetched_at=fetched_at,
    )


def _to_bar(row: Any, decimals: int) -> PriceBar:
    volume = float(row.volume)
    return PriceBar(
        t=row.Index.to_pydatetime(),
        o=round(row.open, decimals),
        h=round(row.high, decimals),
        l=round(row.low, decimals),
        c=round(row.close, decimals),
        v=None if math.isnan(volume) else int(volume),
    )
