"""One-word description of the current daily chart for list rows. Pure; describes, never predicts.

Momentum uses the same formula and threshold as the analysis report.
"""

import pandas as pd

from app.analysis.scoring import LABEL_MOMENTUM, momentum_component
from app.domain.indicators.atr import atr
from app.domain.indicators.engine import last_value
from app.domain.indicators.macd import macd
from app.domain.indicators.moving_averages import sma
from app.domain.indicators.rsi import rsi
from app.schemas.common import TechnicalStatus

RSI_OVERBOUGHT, RSI_OVERSOLD = 70.0, 30.0
SHORT_MA, LONG_MA = 20, 50


def technical_status(bars: pd.DataFrame) -> TechnicalStatus | None:
    """None when the history is too short to say anything."""
    close = bars["close"]
    rsi14 = last_value(rsi(close, 14))
    if rsi14 is None:
        return None
    if rsi14 >= RSI_OVERBOUGHT:
        return TechnicalStatus.OVERBOUGHT
    if rsi14 <= RSI_OVERSOLD:
        return TechnicalStatus.OVERSOLD
    price = last_value(close)
    short, long = last_value(sma(close, SHORT_MA)), last_value(sma(close, LONG_MA))
    if price is None or short is None or long is None:
        return None
    momentum = momentum_component(
        rsi14=rsi14,
        macd_hist=last_value(macd(close)["hist"]),
        atr14=last_value(atr(bars["high"], bars["low"], close, 14)),
        close=price,
    )
    if momentum is None:
        return None
    if price > max(short, long) and momentum > LABEL_MOMENTUM:
        return TechnicalStatus.UPTREND
    if price < min(short, long) and momentum < -LABEL_MOMENTUM:
        return TechnicalStatus.DOWNTREND
    return TechnicalStatus.SIDEWAYS
