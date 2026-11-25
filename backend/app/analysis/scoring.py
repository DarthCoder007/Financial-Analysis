"""Deterministic, versioned scoring: indicators + news sentiment -> scenario probabilities.

Pure functions (no I/O, no clock). Any change to a constant or formula here MUST bump
SCORING_VERSION — it is stored in every AnalysisReport (`model.scoring_version`).

Pipeline:
  technical_score(snapshot, frame)  -> T ∈ [-1, 1] (trend, momentum, mean-reversion components)
  aggregate_sentiment(items, now)   -> S ∈ [-1, 1] (time-decayed, importance/confidence weighted,
                                       shrunk toward 0 when evidence is thin) or None
  composite(T, S)                   -> C ∈ [-1, 1]
  uncertainty(...)                  -> U ∈ [0, 1]
  scenario_probabilities(C, U, p)   -> {bullish, base, bearish}, softmax, sums to exactly 1.0

v2 (2026-11-23): scenario parameters were calibrated per horizon on historical prices, see
docs/backtest/ and ADR 0002. T, S and C are unchanged from v1.

v3 (2026-11-23): T is adjusted by relative strength, volume confirmation and the market regime,
C by valuation (app/analysis/factors.py, app/regime/rules.py, app/analysis/invalidation.py; same
version rule). The scenario parameters are unchanged: in the backtest the new layers add no skill
(log-loss and rank IC are marginally worse than v2, ADR 0011). They are context, so every one of
them is capped and probabilities stay close to v2.

v4 (2026-11-25): S counts stories instead of items (app/news/stories.py): copies and follow-ups of
one event weigh as much as its heaviest item. T, C and the scenario parameters are unchanged. The
backtest has no news history, so this is not measured (ADR 0015).

v5 (2026-11-25): a positive C is scaled down in a rise against the weekly main trend and in a
bear_volatile market (factors.bullish_factor). Nothing is ever scaled up: chart structures and
the other alignments have no effect (measured in docs/backtest/ and ADR 0016).

v5.1 (2026-11-25): without the bear_volatile factor 0.75 of v5, which the backtest did not support.
Left of v5: the factor 0.5 in a rise against the weekly trend. Oversold reversals in a
bear_volatile market keep the 0.5 they have had since v3.
"""

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

import pandas as pd

from app.news.stories import IMPORTANCE_WEIGHT, Story

SCORING_VERSION = "composite.v5.1"

ScenarioKind = Literal["bullish", "base", "bearish"]
SCENARIOS: tuple[ScenarioKind, ...] = ("bullish", "base", "bearish")

# ── technical ────────────────────────────────────────────
TECH_WEIGHTS = {"trend": 0.50, "momentum": 0.35, "mean_reversion": 0.15}
TREND_SCALE = {"price_vs_sma50": 0.05, "price_vs_ema200": 0.10, "sma20_vs_sma50": 0.03}
TREND_WEIGHTS = {"price_vs_sma50": 0.40, "price_vs_ema200": 0.35, "sma20_vs_sma50": 0.25}
RSI_MOMENTUM_SPAN = 20.0  # (RSI-50)/20, clipped
MACD_ATR_SCALE = 0.25  # hist / (0.25*ATR) through tanh
LABEL_TREND, LABEL_MOMENTUM = 0.25, 0.20
VOL_HIGH, VOL_LOW = 1.30, 0.75  # ATR% vs its own median over VOL_LOOKBACK bars
VOL_LOOKBACK = 120

# ── sentiment ────────────────────────────────────────────
SENTIMENT_SHRINK_K = 1.5  # S_eff = S * n_eff / (n_eff + K)

# Extra uncertainty while the benchmark index is in the bear_volatile regime.
BEAR_UNCERTAINTY = 0.15

# ── composite & scenarios ────────────────────────────────
W_TECH, W_SENT = 0.65, 0.35
PROB_DECIMALS = 4
CONFIDENCE_HIGH, CONFIDENCE_MEDIUM = 0.55, 0.45  # probability of the dominant scenario


@dataclass(frozen=True, slots=True)
class ScenarioParams:
    """Scenario logits: bullish = gain*C, base = base + uncertainty_gain*U, bearish = -gain*C."""

    gain: float
    base: float
    uncertainty_gain: float


# Best symmetric fit on the training period. No bullish intercept: the sample's upward drift
# (surviving large caps, TRY inflation) is not a property of the asset being analysed. The gains
# still absorb part of that drift, so they are an upper bound: with drift estimated separately they
# are about 0.04 (short) and 0.0 (medium). The score has no proven directional skill (ADR 0002),
# which is why "base" dominates and confidence is "low" in practically every report.
SCENARIO_SHORT = ScenarioParams(gain=0.20, base=0.38, uncertainty_gain=0.07)
SCENARIO_MEDIUM = ScenarioParams(gain=0.32, base=0.28, uncertainty_gain=0.0)


def _clip(x: float, lo: float = -1.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


def _wmean(pairs: Iterable[tuple[float | None, float]]) -> float | None:
    num = den = 0.0
    for value, weight in pairs:
        if value is not None:
            num += value * weight
            den += weight
    return None if den == 0 else num / den


@dataclass(frozen=True, slots=True)
class TechnicalScore:
    score: float | None
    trend: float | None
    momentum: float | None
    mean_reversion: float | None
    trend_label: Literal["up", "down", "sideways"]
    momentum_label: Literal["positive", "negative", "neutral"]
    volatility_label: Literal["low", "normal", "high"]
    atr_pct_ratio: float | None  # current ATR% / median ATR%
    missing: tuple[str, ...]  # snapshot keys that were unavailable


def _atr_pct_ratio(frame: pd.DataFrame, atr_pct: float | None) -> float | None:
    if atr_pct is None or frame.empty or len(frame) < 30:
        return None
    from app.domain.indicators.atr import atr  # local import keeps module import light

    series = atr(frame["high"], frame["low"], frame["close"], 14) / frame["close"]
    median = float(series.tail(VOL_LOOKBACK).median())
    if not math.isfinite(median) or median <= 0:
        return None
    return atr_pct / median


def momentum_component(
    *, rsi14: float | None, macd_hist: float | None, atr14: float | None, close: float | None
) -> float | None:
    m_rsi = None if rsi14 is None else _clip((rsi14 - 50.0) / RSI_MOMENTUM_SPAN)
    scale = (atr14 if atr14 else (close or 0) * 0.01) * MACD_ATR_SCALE
    m_macd = None if macd_hist is None or scale <= 0 else math.tanh(macd_hist / scale)
    return _wmean([(m_rsi, 0.5), (m_macd, 0.5)])


def technical_score(snap: dict[str, float | None], frame: pd.DataFrame) -> TechnicalScore:
    g = snap.get
    missing = tuple(
        k
        for k in ("rsi14", "macd_hist", "sma50", "ema200", "bb_percent_b", "atr14")
        if g(k) is None
    )
    sma20, sma50 = g("sma20"), g("sma50")
    trend_inputs = {
        "price_vs_sma50": g("price_vs_sma50"),
        "price_vs_ema200": g("price_vs_ema200"),
        "sma20_vs_sma50": (sma20 / sma50 - 1.0) if sma20 is not None and sma50 else None,
    }
    trend = _wmean(
        (None if v is None else math.tanh(v / TREND_SCALE[k]), TREND_WEIGHTS[k])
        for k, v in trend_inputs.items()
    )

    rsi, hist, atr14, close = g("rsi14"), g("macd_hist"), g("atr14"), g("close")
    momentum = momentum_component(rsi14=rsi, macd_hist=hist, atr14=atr14, close=close)

    pb = g("bb_percent_b")
    mr_bb = None if pb is None else -math.tanh((pb - 0.5) / 0.35) * 0.5
    mr_rsi: float | None = None
    if rsi is not None:
        mr_rsi = -(rsi - 70.0) / 30.0 if rsi > 70 else (30.0 - rsi) / 30.0 if rsi < 30 else 0.0
    mean_reversion = _wmean([(mr_bb, 0.5), (mr_rsi, 0.5)])
    mean_reversion = None if mean_reversion is None else _clip(mean_reversion)

    score = _wmean(
        [
            (trend, TECH_WEIGHTS["trend"]),
            (momentum, TECH_WEIGHTS["momentum"]),
            (mean_reversion, TECH_WEIGHTS["mean_reversion"]),
        ]
    )
    ratio = _atr_pct_ratio(frame, g("atr14_pct"))
    vol: Literal["low", "normal", "high"] = "normal"
    if ratio is not None:
        vol = "high" if ratio > VOL_HIGH else "low" if ratio < VOL_LOW else "normal"
    t = trend or 0.0
    m = momentum or 0.0
    return TechnicalScore(
        score=None if score is None else round(_clip(score), 4),
        trend=None if trend is None else round(trend, 4),
        momentum=None if momentum is None else round(momentum, 4),
        mean_reversion=None if mean_reversion is None else round(mean_reversion, 4),
        trend_label="up" if t > LABEL_TREND else "down" if t < -LABEL_TREND else "sideways",
        momentum_label=(
            "positive" if m > LABEL_MOMENTUM else "negative" if m < -LABEL_MOMENTUM else "neutral"
        ),
        volatility_label=vol,
        atr_pct_ratio=None if ratio is None else round(ratio, 4),
        missing=missing,
    )


# ── sentiment aggregation ────────────────────────────────
@dataclass(frozen=True, slots=True)
class ScoredItem:
    id: str
    published_at: datetime
    score: float
    confidence: float
    importance: str
    material: bool


@dataclass(frozen=True, slots=True)
class SentimentAggregate:
    score: float | None  # shrunk weighted mean, None when no material evidence
    raw_mean: float | None
    effective_n: float
    material_count: int
    drivers: tuple[str, ...]  # item ids, strongest absolute contribution first


def story_items(stories: Iterable[Story]) -> list[ScoredItem]:
    """One item per story: its mean score with the weight of its heaviest item, as recent as its
    latest one."""
    found = []
    for story in stories:
        heaviest = min(story.items, key=lambda i: (-i.weight, i.published_at, i.id))
        found.append(
            ScoredItem(
                id=story.lead.id,
                published_at=story.updated_at,
                score=story.score,
                confidence=heaviest.confidence,
                importance=heaviest.importance,
                material=True,
            )
        )
    return found


def aggregate_sentiment(
    items: Sequence[ScoredItem], *, now: datetime, half_life_days: float, max_drivers: int = 3
) -> SentimentAggregate:
    weighted: list[tuple[str, float, float]] = []  # id, weight, score
    for it in items:
        if not it.material:
            continue
        age_days = max(0.0, (now - it.published_at).total_seconds() / 86400)
        w = (
            it.confidence
            * IMPORTANCE_WEIGHT.get(it.importance, 1.0)
            * 0.5 ** (age_days / half_life_days)
        )
        if w > 0:
            weighted.append((it.id, w, it.score))
    material = sum(1 for it in items if it.material)
    total = sum(w for _, w, _ in weighted)
    if total <= 0:
        return SentimentAggregate(None, None, 0.0, material, ())
    raw = sum(w * s for _, w, s in weighted) / total
    shrunk = raw * total / (total + SENTIMENT_SHRINK_K)
    drivers = tuple(
        i for i, _, _ in sorted(weighted, key=lambda x: (-abs(x[1] * x[2]), x[0]))[:max_drivers]
    )
    return SentimentAggregate(
        score=round(_clip(shrunk), 4),
        raw_mean=round(raw, 4),
        effective_n=round(total, 4),
        material_count=material,
        drivers=drivers,
    )


# ── composite, uncertainty, scenarios ────────────────────
def composite(
    technical: float | None,
    sentiment: float | None,
    *,
    valuation: float = 0.0,
    bullish_factor: float = 1.0,
) -> float:
    """`valuation` is added (already weighted); `bullish_factor` scales a positive score down
    (rise against the weekly trend, oversold reversal in a bear_volatile market)."""
    if technical is None or sentiment is None:
        base = technical if sentiment is None else sentiment
    else:
        base = W_TECH * technical + W_SENT * sentiment
    c = _clip((base or 0.0) + valuation)
    return round(c * bullish_factor if c > 0 else c, 4)


def uncertainty(
    tech: TechnicalScore,
    sentiment: float | None,
    *,
    expects_news: bool,
    bear_market: bool = False,
) -> float:
    u = 0.12 * len(tech.missing)
    if bear_market:
        u += BEAR_UNCERTAINTY
    if tech.score is None:
        u += 0.5
    if sentiment is None:
        u += 0.25 if expects_news else 0.10
    if tech.volatility_label == "high":
        u += 0.20
    if (
        sentiment is not None
        and tech.score is not None
        and abs(sentiment) > 0.2
        and abs(tech.score) > 0.2
        and (sentiment > 0) != (tech.score > 0)
    ):
        u += 0.25  # technicals and news disagree
    return round(_clip(u, 0.0, 1.0), 4)


def scenario_probabilities(c: float, u: float, params: ScenarioParams) -> dict[ScenarioKind, float]:
    logits = {
        "bullish": params.gain * c,
        "base": params.base + params.uncertainty_gain * u,
        "bearish": -params.gain * c,
    }
    peak = max(logits.values())
    exp = {k: math.exp(v - peak) for k, v in logits.items()}
    total = sum(exp.values())
    probs: dict[ScenarioKind, float] = {k: round(exp[k] / total, PROB_DECIMALS) for k in SCENARIOS}
    # Rounding residue goes to the largest bucket so the sum is exactly 1.0.
    top = max(SCENARIOS, key=lambda k: probs[k])
    probs[top] = round(1.0 - sum(v for k, v in probs.items() if k != top), PROB_DECIMALS)
    return probs


def confidence_label(probs: dict[ScenarioKind, float]) -> Literal["low", "medium", "high"]:
    """How clearly the dominant scenario stands out (1/3 = not at all)."""
    top = max(probs.values())
    return "high" if top >= CONFIDENCE_HIGH else "medium" if top >= CONFIDENCE_MEDIUM else "low"


# ── levels ───────────────────────────────────────────────
def key_levels(
    frame: pd.DataFrame, snap: dict[str, float | None], *, decimals: int, max_levels: int = 2
) -> tuple[list[float], list[float]]:
    """Nearest support (below close) and resistance (above close) from recent extremes,
    Bollinger bands and the main moving averages. Levels within 0.5% of each other merge."""
    close = snap.get("close")
    if close is None or frame.empty:
        return [], []
    candidates = [
        float(frame["low"].tail(20).min()),
        float(frame["low"].tail(60).min()),
        float(frame["high"].tail(20).max()),
        float(frame["high"].tail(60).max()),
        *(snap.get(k) for k in ("bb_lower", "bb_upper", "sma50", "ema200")),
    ]
    values = sorted({round(v, decimals) for v in candidates if v is not None and math.isfinite(v)})

    def pick(levels: list[float]) -> list[float]:
        out: list[float] = []
        for v in levels:
            if all(abs(v / o - 1) > 0.005 for o in out):
                out.append(v)
            if len(out) == max_levels:
                break
        return out

    support = pick([v for v in reversed(values) if v < close * 0.998])
    resistance = pick([v for v in values if v > close * 1.002])
    return support, resistance
