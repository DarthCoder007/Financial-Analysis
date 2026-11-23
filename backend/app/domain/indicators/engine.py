"""Computes indicator frames from an OHLCV DataFrame. Pure and deterministic.

Input frame: DatetimeIndex (UTC, ascending) with float columns open, high, low, close, volume.
"""

import math

import pandas as pd

from app.domain.indicators.atr import atr
from app.domain.indicators.bollinger import bollinger
from app.domain.indicators.macd import macd
from app.domain.indicators.moving_averages import ema, sma
from app.domain.indicators.rsi import rsi
from app.domain.indicators.spec import (
    BandsSpec,
    IndicatorSpec,
    LineSpec,
    MacdSpec,
    parse_indicator_set,
    warmup_bars,
)

SNAPSHOT_SPECS: list[IndicatorSpec] = parse_indicator_set(
    "rsi14,macd,bbands,sma20,sma50,ema200,atr14"
)
SNAPSHOT_WARMUP = max(warmup_bars(s) for s in SNAPSHOT_SPECS)
SNAPSHOT_KEYS: tuple[str, ...] = (
    "close",
    "rsi14",
    "macd",
    "macd_signal",
    "macd_hist",
    "bb_upper",
    "bb_middle",
    "bb_lower",
    "bb_percent_b",
    "bb_bandwidth",
    "sma20",
    "sma50",
    "ema200",
    "atr14",
    "atr14_pct",
    "price_vs_sma20",
    "price_vs_sma50",
    "price_vs_ema200",
)


def compute(frame: pd.DataFrame, spec: IndicatorSpec) -> pd.DataFrame:
    """Returns a DataFrame aligned to `frame.index`; line indicators use the column 'value'."""
    close = frame["close"]
    match spec:
        case LineSpec(indicator="sma", period=p):
            return sma(close, p).to_frame("value")
        case LineSpec(indicator="ema", period=p):
            return ema(close, p).to_frame("value")
        case LineSpec(indicator="rsi", period=p):
            return rsi(close, p).to_frame("value")
        case LineSpec(indicator="atr", period=p):
            return atr(frame["high"], frame["low"], close, p).to_frame("value")
        case MacdSpec(fast=f, slow=s, signal=g):
            return macd(close, f, s, g)
        case BandsSpec(period=p, std=k):
            return bollinger(close, p, k)
    raise AssertionError(f"unhandled spec {spec!r}")  # pragma: no cover


def last_value(series: pd.Series) -> float | None:
    if series.empty:
        return None
    value = float(series.iloc[-1])
    return None if math.isnan(value) else value


def _ratio(a: float | None, b: float | None) -> float | None:
    if a is None or b is None or b == 0:
        return None
    return a / b - 1.0


def snapshot(frame: pd.DataFrame) -> dict[str, float | None]:
    """Latest values of the standard indicator set, plus derived ratios used for scoring."""
    if frame.empty:
        return dict.fromkeys(SNAPSHOT_KEYS)

    close = last_value(frame["close"])
    m = macd(frame["close"])
    bb = bollinger(frame["close"])
    sma20 = last_value(sma(frame["close"], 20))
    sma50 = last_value(sma(frame["close"], 50))
    ema200 = last_value(ema(frame["close"], 200))
    atr14 = last_value(atr(frame["high"], frame["low"], frame["close"], 14))
    return {
        "close": close,
        "rsi14": last_value(rsi(frame["close"], 14)),
        "macd": last_value(m["macd"]),
        "macd_signal": last_value(m["signal"]),
        "macd_hist": last_value(m["hist"]),
        "bb_upper": last_value(bb["upper"]),
        "bb_middle": last_value(bb["middle"]),
        "bb_lower": last_value(bb["lower"]),
        "bb_percent_b": last_value(bb["percent_b"]),
        "bb_bandwidth": last_value(bb["bandwidth"]),
        "sma20": sma20,
        "sma50": sma50,
        "ema200": ema200,
        "atr14": atr14,
        "atr14_pct": None if atr14 is None or not close else atr14 / close,
        "price_vs_sma20": _ratio(close, sma20),
        "price_vs_sma50": _ratio(close, sma50),
        "price_vs_ema200": _ratio(close, ema200),
    }
