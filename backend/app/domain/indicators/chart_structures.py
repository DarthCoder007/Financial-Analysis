"""Verifiable chart structures of the daily bars. Pure (no I/O, no clock).

  divergence    price makes a lower low (higher high) while RSI(14) or the MACD histogram makes a
                higher low (lower high) at the same confirmed pivots
  squeeze       Bollinger bandwidth within the narrowest 15 % of the last 120 sessions; leaving the
                band afterwards is a breakout only with volume
  levels        what the last sessions did at the nearest support / resistance, SMA50 and EMA200

They describe the chart: none of them is part of a score (measured in ADR 0016). Bars must be of
completed sessions. Funds have one price a day: only the divergence, which uses closes, applies.
"""

import math
from dataclasses import dataclass
from datetime import date
from typing import Literal

import numpy as np
import numpy.typing as npt
import pandas as pd

from app.domain.indicators.atr import atr
from app.domain.indicators.bollinger import bollinger
from app.domain.indicators.macd import macd
from app.domain.indicators.moving_averages import ema, sma
from app.domain.indicators.rsi import rsi

Floats = npt.NDArray[np.float64]

StructureKind = Literal[
    "bullish_divergence",
    "bearish_divergence",
    "bollinger_squeeze",
    "squeeze_breakout_up",
    "squeeze_breakout_down",
    "support_retest",
    "support_breakdown",
    "resistance_breakout",
    "resistance_rejection",
]
StructureDirection = Literal["bullish", "bearish", "neutral"]
LevelName = Literal["support", "resistance", "sma50", "ema200"]
Basis = Literal["rsi", "macd"]

# ── divergence ───────────────────────────────────────────
DIVERGENCE_LOOKBACK = 45  # both pivots lie within these bars
PIVOT_SPAN = 3  # bars on each side a pivot has to dominate
PIVOT_MIN_GAP = 8  # bars between the two pivots
PIVOT_MAX_AGE = 12  # the newer pivot is this recent
PRICE_STEP_ATR = 0.5  # the newer pivot is beyond the older one by this share of the ATR
RSI_STEP = 3.0  # points
RSI_LOW_ZONE, RSI_HIGH_ZONE = 45.0, 55.0  # the older pivot: weak at a low, strong at a high
MACD_STEP_ATR = 0.05  # histogram change in ATR units

# ── squeeze ──────────────────────────────────────────────
SQUEEZE_LOOKBACK = 120
SQUEEZE_SHARE = 0.15
SQUEEZE_MEMORY = 5  # a breakout follows a squeeze seen on one of these bars
BREAKOUT_VOLUME = 1.3  # volume / SMA20(volume)
VOLUME_AVERAGE = 20

# ── levels ───────────────────────────────────────────────
EVENT_BARS = 3  # sessions an event stays current
LEVEL_WINDOWS = (20, 60)
TOUCH_ATR = 0.25  # distance to a level that counts as a touch
BOUNCE_ATR = 0.75  # move away from the extreme after a touch
MIN_BARS = 80


@dataclass(frozen=True, slots=True)
class ChartStructure:
    kind: StructureKind
    direction: StructureDirection
    day: date  # session that completed it
    since: date | None = None  # older pivot of a divergence
    basis: tuple[Basis, ...] = ()  # indicators that diverge
    level: float | None = None
    level_name: LevelName | None = None
    percentile: float | None = None  # bandwidth rank of a squeeze
    volume_ratio: float | None = None  # of the session in `day`

    @property
    def volume_confirmed(self) -> bool:
        return self.volume_ratio is not None and self.volume_ratio >= BREAKOUT_VOLUME


# ── divergence ───────────────────────────────────────────
def _pivots(values: Floats, first: int) -> list[int]:
    """Lows that are below everything within PIVOT_SPAN bars, oldest first. The bars after a pivot
    confirm it, so a pivot never changes once it is found."""
    found = []
    for i in range(max(first, PIVOT_SPAN), len(values) - PIVOT_SPAN):
        near = np.delete(values[i - PIVOT_SPAN : i + PIVOT_SPAN + 1], PIVOT_SPAN)
        if values[i] < near.min():
            found.append(i)
    return found


def _divergence(
    close: pd.Series, strength: Floats, hist: Floats, atr14: Floats, *, up: bool
) -> ChartStructure | None:
    sign = 1.0 if up else -1.0
    c = sign * close.to_numpy(dtype=float)  # lows of the mirrored series are highs
    last = len(c) - 1
    pivots = _pivots(c, max(0, len(c) - DIVERGENCE_LOOKBACK))
    if not pivots or last - pivots[-1] > PIVOT_MAX_AGE:
        return None
    new = pivots[-1]
    unit = float(atr14[new])
    if not (math.isfinite(unit) and unit > 0) or c[new:].min() < c[new]:
        return None
    for old in reversed(pivots[:-1]):
        if new - old < PIVOT_MIN_GAP:
            continue
        if c[old:new].min() < c[new] or c[old] - c[new] < PRICE_STEP_ATR * unit:
            continue
        basis: list[Basis] = []
        weak = strength[old] <= RSI_LOW_ZONE if up else strength[old] >= RSI_HIGH_ZONE
        if weak and sign * (strength[new] - strength[old]) >= RSI_STEP:
            basis.append("rsi")
        if sign * hist[old] < 0 and sign * (hist[new] - hist[old]) >= MACD_STEP_ATR * unit:
            basis.append("macd")
        if basis:
            return ChartStructure(
                kind="bullish_divergence" if up else "bearish_divergence",
                direction="bullish" if up else "bearish",
                day=close.index[new].date(),
                since=close.index[old].date(),
                basis=tuple(basis),
            )
    return None


# ── squeeze ──────────────────────────────────────────────
def _rank(width: Floats, i: int) -> float | None:
    """Share of the last SQUEEZE_LOOKBACK bandwidths that are not above the one of bar `i`."""
    if i + 1 < SQUEEZE_LOOKBACK:
        return None
    window = width[i + 1 - SQUEEZE_LOOKBACK : i + 1]
    if not np.isfinite(window).all() or window[-1] <= 0:
        return None
    return float((window <= window[-1]).mean())


def _squeeze(close: pd.Series, bands: pd.DataFrame, ratio: Floats | None) -> ChartStructure | None:
    width = bands["bandwidth"].to_numpy(dtype=float)
    upper, lower = bands["upper"].to_numpy(dtype=float), bands["lower"].to_numpy(dtype=float)
    c = close.to_numpy(dtype=float)
    last = len(c) - 1
    if ratio is not None:
        for i in range(last, last - EVENT_BARS, -1):
            if i < 1 or not ratio[i] >= BREAKOUT_VOLUME:
                continue
            ranks = [_rank(width, k) for k in range(i - SQUEEZE_MEMORY, i)]
            if not any(r is not None and r <= SQUEEZE_SHARE for r in ranks):
                continue
            for up, band in ((True, upper), (False, lower)):
                sign = 1.0 if up else -1.0
                left = sign * (c[i - 1] - band[i - 1]) <= 0 < sign * (c[i] - band[i])
                if left and sign * (c[last] - band[i]) > 0:  # and has not come back inside
                    return ChartStructure(
                        kind="squeeze_breakout_up" if up else "squeeze_breakout_down",
                        direction="bullish" if up else "bearish",
                        day=close.index[i].date(),
                        volume_ratio=round(float(ratio[i]), 2),
                    )
    rank = _rank(width, last)
    if rank is None or rank > SQUEEZE_SHARE:
        return None
    return ChartStructure(
        kind="bollinger_squeeze",
        direction="neutral",
        day=close.index[last].date(),
        percentile=round(rank, 4),
    )


# ── levels ───────────────────────────────────────────────
def _nearest_extremes(bars: pd.DataFrame, before: float) -> dict[LevelName, float]:
    """Nearest 20 / 60 session low below and high above the close before the event window."""
    past = bars.iloc[:-EVENT_BARS]
    lows = [float(past["low"].tail(n).min()) for n in LEVEL_WINDOWS]
    highs = [float(past["high"].tail(n).max()) for n in LEVEL_WINDOWS]
    found: dict[LevelName, float] = {}
    if below := [v for v in lows if v < before]:
        found["support"] = max(below)
    if above := [v for v in highs if v > before]:
        found["resistance"] = min(above)
    return found


def _level_event(
    bars: pd.DataFrame, name: LevelName, line: Floats, unit: float, ratio: Floats | None
) -> ChartStructure | None:
    """What the last EVENT_BARS sessions did at `line` (its value on the bar before them first)."""
    recent = bars.iloc[-EVENT_BARS:]
    before = float(bars["close"].iloc[-EVENT_BARS - 1])
    close = recent["close"].to_numpy(dtype=float)
    if not np.isfinite(line).all() or before == line[0]:
        return None
    above = before > line[0]
    sign = 1.0 if above else -1.0  # the side the price comes from
    gap = sign * (close - line[1:])  # negative: beyond the level
    extreme = recent["low"] if above else recent["high"]
    touch = sign * (extreme.to_numpy(dtype=float) - line[1:])
    last = float(gap[-1])
    if last < -TOUCH_ATR * unit:
        i = int(np.argmax(gap < 0))  # first close beyond the level
        kind: StructureKind = "support_breakdown" if above else "resistance_breakout"
        direction: StructureDirection = "bearish" if above else "bullish"
    else:
        i = int(np.argmin(touch))
        near = touch[i] <= TOUCH_ATR * unit and (gap >= -TOUCH_ATR * unit).all()
        if not near or last <= TOUCH_ATR * unit or last - touch[i] < BOUNCE_ATR * unit:
            return None
        kind = "support_retest" if above else "resistance_rejection"
        direction = "bullish" if above else "bearish"
    at = len(bars) - EVENT_BARS + i
    return ChartStructure(
        kind=kind,
        direction=direction,
        day=bars.index[at].date(),
        level=float(line[-1]),
        level_name=name,
        volume_ratio=None if ratio is None else round(float(ratio[at]), 2),
    )


def _levels(bars: pd.DataFrame, unit: float, ratio: Floats | None) -> list[ChartStructure]:
    close = bars["close"]
    size = EVENT_BARS + 1
    lines: list[tuple[LevelName, Floats]] = [
        (name, np.full(size, value))
        for name, value in _nearest_extremes(bars, float(close.iloc[-size])).items()
    ]
    lines.append(("ema200", ema(close, 200).tail(size).to_numpy(dtype=float)))
    lines.append(("sma50", sma(close, 50).tail(size).to_numpy(dtype=float)))
    found: list[ChartStructure] = []
    for name, line in lines:
        event = _level_event(bars, name, line, unit, ratio)
        if event is not None and all(e.kind != event.kind for e in found):
            found.append(event)  # one per kind, the main levels first
    return found


# ── all ──────────────────────────────────────────────────
def volume_ratios(bars: pd.DataFrame) -> Floats | None:
    """Volume / SMA20(volume) per bar; None without usable recent volume (funds, indices)."""
    volume = bars["volume"]
    recent = volume.tail(VOLUME_AVERAGE + EVENT_BARS)
    if len(recent) < VOLUME_AVERAGE + EVENT_BARS or recent.isna().any() or (recent <= 0).any():
        return None
    result: Floats = (volume / sma(volume, VOLUME_AVERAGE)).to_numpy(dtype=float)
    return result


def chart_structures(bars: pd.DataFrame, *, close_only: bool = False) -> list[ChartStructure]:
    """Structures that are current on the last bar, most telling first. `close_only`: one price a
    day (funds). Empty when the history is too short."""
    bars = bars.dropna(subset=["close"])
    if len(bars) < MIN_BARS:
        return []
    close = bars["close"]
    atr14 = atr(bars["high"], bars["low"], close, 14).to_numpy(dtype=float)
    strength = rsi(close, 14).to_numpy(dtype=float)
    hist = macd(close)["hist"].to_numpy(dtype=float)
    out = [
        found
        for up in (True, False)
        if (found := _divergence(close, strength, hist, atr14, up=up)) is not None
    ]
    if close_only:
        return out
    ratio = volume_ratios(bars)
    squeeze = _squeeze(close, bollinger(close), ratio)
    unit = float(atr14[-1])
    if math.isfinite(unit) and unit > 0:
        out += _levels(bars, unit, ratio)
    if squeeze is not None:
        out.insert(len(out) if squeeze.kind == "bollinger_squeeze" else 0, squeeze)
    return out
