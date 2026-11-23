"""Market regime of a benchmark index. Pure (no I/O, no clock); daily bars of completed sessions.

  bear_volatile  close < SMA50 < EMA200 with a falling index, or an index that fell 3% in 20 days
                 while its ATR% is in the top decile of the last year
  bull           close > SMA50 > EMA200, rising over 20 days and not stressed
  sideways       everything else

It describes the index as it is; it is not a forecast. Any change to a constant or rule here MUST
bump SCORING_VERSION (app/analysis/scoring.py).
"""

import math
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

import pandas as pd

from app.domain.indicators.atr import atr
from app.domain.indicators.moving_averages import ema, sma

RegimeKind = Literal["bull", "sideways", "bear_volatile"]

RETURN_DAYS = 20
VOL_LOOKBACK = 252  # sessions the ATR% percentile refers to
VOL_MIN = 120
STRESS_PERCENTILE = 0.90
STRESS_RETURN = -0.03


@dataclass(frozen=True, slots=True)
class Regime:
    kind: RegimeKind
    as_of: datetime
    close: float
    sma50: float
    ema200: float
    return_20d: float
    volatility_percentile: float  # share of the last year's sessions with a lower or equal ATR%


def classify(bars: pd.DataFrame) -> Regime | None:
    """None when the history is too short for EMA200 or the volatility percentile."""
    bars = bars.dropna(subset=["high", "low", "close"])
    if len(bars) <= RETURN_DAYS:
        return None
    closes = bars["close"]
    close = float(closes.iloc[-1])
    sma50 = float(sma(closes, 50).iloc[-1])
    ema200 = float(ema(closes, 200).iloc[-1])
    change = close / float(closes.iloc[-1 - RETURN_DAYS]) - 1.0
    atr_pct = (atr(bars["high"], bars["low"], closes, 14) / closes).dropna().tail(VOL_LOOKBACK)
    if len(atr_pct) < VOL_MIN or not all(math.isfinite(v) for v in (sma50, ema200, change)):
        return None
    percentile = float((atr_pct <= atr_pct.iloc[-1]).mean())
    stressed = percentile >= STRESS_PERCENTILE and change <= STRESS_RETURN
    kind: RegimeKind = "sideways"
    if stressed or (close < sma50 < ema200 and change < 0):
        kind = "bear_volatile"
    elif close > sma50 > ema200 and change > 0:
        kind = "bull"
    return Regime(
        kind=kind,
        as_of=bars.index[-1].to_pydatetime(),
        close=close,
        sma50=sma50,
        ema200=ema200,
        return_20d=round(change, 6),
        volatility_percentile=round(percentile, 4),
    )
