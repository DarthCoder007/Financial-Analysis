"""Fetches and caches normalized price frames and builds the PriceSeries response."""

import asyncio
import math
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any  # itertuples rows are dynamically typed namedtuples

import pandas as pd

from app.analysis.scoring import key_levels
from app.core.cache import AsyncTTLCache
from app.core.disclaimer import get_disclaimer
from app.core.errors import AppError, MarketNotSupportedError, SymbolNotFoundError
from app.domain.indicators.engine import snapshot
from app.domain.intraday import (
    Session,
    daily_atr,
    last_session_bars,
    momentum,
    previous_close,
    vwap,
)
from app.domain.market_hours import is_open, session_date
from app.domain.periods import (
    fetch_start,
    session_interval,
    validate_interval_range,
    visible_bars,
)
from app.domain.symbols import Symbol
from app.providers.base import SOURCE_LABEL, PriceFrame
from app.providers.registry import ProviderRegistry
from app.schemas.common import DataProvenance, Interval, Market, Range
from app.schemas.prices import IntradayContext, LevelDistance, PriceBar, PriceSeries

Clock = Callable[[], datetime]
PRICE_DECIMALS = 4
RECENT = Range.M6  # long enough for SMA50 and a settled RSI/MACD
RATIO_DECIMALS = 6
SESSION_MAX_AGE = timedelta(minutes=15)  # of minute bars used as context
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

        `live` reloads a real-time frame (and the minute bars of any feed) older than the real-time
        TTL, and a fallback frame once the preferred provider can be asked again. Lists do not ask
        for it: one request per row would exhaust a per-minute quota. `bulk` (background scans)
        avoids providers with a quota altogether.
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
                key, load, fresh=lambda cached: self._is_fresh(cached, interval, recovered)
            )
        return await self._cache.get_or_set(key, load)

    def _is_fresh(
        self, cached: tuple[PriceFrame, datetime], interval: Interval, recovered: bool
    ) -> bool:
        frame, fetched_at = cached
        now = self._clock()
        quick = frame.realtime or interval in (Interval.M5, Interval.M15)
        ticking = quick and is_open(frame.symbol.market, now)
        replaceable = frame.provisional and recovered
        return not (ticking or replaceable) or now - fetched_at <= self._realtime_ttl

    def cached_session(self, symbol: Symbol) -> Session | None:
        """Bars of the session in progress if a chart has loaded them lately. Never asks a
        provider: callers that only want context must not cost quota.
        """
        now = self._clock()
        day = session_date(symbol.market, now)
        if day is None:
            return None
        today = self.today()
        for interval in (Interval.M5, Interval.M15):
            try:
                provider = self._registry.price_provider_for(symbol, interval)
            except AppError:
                continue
            start = fetch_start(today, interval, Range.D1, warmup=0)
            key = (provider.name, symbol.canonical, interval.value, start, today)
            hit = self._cache.peek(key)
            if hit is None or now - hit[1] > SESSION_MAX_AGE:
                continue
            session = last_session_bars(hit[0].bars, symbol.market)
            if session is not None and session.day == day:
                return session
        return None

    async def get_recent(self, symbol: Symbol, *, refresh: bool = False) -> PriceFrame:
        """Daily bars of the window every short daily chart (sparklines too) is cut from."""
        today = self.today()
        start = fetch_start(today, Interval.D1, RECENT, warmup=0)
        frame, _ = await self.get_frame(symbol, Interval.D1, start, today, refresh=refresh)
        return frame

    async def get_series(self, symbol: Symbol, interval: Interval, range_: Range) -> PriceSeries:
        if range_ is Range.D1:
            return await self._get_session(symbol, session_interval(interval))
        validate_interval_range(interval, range_)
        today = self.today()
        # Short daily ranges share one download with the watchlist.
        window = RECENT if interval is Interval.D1 and range_ in (Range.M1, Range.M3) else range_
        frame, fetched_at = await self.get_frame(
            symbol, interval, fetch_start(today, interval, window, warmup=0), today, live=True
        )
        bars = visible_bars(frame.bars, today, range_)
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
            disclaimer=get_disclaimer(),
        )

    # ── last trading day ─────────────────────────────────
    async def _get_session(self, symbol: Symbol, interval: Interval) -> PriceSeries:
        """Bars of the last trading day. The daily reference figures come from the bars the
        watchlist uses (no warm-up), so an open chart costs one quick request a minute."""
        if symbol.market is Market.TEFAS:
            raise MarketNotSupportedError(
                "Funds publish one price per day: there is no intraday chart",
                details={"market": symbol.market.value, "range": Range.D1.value},
            )
        (used, frame, fetched_at), daily = await asyncio.gather(
            self._session_frame(symbol, interval), self._daily_or_none(symbol)
        )
        session = last_session_bars(frame.bars, symbol.market)
        if session is None:
            raise SymbolNotFoundError(f"{symbol} has no intraday data")
        return PriceSeries(
            symbol=symbol.canonical,
            market=symbol.market,
            provider_symbol=frame.provider_symbol,
            name=frame.name,
            currency=frame.currency,
            exchange_timezone=frame.exchange_timezone,
            interval=used,
            range=Range.D1,
            provenance=provenance(frame, session.bars, fetched_at),
            bars=[_to_bar(row, PRICE_DECIMALS) for row in session.bars.itertuples()],
            intraday=_intraday_context(session, daily, symbol.market, fetched_at),
            disclaimer=get_disclaimer(),
        )

    async def _session_frame(
        self, symbol: Symbol, interval: Interval
    ) -> tuple[Interval, PriceFrame, datetime]:
        today = self.today()
        start = fetch_start(today, interval, Range.D1, warmup=0)
        try:
            return interval, *await self.get_frame(symbol, interval, start, today, live=True)
        except SymbolNotFoundError:
            if interval is not Interval.M5:
                raise
        wider = Interval.M15  # some sources have no 5-minute bars for thinly traded assets
        return wider, *await self.get_frame(symbol, wider, start, today, live=True)

    async def _daily_or_none(self, symbol: Symbol) -> pd.DataFrame | None:
        try:
            return (await self.get_recent(symbol)).bars.dropna(subset=["close"])
        except AppError:
            return None  # the chart does without its reference levels


def _intraday_context(
    session: Session, daily: pd.DataFrame | None, market: Market, fetched_at: datetime
) -> IntradayContext:
    bars = session.bars
    in_progress = session_date(market, fetched_at) == session.day
    last = float(bars["close"].iloc[-1])
    high, low = float(bars["high"].max()), float(bars["low"].min())
    if daily is not None:  # the session's daily bar also covers the auctions
        official = daily.loc[daily.index == pd.Timestamp(session.day, tz="UTC")]
        if not official.empty:
            row = official.iloc[-1]
            high, low = max(high, float(row["high"])), min(low, float(row["low"]))
            if not in_progress:
                last = float(row["close"])
    average = vwap(bars)
    previous = previous_close(daily, session)
    support: list[float] = []
    resistance: list[float] = []
    if daily is not None and not daily.empty:
        snap = {**snapshot(daily), "close": last}
        support, resistance = key_levels(daily, snap, decimals=PRICE_DECIMALS)
    return IntradayContext(
        session_date=session.day,
        session_open=in_progress,
        last_price=round(last, PRICE_DECIMALS),
        previous_close=None if previous is None else round(previous, PRICE_DECIMALS),
        change=None if not previous else round(last / previous - 1, RATIO_DECIMALS),
        intraday_vwap=None if average is None else round(average, PRICE_DECIMALS),
        day_high=round(high, PRICE_DECIMALS),
        day_low=round(low, PRICE_DECIMALS),
        momentum=momentum(bars, average, daily_atr(daily)),
        support=_nearest(support, last),
        resistance=_nearest(resistance, last),
    )


def _nearest(levels: list[float], last: float) -> LevelDistance | None:
    if not levels:
        return None
    return LevelDistance(price=levels[0], distance=round(levels[0] / last - 1, RATIO_DECIMALS))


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


def wire_volume(volume: float, *, moved: bool) -> int | None:
    """Volume as published. Zero on a bar whose price moved cannot be true (Yahoo reports 0 for
    the first hour of a BIST session): it is unknown, not zero."""
    if math.isnan(volume) or volume < 0 or (volume == 0 and moved):
        return None
    return int(volume)


def _to_bar(row: Any, decimals: int) -> PriceBar:
    moved = not (row.open == row.high == row.low == row.close)
    return PriceBar(
        t=row.Index.to_pydatetime(),
        o=round(row.open, decimals),
        h=round(row.high, decimals),
        l=round(row.low, decimals),
        c=round(row.close, decimals),
        v=wire_volume(float(row.volume), moved=moved),
    )
