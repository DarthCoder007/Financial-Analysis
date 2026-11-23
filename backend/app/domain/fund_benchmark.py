"""Return of a fund next to USD/TRY and BIST 100 over the same days. Pure.

A TEFAS price dated D is the fund's value at the close of the working day before D (measured
2026-11-23: daily returns of BIST funds correlate 0.93 with the index one session earlier, 0.02 on
the same day). The benchmarks are therefore read on those valuation days, not on the price dates.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta

import pandas as pd

from app.domain.periods import range_start
from app.schemas.common import Range

RANGES = (Range.M1, Range.M3, Range.M6, Range.Y1)
# Longest holiday (nine days) plus one: a gap beyond it means that the data does not reach back.
MAX_GAP = timedelta(days=10)


@dataclass(frozen=True, slots=True)
class Window:
    range: Range
    price_from: date
    price_to: date
    valued_from: date
    valued_to: date
    fund: float
    bist100: float | None


def valuation_day(price_day: date, index: pd.Series | None) -> date:
    """Last index session before the price date; the previous weekday without index data."""
    if index is not None:
        sessions = index.index[index.index < pd.Timestamp(price_day, tz="UTC")]
        if len(sessions) and price_day - sessions[-1].date() <= MAX_GAP:
            found: date = sessions[-1].date()
            return found
    day = price_day - timedelta(days=1)
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    return day


def windows(nav: pd.Series, index: pd.Series | None, today: date) -> list[Window]:
    """The periods the fund's prices cover, cut like the price chart (first price in the range)."""
    found = []
    for range_ in RANGES:
        start = range_start(today, range_)
        prices = nav[nav.index >= pd.Timestamp(start, tz="UTC")]
        if len(prices) < 2:
            continue
        first, last = prices.index[0].date(), prices.index[-1].date()
        if first - start > MAX_GAP or today - last > MAX_GAP:
            continue  # younger than the period, or no longer priced
        since, until = valuation_day(first, index), valuation_day(last, index)
        found.append(
            Window(
                range=range_,
                price_from=first,
                price_to=last,
                valued_from=since,
                valued_to=until,
                fund=float(prices.iloc[-1] / prices.iloc[0] - 1),
                bist100=_index_return(index, since, until),
            )
        )
    return found


def _index_return(index: pd.Series | None, since: date, until: date) -> float | None:
    if index is None:
        return None
    try:
        start, end = (float(index[pd.Timestamp(d, tz="UTC")]) for d in (since, until))
    except KeyError:
        return None
    return end / start - 1 if start > 0 else None


def rate_return(rates: Mapping[date, float], since: date, until: date) -> float | None:
    start, end = rates.get(since), rates.get(until)
    return end / start - 1 if start and end else None
