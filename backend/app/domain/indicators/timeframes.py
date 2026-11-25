"""Weekly main trend and its agreement with the daily chart. Pure (no I/O, no clock).

The weekly bars come from the daily ones, so no extra price request is needed. Only finished weeks
count: the bar of the running week would repaint until Friday.
"""

import math
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

import pandas as pd

from app.domain.indicators.atr import atr
from app.domain.indicators.moving_averages import ema, sma
from app.domain.indicators.rsi import rsi

Direction = Literal["up", "down", "sideways"]
AlignmentKind = Literal[
    "aligned_bullish",
    "aligned_bearish",
    "counter_trend_bounce",
    "pullback_in_uptrend",
    "mixed",
]

FRIDAY = 4
WEEKLY_EMA, WEEKLY_SMA = 20, 50
SLOPE_WEEKS = 8
FLAT = 0.01  # slope of the EMA20 over SLOPE_WEEKS, or distance to an average, without a direction
DAILY_SMA, DAILY_SLOPE = 20, 5
DAILY_FLAT_ATR = 0.25  # distances below this share of the ATR have no direction
RSI_FLAT = 5.0  # points around 50
MIN_DAILY = 60

_KINDS: dict[tuple[Direction, Direction], AlignmentKind] = {
    ("up", "up"): "aligned_bullish",
    ("down", "down"): "aligned_bearish",
    ("down", "up"): "counter_trend_bounce",
    ("up", "down"): "pullback_in_uptrend",
}


@dataclass(frozen=True, slots=True)
class WeeklyTrend:
    as_of: datetime  # Friday of the last finished week
    direction: Direction
    price_vs_ema20: float  # close / EMA20 - 1
    price_vs_sma50: float | None  # None before 50 finished weeks
    slope: float  # change of the EMA20 over the last eight weeks


@dataclass(frozen=True, slots=True)
class TimeframeAlignment:
    kind: AlignmentKind
    as_of: datetime  # last daily bar
    weekly: WeeklyTrend
    daily: Direction


def weekly_bars(daily: pd.DataFrame) -> pd.DataFrame:
    """Finished weeks, labelled with their Friday. A week is finished when it has a Friday bar or a
    later bar exists; after a Friday holiday it counts from the next session on."""
    if daily.empty:
        return daily
    weeks = (
        daily.resample("W-FRI")
        .agg({"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"})
        .dropna(subset=["close"])
    )
    return weeks if daily.index[-1].weekday() == FRIDAY else weeks.iloc[:-1]


def _vote(value: float, flat: float = 0.0) -> int:
    return 1 if value > flat else -1 if value < -flat else 0


def _direction(votes: int) -> Direction:
    return "up" if votes >= 2 else "down" if votes <= -2 else "sideways"


def weekly_trend(weeks: pd.DataFrame) -> WeeklyTrend | None:
    """The close is on the same side of the SMA50 as the slope of the EMA20 points. A flat slope
    also counts when the close is on that side of both averages. A correction that stays above the
    SMA50 keeps the uptrend. With fewer than 50 weeks the EMA20 takes the place of the SMA50."""
    close = weeks["close"]
    if len(close) < WEEKLY_EMA + SLOPE_WEEKS:
        return None
    fast = ema(close, WEEKLY_EMA)
    last, fast_last = float(close.iloc[-1]), float(fast.iloc[-1])
    fast_then = float(fast.iloc[-1 - SLOPE_WEEKS])
    if not (math.isfinite(fast_then) and fast_then > 0 and fast_last > 0):
        return None
    slope = fast_last / fast_then - 1.0
    slow = float(sma(close, WEEKLY_SMA).iloc[-1])
    near = last / fast_last - 1.0
    far = last / slow - 1.0 if math.isfinite(slow) and slow > 0 else None
    base = near if far is None else far
    side, turn = _vote(base), _vote(slope, FLAT)
    agrees = turn == side or (turn == 0 and _vote(near, FLAT) == _vote(base, FLAT) == side)
    return WeeklyTrend(
        as_of=weeks.index[-1].to_pydatetime(),
        direction=_direction(2 * side) if agrees else "sideways",
        price_vs_ema20=near,
        price_vs_sma50=far,
        slope=slope,
    )


def daily_direction(daily: pd.DataFrame) -> Direction | None:
    """Short-term direction: close against SMA20, change of the SMA20 over five sessions, RSI."""
    if len(daily) < MIN_DAILY:
        return None
    close = daily["close"]
    mean = sma(close, DAILY_SMA)
    flat = float(atr(daily["high"], daily["low"], close, 14).iloc[-1]) * DAILY_FLAT_ATR
    strength = float(rsi(close, 14).iloc[-1])
    now, then = float(mean.iloc[-1]), float(mean.iloc[-1 - DAILY_SLOPE])
    if not all(math.isfinite(x) for x in (flat, strength, now, then)):
        return None
    return _direction(
        _vote(float(close.iloc[-1]) - now, flat)
        + _vote(now - then, flat)
        + _vote(strength - 50.0, RSI_FLAT)
    )


def timeframe_alignment(daily: pd.DataFrame) -> TimeframeAlignment | None:
    """`daily`: bars of completed sessions. None when the history is too short."""
    daily = daily.dropna(subset=["close"])
    if len(daily) < MIN_DAILY:
        return None
    weekly, short = weekly_trend(weekly_bars(daily)), daily_direction(daily)
    if weekly is None or short is None:
        return None
    return TimeframeAlignment(
        kind=_KINDS.get((weekly.direction, short), "mixed"),
        as_of=daily.index[-1].to_pydatetime(),
        weekly=weekly,
        daily=short,
    )
