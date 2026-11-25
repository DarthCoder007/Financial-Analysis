"""Walk-forward backtest of the technical score and the scenario probabilities. Pure (no I/O).

Every bar is scored with the production `technical_score` on bars up to and including itself.
News and key figures have no stored history, so the composite equals the technical score (S and
the valuation term are missing). With a benchmark the layers are applied as in production, on the
daily bars known at the end of the scored bar; `v4` is the score before the composite.v5
protections. Chart structures are recorded, they are not part of the score.

Outcome of a bar, h bars ahead: bullish / bearish when the log return exceeds
±OUTCOME_SIGMA * sigma * sqrt(h) (sigma = trailing volatility known on that bar), base otherwise.
"""

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import numpy.typing as npt
import pandas as pd

from app.analysis.factors import (
    REVERSAL_DAMPING,
    adjust_technical,
    bullish_factor,
    relative_strength,
    volume_check,
)
from app.analysis.scoring import ScenarioParams, composite, technical_score, uncertainty
from app.domain.indicators.chart_structures import chart_structures
from app.domain.indicators.engine import snapshot
from app.domain.indicators.timeframes import timeframe_alignment
from app.regime.rules import RegimeKind, classify

Floats = npt.NDArray[np.float64]
Ints = npt.NDArray[np.int64]

OUTCOME_SIGMA = 0.5
SCORING_WINDOW = 750  # bars handed to the scorer (EMA200 has converged)
BULLISH, BASE, BEARISH = 0, 1, 2
SCENARIO_V1 = ScenarioParams(gain=2.4, base=0.5, uncertainty_gain=1.2)
UNCERTAINTY_CENTER = 0.25  # U of a bar with no news and complete indicators
BUCKETS = (-1.0, -0.6, -0.4, -0.2, 0.0, 0.2, 0.4, 0.6, 1.0)


@dataclass(frozen=True, slots=True)
class Prediction:
    log_loss: float
    brier: float
    mean: Floats  # mean predicted probability per class


@dataclass(frozen=True, slots=True)
class Market:
    """What the v3 layers need: the benchmark's closes and the regime of every session."""

    closes: pd.Series
    regimes: pd.Series  # RegimeKind per session, "" before there is enough history


def market_history(benchmark: pd.DataFrame) -> Market:
    kinds = []
    for i in range(len(benchmark)):
        regime = classify(benchmark.iloc[max(0, i + 1 - SCORING_WINDOW) : i + 1])
        kinds.append(regime.kind if regime else "")
    return Market(benchmark["close"], pd.Series(kinds, index=benchmark.index, dtype=object))


_COLUMNS = [
    "t",
    "base",
    "base_uncertainty",
    "v4",
    "score",
    "uncertainty",
    "regime",
    "strength",
    "volume",
    "alignment",
    "structures",
]
_LAYER_WINDOW = 60  # daily bars handed to the layers


def score_history(
    bars: pd.DataFrame,
    *,
    warmup: int,
    vol_window: int,
    daily: pd.DataFrame | None = None,
    market: Market | None = None,
) -> pd.DataFrame:
    """One row per bar from `warmup` on: v2 score (`base`), `v4` and current score, their
    uncertainties, the layers' state, the chart and trailing volatility. `daily` is given for
    weekly bars (labelled with their first day)."""
    rows = []
    span = pd.Timedelta(0) if daily is None else pd.Timedelta(days=6)
    days = bars if daily is None else daily
    for i in range(warmup, len(bars)):
        window = bars.iloc[max(0, i + 1 - SCORING_WINDOW) : i + 1]
        tech = technical_score(snapshot(window), window)
        if tech.score is None:
            continue
        strength = volume = None
        regime: RegimeKind | None = None
        until = bars.index[i] + span
        chart = days[:until].tail(SCORING_WINDOW)
        found = timeframe_alignment(chart)
        alignment = found.kind if found else None
        if market is not None:
            recent = chart.tail(_LAYER_WINDOW)
            closes = market.closes[:until].tail(_LAYER_WINDOW)
            if len(recent) and len(closes):
                strength = relative_strength(recent["close"], closes)
                volume = volume_check(recent)
                regime = market.regimes[:until].iloc[-1] or None
        adjusted = adjust_technical(tech, strength=strength, volume=volume, regime=regime)
        bear = regime == "bear_volatile"
        before = REVERSAL_DAMPING if bear and adjusted.reversal else 1.0
        score = composite(
            adjusted.score, None, bullish_factor=bullish_factor(adjusted, regime, alignment)
        )
        check = "none"
        if volume is not None:
            check = "confirmed" if volume.confirms(score) else volume.level
        rows.append(
            (
                bars.index[i],
                tech.score,
                uncertainty(tech, None, expects_news=True),
                composite(adjusted.score, None, bullish_factor=before),
                score,
                uncertainty(tech, None, expects_news=True, bear_market=bear),
                regime or "",
                strength.score if strength else 0.0,
                check,
                alignment or "",
                " ".join(s.kind for s in chart_structures(chart)),
            )
        )
    out = pd.DataFrame(rows, columns=_COLUMNS).set_index("t")
    log_close = np.log(bars["close"])
    out["sigma"] = log_close.diff().rolling(vol_window).std().reindex(out.index)
    return out


def with_outcomes(scored: pd.DataFrame, close: pd.Series, horizon: int) -> pd.DataFrame:
    """Adds the forward return and its class; bars without a full future are dropped."""
    out = scored.copy()
    log_close = np.log(close)
    ret = (log_close.shift(-horizon) - log_close).reindex(out.index)
    threshold = OUTCOME_SIGMA * out["sigma"] * np.sqrt(horizon)
    out["ret"] = ret
    out["outcome"] = np.select([ret > threshold, ret < -threshold], [BULLISH, BEARISH], BASE)
    return out.dropna(subset=["ret", "sigma"])


def probabilities(score: Floats, unc: Floats, params: ScenarioParams) -> Floats:
    """Vectorised `scenario_probabilities` (unrounded); columns bullish, base, bearish."""
    logits = np.column_stack(
        [params.gain * score, params.base + params.uncertainty_gain * unc, -params.gain * score]
    )
    return _softmax(logits)


def _softmax(logits: Floats) -> Floats:
    exp = np.exp(logits - logits.max(axis=1, keepdims=True))
    result: Floats = exp / exp.sum(axis=1, keepdims=True)
    return result


def evaluate(probs: Floats, outcome: Ints) -> Prediction:
    rows = np.arange(len(outcome))
    return Prediction(
        log_loss=float(-np.log(np.clip(probs[rows, outcome], 1e-9, 1)).mean()),
        brier=float(((probs - np.eye(3)[outcome]) ** 2).sum(axis=1).mean()),
        mean=probs.mean(axis=0),
    )


def frequencies(outcome: Ints) -> Floats:
    result: Floats = np.bincount(outcome, minlength=3) / len(outcome)
    return result


def rank_ic(score: pd.Series, ret: pd.Series) -> float:
    """Spearman rank correlation of the score with the forward return."""
    return float(score.rank().corr(ret.rank()))


def hit_rate(score: pd.Series, ret: pd.Series, *, min_score: float) -> float:
    """Share of bars with |score| > min_score whose forward return has the score's sign."""
    strong = score.abs() > min_score
    return float((np.sign(score[strong]) == np.sign(ret[strong])).mean())


def _max_likelihood(features: Floats, outcome: Ints) -> Floats:
    """Coefficients of a softmax model, `features` is (row, class, parameter). Newton's method on
    a convex problem."""
    n, _, k = features.shape
    theta: Floats = np.zeros(k)
    for _ in range(25):
        p = _softmax(features @ theta)
        expected = np.einsum("nc,nck->nk", p, features)
        gradient = (features[np.arange(n), outcome] - expected).mean(axis=0)
        second = np.einsum("nc,nck,ncl->kl", p, features, features) / n
        step = np.linalg.lstsq(second - expected.T @ expected / n, gradient, rcond=None)[0]
        theta = theta + step
        if float(np.abs(step).max()) < 1e-8:
            break
    return theta


def _features(score: Floats, parameters: int) -> Floats:
    """Columns 0 and 1 are the gain and the base logit; the caller fills the rest."""
    features: Floats = np.zeros((len(score), 3, parameters))
    features[:, BULLISH, 0] = score
    features[:, BEARISH, 0] = -score
    features[:, BASE, 1] = 1.0
    return features


def fit(score: Floats, unc: Floats, outcome: Ints) -> ScenarioParams:
    """Maximum-likelihood ScenarioParams."""
    features = _features(score, 3)
    features[:, BASE, 2] = unc - UNCERTAINTY_CENTER
    gain, base, unc_gain = (float(x) for x in _max_likelihood(features, outcome))
    return ScenarioParams(
        gain=gain, base=base - unc_gain * UNCERTAINTY_CENTER, uncertainty_gain=unc_gain
    )


def drift_adjusted_gain(score: Floats, outcome: Ints) -> tuple[float, float]:
    """(gain, drift) when a constant upward drift is estimated separately. Scores are positive on
    average, so without it part of the sample's drift shows up as gain."""
    features = _features(score, 3)
    features[:, BULLISH, 2] = 1.0
    features[:, BEARISH, 2] = -1.0
    gain, _, drift = (float(x) for x in _max_likelihood(features, outcome))
    return gain, drift


def bucket_table(rows: pd.DataFrame, models: Sequence[ScenarioParams]) -> pd.DataFrame:
    """Per score bucket: count, share of positive returns, realised class frequencies and the
    mean bullish/bearish probability each model assigned."""
    score, unc = rows["score"].to_numpy(), rows["uncertainty"].to_numpy()
    outcome = rows["outcome"].to_numpy()
    frame = pd.DataFrame(
        {
            "up": (rows["ret"].to_numpy() > 0).astype(float),
            "bullish": (outcome == BULLISH).astype(float),
            "base": (outcome == BASE).astype(float),
            "bearish": (outcome == BEARISH).astype(float),
        }
    )
    for i, params in enumerate(models):
        p = probabilities(score, unc, params)
        frame[f"p{i}_bullish"] = p[:, BULLISH]
        frame[f"p{i}_bearish"] = p[:, BEARISH]
    buckets = pd.cut(pd.Series(score), list(BUCKETS), include_lowest=True)
    grouped = frame.groupby(buckets, observed=True)
    table = grouped.mean()
    table.insert(0, "n", grouped.size())
    return table
