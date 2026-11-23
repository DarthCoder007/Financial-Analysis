import numpy as np
import pandas as pd
import pytest

from app.analysis.scoring import technical_score
from app.analysis.status import technical_status
from app.domain.indicators.engine import snapshot
from app.schemas.common import TechnicalStatus
from tests.conftest import make_ohlcv


def _frame(drift: float, *, noise: float = 0.012, n: int = 126, seed: int = 2) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    close = 100 * np.exp(np.cumsum(drift + noise * rng.choice([-1.0, 1.0], n)))
    idx = pd.bdate_range(end="2026-11-20", periods=n, tz="UTC")
    return pd.DataFrame(
        {"open": close, "high": close * 1.005, "low": close * 0.995, "close": close, "volume": 1e6},
        index=idx,
    )


def _wave(tail: list[float]) -> pd.DataFrame:
    """A calm series followed by the given daily returns."""
    frame = _frame(0.0, noise=0.0)
    ret = np.array([0.01, -0.01] * 63)
    ret[-len(tail) :] = tail
    close = 100 * np.cumprod(1 + ret)
    return frame.assign(close=close, high=close * 1.005, low=close * 0.995)


@pytest.mark.parametrize(
    ("tail", "expected"),
    [
        ([0.012, -0.006] * 6, TechnicalStatus.UPTREND),
        ([-0.012, 0.006] * 6, TechnicalStatus.DOWNTREND),
        ([0.01, -0.01] * 6, TechnicalStatus.SIDEWAYS),
        ([0.02] * 12, TechnicalStatus.OVERBOUGHT),  # wins over the uptrend
        ([-0.02] * 12, TechnicalStatus.OVERSOLD),  # wins over the downtrend
    ],
)
def test_status(tail: list[float], expected: TechnicalStatus) -> None:
    assert technical_status(_wave(tail)) is expected


def test_flat_prices_and_short_history() -> None:
    assert technical_status(_wave([0.0] * 2).tail(10)) is None  # no RSI yet
    assert technical_status(_wave([0.01, -0.01]).tail(40)) is None  # no SMA50 yet
    assert technical_status(_wave([0.02] * 20).tail(30)) is TechnicalStatus.OVERBOUGHT
    nav = make_ohlcv(126).assign(volume=np.nan)  # funds have no volume
    assert technical_status(nav) is not None


def test_trends_agree_with_the_report_momentum_and_the_averages() -> None:
    bars = make_ohlcv(1200, seed=9)
    seen = set()
    for end in range(200, 1200, 7):
        window = bars.iloc[end - 126 : end]
        status = technical_status(window)
        seen.add(status)
        snap = snapshot(window)
        momentum = technical_score(snap, window).momentum_label
        close, sma20, sma50 = snap["close"], snap["sma20"], snap["sma50"]
        assert close is not None
        assert sma20 is not None
        assert sma50 is not None
        if status is TechnicalStatus.UPTREND:
            assert momentum == "positive"
            assert close > max(sma20, sma50)
        if status is TechnicalStatus.DOWNTREND:
            assert momentum == "negative"
            assert close < min(sma20, sma50)
    assert seen == set(TechnicalStatus)


def test_the_window_is_long_enough_for_stable_values() -> None:
    bars = make_ohlcv(1200, seed=5)
    same = sum(
        technical_status(bars.iloc[end - 126 : end]) is technical_status(bars.iloc[end - 600 : end])
        for end in range(600, 1200, 5)
    )
    assert same >= 118  # of 120: differences only when a value sits on a threshold
