"""The close that would invalidate the directional scenario. Pure and deterministic.

The reference is the more probable of the bullish and bearish scenarios (the base scenario has no
direction). Its level lies beyond the nearest support or resistance at a usable distance, otherwise
two average true ranges away from the last close. Part of SCORING_VERSION.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from app.analysis.facts import fnum

NEAREST, FARTHEST = 0.5, 3.0  # usable distance of a support/resistance, in ATR
BUFFER = 0.25  # beyond the level, in ATR
DEFAULT_DISTANCE = 2.0
MIN_SHARE = 0.5  # a level below the price never lies under half of it

CURRENCY_SIGN = {"TRY": "₺", "USD": "$", "EUR": "€"}


@dataclass(frozen=True, slots=True)
class Invalidation:
    scenario: Literal["bullish", "bearish"]
    level: float
    condition: str


def invalidation(
    *,
    close: float | None,
    atr: float | None,
    support: Sequence[float],  # nearest first, below the close
    resistance: Sequence[float],  # nearest first, above the close
    bullish: float,
    bearish: float,
    decimals: int,
    currency: str,
    weekly: bool = False,
    nav: bool = False,
) -> Invalidation | None:
    """None without a close or an ATR (too little history)."""
    if close is None or close <= 0 or atr is None or atr <= 0:
        return None
    scenario: Literal["bullish", "bearish"] = "bearish" if bearish > bullish else "bullish"
    sign = -1.0 if scenario == "bullish" else 1.0
    levels = support if scenario == "bullish" else resistance
    usable = (v for v in levels if NEAREST * atr <= sign * (v - close) <= FARTHEST * atr)
    nearest = next(usable, None)
    if nearest is None:
        raw = close + sign * DEFAULT_DISTANCE * atr
    else:
        raw = nearest + sign * BUFFER * atr
    level = round(max(raw, close * MIN_SHARE), decimals)
    if level <= 0 or level == round(close, decimals):
        return None
    side = "altında" if scenario == "bullish" else "üzerinde"
    what = "yükseliş" if scenario == "bullish" else "düşüş"
    period = "haftalık" if weekly else "günlük"
    event = f"açıklanan {period} fiyat" if nav else f"{period} kapanış"
    price = f"{fnum(level, decimals)} {CURRENCY_SIGN.get(currency, currency)}".strip()
    condition = f"{price} {side} {event} {what} senaryosunu geçersiz kılar"
    return Invalidation(scenario, level, condition)
