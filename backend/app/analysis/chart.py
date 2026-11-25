"""What the daily chart shows: weekly/daily alignment and structures. Pure (no I/O, no clock).

Only the alignment touches a score, and only downwards (app/analysis/factors.py). The structures
and the running session are context for the report and the radar.
"""

from dataclasses import dataclass
from datetime import datetime

import pandas as pd

from app.domain.indicators.chart_structures import ChartStructure, chart_structures
from app.domain.indicators.timeframes import TimeframeAlignment, timeframe_alignment
from app.domain.intraday import Momentum
from app.domain.market_hours import completed_bars
from app.schemas.common import Market

MAX_STRUCTURES = 5


@dataclass(frozen=True, slots=True)
class SessionNote:
    """The session in progress. Never part of a score."""

    as_of: datetime
    vwap_distance: float | None  # last price / VWAP - 1; None without volume
    momentum: Momentum


@dataclass(frozen=True, slots=True)
class ChartView:
    alignment: TimeframeAlignment | None = None
    structures: tuple[ChartStructure, ...] = ()
    session: SessionNote | None = None


def chart_view(daily: pd.DataFrame, market: Market, now: datetime) -> ChartView:
    """From completed sessions only, so that nothing repaints during the day."""
    bars = completed_bars(daily.dropna(subset=["close"]), market, now)
    found = chart_structures(bars, close_only=market is Market.TEFAS)
    return ChartView(timeframe_alignment(bars), tuple(found[:MAX_STRUCTURES]))
