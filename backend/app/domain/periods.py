"""Converts API ranges and indicator warm-up bar counts into calendar lookback windows."""

import math
from datetime import date, timedelta

import pandas as pd

from app.core.errors import ValidationAppError
from app.schemas.common import Interval, Range

# Bars within a session; the others are stamped with a session date.
INTRADAY_INTERVALS = frozenset({Interval.M5, Interval.M15, Interval.H1})
# Longest holiday (nine days) plus a working day and a spare: always contains a session.
LAST_SESSION_LOOKBACK_DAYS = 12
WEEK_DAYS = 7

RANGE_DAYS: dict[Range, int] = {
    Range.D1: LAST_SESSION_LOOKBACK_DAYS,
    Range.W1: LAST_SESSION_LOOKBACK_DAYS,
    Range.M1: 31,
    Range.M3: 92,
    Range.M6: 183,
    Range.Y1: 366,
    Range.Y5: 1827,
}

# Hourly history at the source is limited to ~2 years.
INTRADAY_MAX_RANGE_DAYS = 366
INTRADAY_MAX_LOOKBACK_DAYS = 729


def validate_interval_range(interval: Interval, range_: Range) -> None:
    """Rules of every series except the intraday chart (see `session_interval`)."""
    if range_ is Range.D1 or interval in (Interval.M5, Interval.M15):
        raise ValidationAppError(
            "Range 1d and intervals below 1h belong together (prices only)",
            details={"interval": interval.value, "range": range_.value},
        )
    if interval is Interval.H1 and RANGE_DAYS[range_] > INTRADAY_MAX_RANGE_DAYS:
        raise ValidationAppError(
            "Hourly interval supports ranges up to 1y",
            details={"interval": interval.value, "range": range_.value},
        )


def session_interval(interval: Interval) -> Interval:
    """Bars of range=1d: 5 minutes unless 15 are asked for (1d is the query's default)."""
    if interval in (Interval.H1, Interval.W1):
        raise ValidationAppError(
            "Range 1d has bars of 5m or 15m",
            details={"interval": interval.value, "range": Range.D1.value},
        )
    return Interval.M5 if interval is Interval.D1 else interval


def bars_to_calendar_days(bars: int, interval: Interval) -> int:
    """Conservative calendar span that contains at least `bars` trading bars."""
    if bars <= 0:
        return 0
    match interval:
        case Interval.D1:
            return math.ceil(bars * 7 / 5 * 1.06) + 10  # weekends + ~6% holidays
        case Interval.W1:
            return bars * 7 + 14
        case Interval.H1:
            return math.ceil(bars / 6.5 * 7 / 5 * 1.06) + 10  # >= 6.5 trading hours/day
        case Interval.M5 | Interval.M15:
            return 0  # intraday charts have no warm-up
    raise AssertionError(interval)  # pragma: no cover


def range_start(today: date, range_: Range) -> date:
    return today - timedelta(days=RANGE_DAYS[range_])


def visible_bars(bars: pd.DataFrame, today: date, range_: Range) -> pd.DataFrame:
    """The bars of a range. A week is counted back from the last bar: holidays must not empty it."""
    start = range_start(today, range_)
    if range_ is Range.W1 and not bars.empty:
        start = bars.index[-1].date() - timedelta(days=WEEK_DAYS - 1)
    return bars.loc[bars.index >= pd.Timestamp(start, tz="UTC")]


def fetch_start(today: date, interval: Interval, range_: Range, warmup: int) -> date:
    days = RANGE_DAYS[range_] + bars_to_calendar_days(warmup, interval)
    if interval is Interval.H1:
        days = min(days, INTRADAY_MAX_LOOKBACK_DAYS)
    return today - timedelta(days=days)
