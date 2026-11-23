"""Figures of the last trading day and the window rules of the intraday chart."""

from datetime import date

import pandas as pd
import pytest

from app.core.errors import ValidationAppError
from app.domain.intraday import last_session_bars, momentum, previous_close, vwap
from app.domain.periods import (
    bars_to_calendar_days,
    fetch_start,
    session_interval,
    validate_interval_range,
    visible_bars,
)
from app.schemas.common import Interval, Market, Range


def bars(times: list[str], closes: list[float], volume: float | None = 100.0) -> pd.DataFrame:
    index = pd.DatetimeIndex(pd.to_datetime(times, utc=True), name="t")
    close = pd.Series(closes, index=index)
    return pd.DataFrame(
        {"open": close, "high": close + 1, "low": close - 1, "close": close, "volume": volume}
    )


def ticks(day: str, closes: list[float], volume: float | None = 100.0) -> pd.DataFrame:
    """One 5-minute bar after the other from 07:00Z (10:00 in Istanbul)."""
    index = pd.date_range(f"{day} 07:00", periods=len(closes), freq="5min", tz="UTC")
    return bars([t.isoformat() for t in index], closes, volume)


def test_only_the_last_local_date_counts() -> None:
    frame = pd.concat([ticks("2026-11-19", [10, 11]), ticks("2026-11-20", [12, 13, 14])])
    session = last_session_bars(frame, Market.BIST)
    assert session is not None
    assert (session.day, len(session.bars)) == (date(2026, 11, 20), 3)
    assert (session.earlier_close, session.earlier_day) == (11.0, date(2026, 11, 19))


def test_session_date_is_the_exchange_date() -> None:
    # 00:30Z on Saturday is still Friday in New York.
    frame = bars(["2026-11-20T20:55:00Z", "2026-11-21T00:30:00Z"], [10, 11])
    session = last_session_bars(frame, Market.NASDAQ)
    assert session is not None
    assert (session.day, len(session.bars)) == (date(2026, 11, 20), 2)
    assert session.earlier_close is None


def test_no_bars_no_session() -> None:
    assert last_session_bars(ticks("2026-11-20", []), Market.BIST) is None


def test_vwap_weights_by_volume() -> None:
    frame = ticks("2026-11-20", [10, 20])
    frame["volume"] = [300.0, 100.0]
    assert vwap(frame) == pytest.approx(12.5)


@pytest.mark.parametrize("volume", [0.0, None])
def test_no_vwap_without_volume(volume: float | None) -> None:
    frame = ticks("2026-11-20", [10, 20])
    frame["volume"] = float("nan") if volume is None else volume
    assert vwap(frame) is None


def test_previous_close_is_the_official_one() -> None:
    frame = pd.concat([ticks("2026-11-19", [10]), ticks("2026-11-20", [12])])
    session = last_session_bars(frame, Market.BIST)
    assert session is not None
    daily = bars(["2026-11-18", "2026-11-19", "2026-11-20"], [9, 10.5, 12])
    assert previous_close(daily, session) == 10.5
    # The daily feed still ends on the 18th: the last bar of the 19th is closer to the truth.
    assert previous_close(daily.iloc[:1], session) == 10
    assert previous_close(None, session) == 10


@pytest.mark.parametrize(
    ("closes", "expected"),
    [
        ([100.0] * 13 + [103.0], "positive"),
        ([100.0] * 13 + [97.0], "negative"),
        ([100.0] * 13 + [100.05], "neutral"),  # inside the noise band
        ([110.0] + [100.0] * 13 + [103.0], "neutral"),  # rising, but below the VWAP
    ],
)
def test_momentum(closes: list[float], expected: str) -> None:
    frame = ticks("2026-11-20", closes)
    average = 105.0 if closes[0] == 110 else 100.0
    assert momentum(frame, average, 5.0) == expected


def test_momentum_without_vwap_or_atr() -> None:
    assert momentum(ticks("2026-11-20", [100, 101]), None, None) == "positive"
    assert momentum(ticks("2026-11-20", [100]), None, None) == "neutral"


# ── windows ─────────────────────────────────────────────
def test_the_intraday_chart_has_no_warmup() -> None:
    assert bars_to_calendar_days(617, Interval.M5) == 0
    today = date(2026, 11, 20)
    assert fetch_start(today, Interval.M5, Range.D1, 617) == date(2026, 11, 8)


def test_session_interval() -> None:
    assert session_interval(Interval.D1) is Interval.M5
    assert session_interval(Interval.M15) is Interval.M15
    for interval in (Interval.H1, Interval.W1):
        with pytest.raises(ValidationAppError):
            session_interval(interval)


@pytest.mark.parametrize(
    ("interval", "range_"),
    [
        (Interval.D1, Range.D1),
        (Interval.M5, Range.M1),
        (Interval.M15, Range.W1),
        (Interval.H1, Range.Y5),
    ],
)
def test_other_series_have_no_minute_bars(interval: Interval, range_: Range) -> None:
    with pytest.raises(ValidationAppError):
        validate_interval_range(interval, range_)


def test_a_week_is_counted_from_the_last_bar() -> None:
    days = ["2026-11-06", "2026-11-09", "2026-11-12", "2026-11-13"]
    found = visible_bars(bars(days, [1, 2, 3, 4]), date(2026, 11, 22), Range.W1)
    assert found["close"].tolist() == [2, 3, 4]  # seven days up to the 13th, not up to today
