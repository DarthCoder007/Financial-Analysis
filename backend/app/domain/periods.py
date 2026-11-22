"""Converts API ranges and indicator warm-up bar counts into calendar lookback windows."""

import math
from datetime import date, timedelta

from app.core.errors import ValidationAppError
from app.schemas.common import Interval, Range

RANGE_DAYS: dict[Range, int] = {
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
    if interval is Interval.H1 and RANGE_DAYS[range_] > INTRADAY_MAX_RANGE_DAYS:
        raise ValidationAppError(
            "Hourly interval supports ranges up to 1y",
            details={"interval": interval.value, "range": range_.value},
        )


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
    raise AssertionError(interval)  # pragma: no cover


def range_start(today: date, range_: Range) -> date:
    return today - timedelta(days=RANGE_DAYS[range_])


def fetch_start(today: date, interval: Interval, range_: Range, warmup: int) -> date:
    days = RANGE_DAYS[range_] + bars_to_calendar_days(warmup, interval)
    if interval is Interval.H1:
        days = min(days, INTRADAY_MAX_LOOKBACK_DAYS)
    return today - timedelta(days=days)
