"""Weekly main trend and its agreement with the daily chart (pure functions)."""

import numpy as np
import pandas as pd
import pytest

from app.domain.indicators.timeframes import (
    daily_direction,
    timeframe_alignment,
    weekly_bars,
    weekly_trend,
)
from tests.conftest import make_ohlcv


def frame(close: np.ndarray, *, end: str = "2026-11-20", flat: bool = False) -> pd.DataFrame:
    idx = pd.bdate_range(end=end, periods=len(close), tz="UTC", name="t")
    spread = 0.0 if flat else 0.01
    return pd.DataFrame(
        {
            "open": close,
            "high": close * (1 + spread),
            "low": close * (1 - spread),
            "close": close,
            "volume": np.full(len(close), np.nan if flat else 1e6),
        },
        index=idx,
    )


def path(*legs: tuple[float, int]) -> np.ndarray:
    """(daily log return, sessions) pieces, with a little deterministic noise."""
    steps = np.concatenate([np.full(n, r) for r, n in legs])
    noise = 0.002 * np.where(np.arange(len(steps)) % 2, 1.0, -1.0)
    return np.asarray(100 * np.exp(np.cumsum(steps + noise)))


def test_weekly_bars_hold_finished_weeks_only() -> None:
    bars = make_ohlcv(30, seed=1)  # ends on a Friday
    weeks = weekly_bars(bars)
    assert weeks.index[-1] == bars.index[-1]
    last = bars.iloc[-5:]
    assert weeks["open"].iloc[-1] == last["open"].iloc[0]
    assert weeks["high"].iloc[-1] == last["high"].max()
    assert weeks["low"].iloc[-1] == last["low"].min()
    assert weeks["close"].iloc[-1] == last["close"].iloc[-1]
    assert weeks["volume"].iloc[-1] == last["volume"].sum()
    for cut in (1, 2, 4):  # the running week changes nothing
        pd.testing.assert_frame_equal(weekly_bars(bars.iloc[:-cut]), weeks.iloc[:-1])


def test_a_week_without_a_friday_counts_from_the_next_session() -> None:
    bars = make_ohlcv(30, seed=1)
    friday = bars.index[-6]
    holiday = bars.drop(friday)
    assert weekly_bars(holiday.loc[:friday]).index[-1] < friday
    assert weekly_bars(holiday.iloc[:-4]).index[-1] == friday  # Monday is there


@pytest.mark.parametrize(
    ("legs", "kind"),
    [
        ([(0.002, 500)], "aligned_bullish"),
        ([(-0.002, 500)], "aligned_bearish"),
        ([(-0.003, 485), (0.012, 15)], "counter_trend_bounce"),
        ([(0.003, 485), (-0.012, 15)], "pullback_in_uptrend"),
        ([(0.0, 500)], "mixed"),
    ],
)
def test_alignment(legs: list[tuple[float, int]], kind: str) -> None:
    found = timeframe_alignment(frame(path(*legs)))
    assert found is not None
    assert found.kind == kind


def test_a_pullback_below_the_weekly_sma50_is_not_healthy() -> None:
    found = timeframe_alignment(frame(path((0.002, 450), (-0.012, 50))))
    assert found is not None
    assert found.kind != "pullback_in_uptrend"


@pytest.mark.parametrize(
    ("legs", "direction"),
    [
        ([(0.002, 500)], "up"),
        ([(0.003, 420), (-0.012, 60)], "down"),  # far below although the EMA20 is above the SMA50
        ([(0.003, 480), (-0.008, 15)], "up"),  # a correction above the SMA50
        ([(0.002, 440), (-0.055, 5)], "sideways"),  # below the SMA50, the slope has not turned
        ([(0.0, 500)], "sideways"),
    ],
)
def test_weekly_direction(legs: list[tuple[float, int]], direction: str) -> None:
    found = weekly_trend(weekly_bars(frame(path(*legs))))
    assert found is not None
    assert found.direction == direction


def test_weekly_trend_of_a_short_history_uses_the_ema_only() -> None:
    short = weekly_trend(weekly_bars(frame(path((0.002, 200)))))
    assert short is not None
    assert short.price_vs_sma50 is None
    assert short.direction == "up"
    assert weekly_trend(weekly_bars(frame(path((0.002, 100))))) is None
    assert timeframe_alignment(frame(path((0.002, 100)))) is None
    assert timeframe_alignment(frame(path((0.002, 10)))) is None
    assert daily_direction(frame(path((0.002, 10)))) is None


def test_funds_with_one_price_a_day_have_an_alignment() -> None:
    found = timeframe_alignment(frame(path((0.001, 400)), flat=True))
    assert found is not None
    assert found.kind == "aligned_bullish"
    still = timeframe_alignment(frame(np.full(400, 1.0), flat=True))  # no move, no ATR
    assert still is None or still.kind == "mixed"


def test_the_running_week_does_not_repaint_the_weekly_trend() -> None:
    bars = frame(path((-0.003, 485), (0.012, 15)), end="2026-11-18")  # Wednesday
    shocked = bars.copy()
    shocked.iloc[-3:] *= 1.5
    a, b = timeframe_alignment(bars), timeframe_alignment(shocked)
    assert a is not None
    assert b is not None
    assert a.weekly == b.weekly
