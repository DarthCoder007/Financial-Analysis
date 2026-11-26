"""TEFAS funds: published profile, and returns next to USD/TRY and BIST 100."""

import asyncio
from datetime import date, datetime, timedelta

import pandas as pd
import structlog

from app.core.cache import AsyncTTLCache
from app.core.disclaimer import get_disclaimer
from app.core.errors import AppError, MarketNotSupportedError, ProviderUnavailableError
from app.domain.fund_allocation import LABELS, group
from app.domain.fund_benchmark import MAX_GAP, rate_return, windows
from app.domain.periods import fetch_start
from app.domain.symbols import Symbol, parse_symbol
from app.providers.base import SOURCE_LABEL
from app.providers.tcmb import TcmbClient
from app.providers.tefas_provider import FundPage, TefasFundPages
from app.schemas.common import Interval, Market, Range
from app.schemas.funds import BenchmarkPeriod, FundBenchmark, FundProfile, FundShare
from app.services.price_service import Clock, PriceService

log = structlog.get_logger(__name__)

XU100 = parse_symbol("BIST:XU100")
MAX_AGE = timedelta(days=3)
PAGE_BUDGET_SECONDS = 15.0
# The benchmarks are extras: without them the fund's own return is still shown.
BENCHMARK_BUDGET_SECONDS = 12.0
RATE_TTL_SECONDS = 30 * 24 * 3600  # a past day's rate does not change


def _require_fund(symbol: Symbol) -> None:
    if symbol.market is not Market.TEFAS:
        raise MarketNotSupportedError("Only available for TEFAS funds")


class FundProfileService:
    def __init__(self, pages: TefasFundPages, *, ttl_seconds: int, clock: Clock) -> None:
        self._pages = pages
        self._ttl = timedelta(seconds=ttl_seconds)
        self._clock = clock
        self._cache: AsyncTTLCache[tuple[FundPage, datetime]] = AsyncTTLCache(
            ttl_seconds=MAX_AGE.total_seconds()
        )

    async def get(self, symbol: Symbol) -> FundProfile:
        _require_fund(symbol)

        async def load() -> tuple[FundPage, datetime]:
            try:
                async with asyncio.timeout(PAGE_BUDGET_SECONDS):
                    return await self._pages.fetch(symbol), self._clock()
            except TimeoutError:
                raise ProviderUnavailableError(
                    "TEFAS is too slow", details={"provider": "tefas"}
                ) from None

        # During an outage the last page is kept.
        page, at = await self._cache.get_or_set(
            symbol.canonical, load, fresh=lambda v: self._clock() - v[1] < self._ttl
        )
        if self._clock() - at > MAX_AGE:
            raise ProviderUnavailableError(
                "The fund's page is unavailable", details={"provider": "tefas"}
            )
        shares = group(page.allocation) if page.allocation is not None else None
        return FundProfile(
            symbol=symbol.canonical,
            name=page.name,
            founder=page.founder,
            category=page.category,
            risk=page.risk,
            investors=page.investors,
            size=page.size,
            currency="TRY",
            allocation=None
            if shares is None
            else [
                FundShare(kind=s.kind, label=LABELS[s.kind].get(), weight=s.weight) for s in shares
            ],
            source=SOURCE_LABEL["tefas"],
            fetched_at=at,
            disclaimer=get_disclaimer(),
        )


class FundBenchmarkService:
    def __init__(self, prices: PriceService, tcmb: TcmbClient) -> None:
        self._prices = prices
        self._tcmb = tcmb
        self._rates: AsyncTTLCache[float] = AsyncTTLCache(
            maxsize=2048, ttl_seconds=RATE_TTL_SECONDS
        )

    async def get(self, symbol: Symbol) -> FundBenchmark:
        _require_fund(symbol)
        today = self._prices.today()
        start = fetch_start(today, Interval.D1, Range.Y1, warmup=0)
        (frame, _), (index, index_source) = await asyncio.gather(
            # Same window as the 1Y chart: one download.
            self._prices.get_frame(symbol, Interval.D1, start, today),
            self._index(start - MAX_GAP, today),
        )
        found = windows(frame.bars["close"], index, today)
        rates = await self._rates_on({d for w in found for d in (w.valued_from, w.valued_to)})
        periods = [
            BenchmarkPeriod(
                range=w.range,
                price_from=w.price_from,
                price_to=w.price_to,
                valued_from=w.valued_from,
                valued_to=w.valued_to,
                fund=round(w.fund, 6),
                usd_try=_rounded(rate_return(rates, w.valued_from, w.valued_to)),
                bist100=_rounded(w.bist100),
            )
            for w in found
        ]
        sources = [SOURCE_LABEL["tefas"]]
        if any(p.usd_try is not None for p in periods):
            sources.append(SOURCE_LABEL["tcmb"])
        if index_source and any(p.bist100 is not None for p in periods):
            sources.append(index_source)
        return FundBenchmark(
            symbol=symbol.canonical,
            periods=periods,
            sources=sources,
            disclaimer=get_disclaimer(),
        )

    async def _index(self, start: date, end: date) -> tuple[pd.Series | None, str | None]:
        try:
            async with asyncio.timeout(BENCHMARK_BUDGET_SECONDS):
                frame, _ = await self._prices.get_frame(XU100, Interval.D1, start, end)
        except (AppError, TimeoutError) as exc:
            log.info("benchmark_unavailable", benchmark=XU100.canonical, error=repr(exc))
            return None, None
        return frame.bars["close"].dropna(), SOURCE_LABEL.get(frame.source, frame.source)

    async def _rates_on(self, days: set[date]) -> dict[date, float]:
        async def rate(day: date) -> float | None:
            async def load() -> float:
                return (await self._tcmb.usd_try_on(day)).rate

            try:
                async with asyncio.timeout(BENCHMARK_BUDGET_SECONDS):
                    return await self._rates.get_or_set(day, load)
            except (AppError, TimeoutError) as exc:
                log.info("benchmark_unavailable", benchmark="USD/TRY", error=repr(exc))
                return None

        ordered = sorted(days)
        found = await asyncio.gather(*(rate(d) for d in ordered))
        return {d: r for d, r in zip(ordered, found, strict=True) if r is not None}


def _rounded(value: float | None) -> float | None:
    return None if value is None else round(value, 6)
