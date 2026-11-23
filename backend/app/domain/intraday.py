"""Figures of the last trading day from its intraday bars. Pure (no I/O, no clock).

They describe the session; nothing here is part of a score or a forecast.
"""

import math
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

import pandas as pd

from app.domain.indicators.atr import atr
from app.domain.market_hours import local_date
from app.schemas.common import Market

Momentum = Literal["positive", "negative", "neutral"]

MOMENTUM_WINDOW = timedelta(hours=1)
NOISE_SHARE = 0.08  # of the daily ATR: moves of this size are the usual hourly noise
NOISE_FALLBACK = 0.0015  # share of the price, without a daily ATR


@dataclass(frozen=True, slots=True)
class Session:
    day: date
    bars: pd.DataFrame
    earlier_close: float | None  # last bar of the session before, if it was loaded
    earlier_day: date | None


def last_session_bars(bars: pd.DataFrame, market: Market) -> Session | None:
    """The bars of the last exchange-local date that has any."""
    bars = bars.dropna(subset=["open", "high", "low", "close"])
    if bars.empty:
        return None
    days = [local_date(market, t.to_pydatetime()) for t in bars.index]
    day = days[-1]
    first = days.index(day)
    if first == 0:
        return Session(day, bars, None, None)
    return Session(day, bars.iloc[first:], float(bars["close"].iloc[first - 1]), days[first - 1])


def vwap(bars: pd.DataFrame) -> float | None:
    """Typical price weighted by volume; None for a series without volume (indices)."""
    volume = bars["volume"].fillna(0.0)
    total = float(volume.sum())
    if total <= 0:
        return None
    typical = (bars["high"] + bars["low"] + bars["close"]) / 3.0
    return float((typical * volume).sum() / total)


def previous_close(daily: pd.DataFrame | None, session: Session) -> float | None:
    """Official close before the session. Daily data that has not caught up with the intraday
    feed yet would name an older day: then the last bar of the day before counts."""
    if daily is None or daily.empty:
        return session.earlier_close
    before = daily["close"].loc[daily.index < pd.Timestamp(session.day, tz="UTC")]
    if before.empty:
        return session.earlier_close
    if session.earlier_day is not None and before.index[-1].date() < session.earlier_day:
        return session.earlier_close
    return float(before.iloc[-1])


def daily_atr(daily: pd.DataFrame | None) -> float | None:
    if daily is None or daily.empty:
        return None
    value = float(atr(daily["high"], daily["low"], daily["close"], 14).iloc[-1])
    return value if math.isfinite(value) and value > 0 else None


def momentum(bars: pd.DataFrame, average: float | None, atr_value: float | None) -> Momentum:
    """Move of the last hour (or since the open, earlier in the session), confirmed by the position
    to the VWAP where there is one. Both have to leave the band of the usual noise."""
    close = float(bars["close"].iloc[-1])
    cut = bars.index[-1] - MOMENTUM_WINDOW
    earlier = bars.loc[bars.index <= cut, "close"]
    base = float(earlier.iloc[-1]) if not earlier.empty else float(bars["open"].iloc[0])
    band = NOISE_SHARE * atr_value if atr_value else NOISE_FALLBACK * close
    moves = [close - base] if average is None else [close - base, close - average]
    if all(m > band for m in moves):
        return "positive"
    if all(m < -band for m in moves):
        return "negative"
    return "neutral"
