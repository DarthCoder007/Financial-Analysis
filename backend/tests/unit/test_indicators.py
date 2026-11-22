"""Indicator engine tests.

Rolling indicators (SMA, Bollinger) must equal the `ta` reference exactly. Recursive ones (EMA,
RSI, MACD) use the SMA-seeded TA-Lib/TradingView convention while `ta` seeds with the first value,
so they must agree once the seed has decayed (after the documented warm-up). ATR uses the same
seeding as `ta` and must match everywhere.
"""

import numpy as np
import pandas as pd
import pytest
import ta

from app.domain.indicators import atr, bollinger, ema, macd, rsi, sma, true_range
from app.domain.indicators._core import seeded_recursive_mean
from app.domain.indicators.engine import snapshot

TOL = 1e-6


def _assert_close(actual: pd.Series, expected: pd.Series, *, skip: int = 0) -> None:
    a = actual.to_numpy(dtype="float64")[skip:]
    e = expected.to_numpy(dtype="float64")[skip:]
    both = ~np.isnan(a) & ~np.isnan(e)
    assert both.sum() > 100
    np.testing.assert_allclose(a[both], e[both], rtol=TOL, atol=TOL)


def test_sma_matches_reference_exactly(ohlcv: pd.DataFrame) -> None:
    ref = ta.trend.SMAIndicator(ohlcv["close"], window=50).sma_indicator()
    out = sma(ohlcv["close"], 50)
    assert out.iloc[:49].isna().all()
    _assert_close(out, ref)


def test_sma_known_values() -> None:
    s = pd.Series([1.0, 2.0, 3.0, 4.0, 5.0])
    assert sma(s, 3).tolist()[2:] == [2.0, 3.0, 4.0]


def test_ema_seeded_with_sma_then_recursive() -> None:
    s = pd.Series([2.0, 4.0, 6.0, 8.0, 10.0])
    out = ema(s, 3)  # alpha = 0.5
    assert np.isnan(out.iloc[:2]).all()
    assert out.iloc[2] == pytest.approx(4.0)  # mean(2,4,6)
    assert out.iloc[3] == pytest.approx(6.0)  # 0.5*8 + 0.5*4
    assert out.iloc[4] == pytest.approx(8.0)


@pytest.mark.parametrize("period", [20, 50, 200])
def test_ema_converges_to_reference(ohlcv: pd.DataFrame, period: int) -> None:
    ref = ta.trend.EMAIndicator(ohlcv["close"], window=period).ema_indicator()
    _assert_close(ema(ohlcv["close"], period), ref, skip=12 * period)


def test_rsi_bounds_and_convergence(ohlcv: pd.DataFrame) -> None:
    out = rsi(ohlcv["close"], 14)
    valid = out.dropna()
    assert ((valid >= 0) & (valid <= 100)).all()
    assert out.iloc[:14].isna().all()
    assert not np.isnan(out.iloc[14])
    ref = ta.momentum.RSIIndicator(ohlcv["close"], window=14).rsi()
    _assert_close(out, ref, skip=400)


def test_rsi_edge_cases() -> None:
    rising = pd.Series(np.arange(1.0, 40.0))
    flat = pd.Series(np.full(40, 5.0))
    assert rsi(rising, 14).iloc[-1] == 100.0
    assert rsi(flat, 14).iloc[-1] == 50.0


def test_macd_converges_to_reference(ohlcv: pd.DataFrame) -> None:
    out = macd(ohlcv["close"])
    ref = ta.trend.MACD(ohlcv["close"], window_slow=26, window_fast=12, window_sign=9)
    _assert_close(out["macd"], ref.macd(), skip=400)
    _assert_close(out["signal"], ref.macd_signal(), skip=400)
    _assert_close(out["hist"], ref.macd_diff(), skip=400)
    np.testing.assert_allclose(
        (out["macd"] - out["signal"]).dropna(), out["hist"].dropna(), atol=1e-12
    )


def test_macd_rejects_inverted_periods(ohlcv: pd.DataFrame) -> None:
    with pytest.raises(ValueError, match="fast period"):
        macd(ohlcv["close"], fast=26, slow=12)


def test_bollinger_matches_reference_exactly(ohlcv: pd.DataFrame) -> None:
    out = bollinger(ohlcv["close"], 20, 2.0)
    ref = ta.volatility.BollingerBands(ohlcv["close"], window=20, window_dev=2)
    _assert_close(out["upper"], ref.bollinger_hband())
    _assert_close(out["middle"], ref.bollinger_mavg())
    _assert_close(out["lower"], ref.bollinger_lband())
    _assert_close(out["percent_b"], ref.bollinger_pband())
    assert (out["upper"].dropna() >= out["lower"].dropna()).all()


def test_atr_matches_reference_exactly(ohlcv: pd.DataFrame) -> None:
    out = atr(ohlcv["high"], ohlcv["low"], ohlcv["close"], 14)
    ref = ta.volatility.AverageTrueRange(
        ohlcv["high"], ohlcv["low"], ohlcv["close"], window=14
    ).average_true_range()
    _assert_close(out, ref, skip=13)
    assert out.iloc[:13].isna().all()


def test_true_range_first_bar_is_high_minus_low(ohlcv: pd.DataFrame) -> None:
    tr = true_range(ohlcv["high"], ohlcv["low"], ohlcv["close"])
    assert tr.iloc[0] == pytest.approx(ohlcv["high"].iloc[0] - ohlcv["low"].iloc[0])
    assert (tr >= 0).all()


def test_seeded_mean_short_input_is_all_nan() -> None:
    assert np.isnan(seeded_recursive_mean(np.array([1.0, 2.0]), 5, 0.5)).all()


def test_engine_is_deterministic(ohlcv: pd.DataFrame) -> None:
    assert snapshot(ohlcv) == snapshot(ohlcv.copy())


def test_snapshot_ratios(ohlcv: pd.DataFrame) -> None:
    snap = snapshot(ohlcv)
    assert snap["close"] == pytest.approx(ohlcv["close"].iloc[-1])
    assert snap["price_vs_sma50"] == pytest.approx(snap["close"] / snap["sma50"] - 1)  # type: ignore[operator]
    assert snap["atr14_pct"] == pytest.approx(snap["atr14"] / snap["close"])  # type: ignore[operator]


def test_snapshot_empty_frame() -> None:
    empty = pd.DataFrame(columns=["open", "high", "low", "close", "volume"], dtype="float64")
    assert all(v is None for v in snapshot(empty).values())
