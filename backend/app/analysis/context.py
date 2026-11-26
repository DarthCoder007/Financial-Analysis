"""Context of a report: benchmark regime, relative strength, volume, key figures and what the
daily chart shows.

Every part is optional: whatever is unavailable is None and leaves the scores as they are.
"""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime

import pandas as pd
import structlog

from app.analysis.chart import ChartView, SessionNote, chart_view
from app.analysis.factors import (
    RelativeStrength,
    VolumeCheck,
    relative_strength,
    volume_check,
)
from app.core.errors import AppError
from app.domain.bist_sectors import SectorIndex, sector_indices
from app.domain.indicators.engine import SNAPSHOT_WARMUP
from app.domain.intraday import daily_atr, momentum, vwap
from app.domain.market_hours import completed_bars
from app.domain.periods import fetch_start
from app.domain.symbols import Symbol, parse_symbol
from app.regime.rules import RegimeKind
from app.regime.service import Benchmark, RegimeService
from app.schemas.common import Interval, Market, Range
from app.schemas.fundamentals import Fundamentals
from app.services.fundamentals_service import FundamentalsService
from app.services.price_service import PriceService

log = structlog.get_logger(__name__)

FUNDAMENTALS_BUDGET_SECONDS = 8.0


@dataclass(frozen=True, slots=True)
class SectorStrength:
    """The stock against its BIST sector index: context, it does not enter the score."""

    sector: str  # as İş Yatırım publishes it
    index: SectorIndex
    strength: RelativeStrength


@dataclass(frozen=True, slots=True)
class MarketContext:
    benchmark: Benchmark | None = None
    strength: RelativeStrength | None = None
    volume: VolumeCheck | None = None
    fundamentals: Fundamentals | None = None
    chart: ChartView = field(default_factory=ChartView)
    sector: SectorStrength | None = None

    @property
    def regime(self) -> RegimeKind | None:
        regime = self.benchmark.regime if self.benchmark else None
        return regime.kind if regime else None


def layers(
    symbol: Symbol, daily: pd.DataFrame, benchmark: Benchmark | None, *, now: datetime
) -> tuple[RelativeStrength | None, VolumeCheck | None]:
    """Relative strength and volume of a stock's daily bars (the radar uses the same two)."""
    bars = completed_bars(daily.dropna(subset=["close"]), symbol.market, now)
    strength = None
    if benchmark is not None and benchmark.symbol != symbol and not bars.empty:
        strength = relative_strength(bars["close"], benchmark.closes)
    return strength, volume_check(bars)


class MarketContextLoader:
    def __init__(
        self,
        prices: PriceService,
        regimes: RegimeService,
        fundamentals: FundamentalsService,
        *,
        clock: Callable[[], datetime],
    ) -> None:
        self._prices = prices
        self._regimes = regimes
        self._fundamentals = fundamentals
        self._clock = clock

    async def load(self, symbol: Symbol, daily: pd.DataFrame | None) -> MarketContext:
        """`daily`: daily bars if the caller has them. Funds only have a chart: one price a day, no
        volume and no common benchmark."""
        if symbol.market is Market.TEFAS:
            return MarketContext(chart=await self._chart(symbol, await self._daily(symbol, daily)))
        benchmark, bars, fundamentals = await asyncio.gather(
            self._regimes.get(symbol.market),
            self._daily(symbol, daily),
            self._key_figures(symbol),
        )
        strength = volume = sector = None
        if bars is not None:
            strength, volume = layers(symbol, bars, benchmark, now=self._clock())
            sector = await self._sector(symbol, bars, fundamentals)
        return MarketContext(
            benchmark, strength, volume, fundamentals, await self._chart(symbol, bars), sector
        )

    async def _sector(
        self, symbol: Symbol, daily: pd.DataFrame, fundamentals: Fundamentals | None
    ) -> SectorStrength | None:
        """The first sector index with a usable history; None when there is none (the BIST 100
        comparison stays)."""
        if fundamentals is None or symbol.market is not Market.BIST:
            return None
        bars = completed_bars(daily.dropna(subset=["close"]), symbol.market, self._clock())
        if bars.empty:
            return None
        for index in sector_indices(fundamentals.sector):
            found = await self._regimes.index(parse_symbol(f"BIST:{index.code}"), index.code)
            if found is None or found.symbol == symbol:
                continue
            strength = relative_strength(bars["close"], found.closes)
            if strength is not None:
                return SectorStrength(fundamentals.sector or "", index, strength)
            log.info("sector_index_short", index=index.code, closes=len(found.closes))
        return None

    async def _chart(self, symbol: Symbol, daily: pd.DataFrame | None) -> ChartView:
        if daily is None:
            return ChartView()
        view = await asyncio.to_thread(chart_view, daily, symbol.market, self._clock())
        return replace(view, session=self._session(symbol, daily))

    def _session(self, symbol: Symbol, daily: pd.DataFrame) -> SessionNote | None:
        found = self._prices.cached_session(symbol)
        if found is None:
            return None
        bars = found.bars
        average, last = vwap(bars), float(bars["close"].iloc[-1])
        return SessionNote(
            as_of=bars.index[-1].to_pydatetime(),
            vwap_distance=round(last / average - 1.0, 6) if average else None,
            momentum=momentum(bars, average, daily_atr(daily)),
        )

    async def _daily(self, symbol: Symbol, daily: pd.DataFrame | None) -> pd.DataFrame | None:
        if daily is not None:
            return daily
        today = self._prices.today()
        try:
            frame, _ = await self._prices.get_frame(
                symbol,
                Interval.D1,
                fetch_start(today, Interval.D1, Range.M6, SNAPSHOT_WARMUP),
                today,
            )
        except AppError as exc:
            log.info("context_prices_unavailable", symbol=symbol.canonical, error=exc.message)
            return None
        return frame.bars

    async def _key_figures(self, symbol: Symbol) -> Fundamentals | None:
        if symbol.market is not Market.BIST:
            return None
        try:
            async with asyncio.timeout(FUNDAMENTALS_BUDGET_SECONDS):
                return await self._fundamentals.get(symbol)
        except (AppError, TimeoutError) as exc:
            log.info("context_fundamentals_unavailable", symbol=symbol.canonical, error=repr(exc))
        except Exception:  # key figures must not cost the report
            log.exception("context_fundamentals_failed", symbol=symbol.canonical)
        return None
