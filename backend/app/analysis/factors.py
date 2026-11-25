"""composite.v3 layers on top of the v2 technical score. Pure functions (no I/O, no clock).

  relative strength   5 and 20 session return against the benchmark index; only acts when asset
                      and index diverge: ahead of a falling market, behind a rising one
  volume              last completed session against the 20 session average: at least 1.5 times in
                      the direction of the score strengthens it, a thin session weakens it
  regime              in a bear_volatile market only half of an oversold signal counts and a
                      positive composite score shrinks
  alignment           a positive composite score shrinks in a rise against the weekly trend
  valuation           published P/E and P/B, a small term of the composite score

Every layer is capped and neutral when its data is missing. Any change to a constant or formula
MUST bump SCORING_VERSION (app/analysis/scoring.py).
"""

import math
from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

import pandas as pd

from app.analysis.scoring import TECH_WEIGHTS, TechnicalScore
from app.domain.indicators.timeframes import AlignmentKind
from app.regime.rules import RegimeKind

# ── relative strength ────────────────────────────────────
RS_MAX = 0.10  # largest change of the technical score
RS_WINDOWS: tuple[tuple[int, float, float, float], ...] = (
    # sessions, weight, excess return that counts as large, index move with full effect
    (5, 0.4, 0.05, 0.015),
    (20, 0.6, 0.10, 0.03),
)
RS_MAX_GAP = timedelta(days=7)  # the last common session must be this close to the index's

# ── volume ───────────────────────────────────────────────
VOLUME_AVERAGE = 20
VOLUME_HIGH, VOLUME_LOW = 1.5, 0.75  # last volume / SMA20(volume)
VOLUME_BOOST, VOLUME_CUT = 1.10, 0.90  # factor on the technical score

# ── regime ───────────────────────────────────────────────
REVERSAL_DAMPING = 0.5
BEAR_DAMPING = 0.75  # positive composite score in a bear_volatile market

# ── weekly / daily alignment ─────────────────────────────
COUNTER_TREND_DAMPING = 0.5  # positive composite score of a counter_trend_bounce

# ── valuation ────────────────────────────────────────────
PE_NEUTRAL, PB_NEUTRAL = 12.0, 2.0
VALUATION_SHORT, VALUATION_MEDIUM = 0.02, 0.05  # weight in the composite score
PE_NOT_MEANINGFUL, PB_NOT_MEANINGFUL = -0.5, -1.0  # loss or above 40 / negative equity

VolumeLevel = Literal["high", "normal", "low"]


@dataclass(frozen=True, slots=True)
class RelativeStrength:
    as_of: datetime
    return_5d: float
    return_20d: float
    benchmark_5d: float
    benchmark_20d: float
    score: float  # [-1, 1], 0 unless asset and index diverge

    @property
    def alpha_5d(self) -> float:
        return self.return_5d - self.benchmark_5d

    @property
    def alpha_20d(self) -> float:
        return self.return_20d - self.benchmark_20d


def relative_strength(close: pd.Series, benchmark: pd.Series) -> RelativeStrength | None:
    """Daily closes; only completed sessions both series have are compared."""
    both = pd.concat([close, benchmark], axis=1, join="inner").dropna()
    longest = max(n for n, *_ in RS_WINDOWS)
    if len(both) <= longest or benchmark.index[-1] - both.index[-1] > RS_MAX_GAP:
        return None
    own, index = both.iloc[:, 0], both.iloc[:, 1]
    returns: dict[int, tuple[float, float]] = {}
    score = 0.0
    for n, weight, scale, full in RS_WINDOWS:
        r = float(own.iloc[-1] / own.iloc[-1 - n] - 1.0)
        b = float(index.iloc[-1] / index.iloc[-1 - n] - 1.0)
        if not (math.isfinite(r) and math.isfinite(b)):
            return None
        returns[n] = r, b
        if (r - b) * b < 0:  # ahead of a falling or behind a rising index
            score += weight * math.tanh((r - b) / scale) * min(1.0, abs(b) / full)
    (r5, b5), (r20, b20) = returns[5], returns[20]
    return RelativeStrength(both.index[-1].to_pydatetime(), r5, r20, b5, b20, round(score, 4))


@dataclass(frozen=True, slots=True)
class VolumeCheck:
    as_of: datetime
    last: float
    average: float  # SMA20, including the last session
    ratio: float
    move: float  # return of that session

    @property
    def level(self) -> VolumeLevel:
        if self.ratio >= VOLUME_HIGH:
            return "high"
        return "low" if self.ratio < VOLUME_LOW else "normal"

    def confirms(self, direction: float) -> bool:
        """A high-volume session that moved in `direction` (its sign counts)."""
        return self.level == "high" and self.move * direction > 0

    def factor(self, score: float) -> float:
        if self.level == "low":
            return VOLUME_CUT
        return VOLUME_BOOST if self.confirms(score) else 1.0


def volume_check(bars: pd.DataFrame) -> VolumeCheck | None:
    """`bars`: daily bars of completed sessions. None without usable volume (funds, indices)."""
    bars = bars.dropna(subset=["close"]).tail(VOLUME_AVERAGE)
    volume = bars["volume"]
    if len(bars) < VOLUME_AVERAGE or volume.isna().any():
        return None
    last, average = float(volume.iloc[-1]), float(volume.mean())
    if last <= 0 or average <= 0:
        return None
    close = bars["close"]
    return VolumeCheck(
        as_of=bars.index[-1].to_pydatetime(),
        last=last,
        average=average,
        ratio=round(last / average, 4),
        move=round(float(close.iloc[-1] / close.iloc[-2] - 1.0), 6),
    )


@dataclass(frozen=True, slots=True)
class AdjustedTechnical:
    score: float | None
    base: float | None  # composite.v2 technical score
    relative_strength: float  # effects; base + effects = score
    volume: float
    regime: float
    reversal: bool  # oversold signal against the trend


def adjust_technical(
    tech: TechnicalScore,
    *,
    strength: RelativeStrength | None,
    volume: VolumeCheck | None,
    regime: RegimeKind | None,
) -> AdjustedTechnical:
    oversold = max(tech.mean_reversion or 0.0, 0.0)
    reversal = oversold > 0 and (tech.trend or 0.0) < 0
    if tech.score is None:
        return AdjustedTechnical(None, None, 0.0, 0.0, 0.0, reversal)

    def step(value: float) -> float:
        return round(max(-1.0, min(1.0, value)), 4)

    base = tech.score
    with_rs = step(base + (RS_MAX * strength.score if strength else 0.0))
    with_volume = step(with_rs * (volume.factor(with_rs) if volume else 1.0))
    score = with_volume
    if regime == "bear_volatile":
        share = (1 - REVERSAL_DAMPING) * TECH_WEIGHTS["mean_reversion"]
        score = step(with_volume - share * oversold)
    return AdjustedTechnical(
        score=score,
        base=base,
        relative_strength=round(with_rs - base, 4),
        volume=round(with_volume - with_rs, 4),
        regime=round(score - with_volume, 4),
        reversal=reversal,
    )


def bullish_factor(
    adjusted: AdjustedTechnical,
    regime: RegimeKind | None,
    alignment: AlignmentKind | None = None,
) -> float:
    """Applied to a positive composite score, the strongest protection only (they overlap). Never
    above 1: no alignment or structure has earned more weight in the backtest."""
    factor = 1.0
    if regime == "bear_volatile":
        factor = REVERSAL_DAMPING if adjusted.reversal else BEAR_DAMPING
    if alignment == "counter_trend_bounce":
        factor = min(factor, COUNTER_TREND_DAMPING)
    return factor


def valuation_score(
    pe: float | None, pb: float | None, not_meaningful: Collection[str]
) -> float | None:
    """[-1, 1]: low ratios positive, high ones and a loss negative. None without any ratio."""

    def part(value: float | None, neutral: float, name: str, penalty: float) -> float | None:
        if value is not None and value > 0:
            return -math.tanh(math.log(value / neutral))
        if name in not_meaningful or value is not None:
            return penalty
        return None

    parts = [
        p
        for p in (
            part(pe, PE_NEUTRAL, "pe", PE_NOT_MEANINGFUL),
            part(pb, PB_NEUTRAL, "pb", PB_NOT_MEANINGFUL),
        )
        if p is not None
    ]
    return round(sum(parts) / len(parts), 4) if parts else None
