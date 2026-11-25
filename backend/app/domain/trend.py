"""Direction of past prices from daily closes, and from published fund returns. Pure.

    bullish    last close above its 20 and 50 day averages, and the 20 day average rising
    bearish    the mirror image
    sideways   everything else

Describes what has happened; it does not say where the price will go.
"""

from collections.abc import Sequence
from dataclasses import dataclass

import pandas as pd

from app.domain.indicators.moving_averages import sma
from app.domain.indicators.rsi import rsi
from app.schemas.common import Trend

MIN_CLOSES = 55  # the 50 day average, and the 20 day average of five days ago
MONTH = 21  # trading days
SLOPE_DAYS = 5
RSI_HIGH, RSI_LOW = 70.0, 30.0
FUND_MONTH_MOVE = 0.01


@dataclass(frozen=True, slots=True)
class TrendFacts:
    trend: Trend
    month_return: float
    rsi: float


def since_break(closes: Sequence[float], low: float, high: float) -> Sequence[float]:
    """The closes after the last jump outside [low, high] (ratio of one day to the one before).

    Such a jump is an unadjusted split or bonus issue rather than a price move: comparing across it
    would show a loss nobody had.
    """
    for i in range(len(closes) - 1, 0, -1):
        if not low <= closes[i] / closes[i - 1] <= high:
            return closes[i:]
    return closes


def from_closes(closes: Sequence[float]) -> TrendFacts | None:
    """None when there are too few closes."""
    if len(closes) < MIN_CLOSES:
        return None
    series = pd.Series(list(closes), dtype="float64")
    fast, slow = sma(series, 20), sma(series, 50)
    last, sma20, sma50 = closes[-1], float(fast.iloc[-1]), float(slow.iloc[-1])
    slope = sma20 - float(fast.iloc[-1 - SLOPE_DAYS])
    trend = Trend.SIDEWAYS
    if last > sma20 and last > sma50 and slope > 0:
        trend = Trend.BULLISH
    elif last < sma20 and last < sma50 and slope < 0:
        trend = Trend.BEARISH
    return TrendFacts(
        trend=trend,
        month_return=last / closes[-1 - MONTH] - 1,
        rsi=float(rsi(series).iloc[-1]),
    )


def from_fund_returns(month: float | None, quarter: float | None) -> Trend | None:
    """Both of the last month and the last three months have to point the same way."""
    if month is None or quarter is None:
        return None
    if month >= FUND_MONTH_MOVE and quarter > 0:
        return Trend.BULLISH
    if month <= -FUND_MONTH_MOVE and quarter < 0:
        return Trend.BEARISH
    return Trend.SIDEWAYS
