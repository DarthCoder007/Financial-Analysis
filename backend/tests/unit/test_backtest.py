from typing import get_args

import numpy as np
import pandas as pd
import pytest

from app.analysis.backtest import (
    BASE,
    BEARISH,
    BULLISH,
    SCENARIO_V1,
    bucket_table,
    drift_adjusted_gain,
    evaluate,
    fit,
    hit_rate,
    market_history,
    probabilities,
    rank_ic,
    score_history,
    with_outcomes,
)
from app.analysis.scoring import (
    SCENARIO_SHORT,
    SCENARIOS,
    ScenarioParams,
    scenario_probabilities,
)
from app.domain.indicators.timeframes import AlignmentKind
from tests.conftest import make_ohlcv


def test_score_history_has_no_lookahead() -> None:
    bars = make_ohlcv(320, seed=3)
    full = score_history(bars, warmup=300, vol_window=60)
    changed = bars.copy()
    changed.iloc[-5:] *= 3  # the future of every earlier bar
    other = score_history(changed, warmup=300, vol_window=60)
    pd.testing.assert_frame_equal(full.iloc[:-5], other.iloc[:-5])
    assert len(full) == 20


def test_layers_have_no_lookahead() -> None:
    bars, index = make_ohlcv(320, seed=3), make_ohlcv(320, seed=8)

    def scores(b: pd.DataFrame, i: pd.DataFrame) -> pd.DataFrame:
        return score_history(b, warmup=300, vol_window=60, market=market_history(i))

    full = scores(bars, index)
    changed, shocked = bars.copy(), index.copy()
    changed.iloc[-5:] *= 3
    shocked.iloc[-5:] /= 3
    other = scores(changed, shocked)
    pd.testing.assert_frame_equal(full.iloc[:-5], other.iloc[:-5])
    assert set(full["regime"]) <= {"bull", "sideways", "bear_volatile"}
    assert set(full["alignment"]) <= set(get_args(AlignmentKind))
    assert (full["score"].abs() <= full["v4"].abs()).all()  # v5 only takes back
    changed_by_v5 = full[full["score"] != full["v4"]]
    bounce = changed_by_v5["alignment"] == "counter_trend_bounce"
    assert (bounce | (changed_by_v5["regime"] == "bear_volatile")).all()
    assert (changed_by_v5["v4"] > 0).all()
    assert (full["base"] == score_history(bars, warmup=300, vol_window=60)["base"]).all()


def test_outcomes_use_volatility_scaled_thresholds() -> None:
    idx = pd.bdate_range("2026-01-01", periods=4, tz="UTC")
    close = pd.Series([100.0, 110.0, 110.1, 99.0], index=idx)
    scored = pd.DataFrame({"score": 0.0, "uncertainty": 0.25, "sigma": 0.02}, index=idx)
    rows = with_outcomes(scored, close, 1)
    assert list(rows["outcome"]) == [BULLISH, BASE, BEARISH]  # the last bar has no future


@pytest.mark.parametrize("params", [SCENARIO_V1, SCENARIO_SHORT])
def test_vectorised_probabilities_match_production(params: ScenarioParams) -> None:
    score, unc = np.array([-0.8, 0.0, 0.35]), np.array([0.25, 0.6, 0.0])
    got = probabilities(score, unc, params)
    for i in range(3):
        expected = scenario_probabilities(float(score[i]), float(unc[i]), params)
        assert got[i] == pytest.approx([expected[k] for k in SCENARIOS], abs=1e-4)


def test_fit_recovers_known_parameters() -> None:
    rng = np.random.default_rng(0)
    truth = ScenarioParams(gain=0.8, base=0.4, uncertainty_gain=0.5)
    score, unc = rng.uniform(-1, 1, 60_000), rng.uniform(0, 1, 60_000)
    cumulative = probabilities(score, unc, truth)[:, :2].cumsum(axis=1)
    outcome = (rng.uniform(size=(60_000, 1)) > cumulative).sum(axis=1)
    got = fit(score, unc, outcome)
    assert got.gain == pytest.approx(truth.gain, abs=0.04)
    assert got.base == pytest.approx(truth.base, abs=0.05)
    assert got.uncertainty_gain == pytest.approx(truth.uncertainty_gain, abs=0.08)
    fitted = evaluate(probabilities(score, unc, got), outcome)
    assert fitted.log_loss < evaluate(probabilities(score, unc, SCENARIO_V1), outcome).log_loss


def test_drift_is_not_mistaken_for_skill() -> None:
    rng = np.random.default_rng(1)
    score = rng.uniform(-0.4, 1, 60_000)  # positive on average, like real scores
    logits = np.tile([0.2, 0.4, -0.2], (60_000, 1))  # drift only, the score is useless
    p = np.exp(logits) / np.exp(logits).sum(axis=1, keepdims=True)
    outcome = (rng.uniform(size=(60_000, 1)) > p[:, :2].cumsum(axis=1)).sum(axis=1)
    gain, drift = drift_adjusted_gain(score, outcome)
    assert gain == pytest.approx(0.0, abs=0.04)
    assert drift == pytest.approx(0.2, abs=0.04)
    assert fit(score, np.full(60_000, 0.25), outcome).gain > 0.1


def test_metrics_and_bucket_table() -> None:
    perfect = evaluate(np.eye(3), np.array([0, 1, 2]))
    assert perfect.log_loss == pytest.approx(0.0)
    assert perfect.brier == 0.0
    score, ret = pd.Series([-0.9, -0.1, 0.3, 0.8]), pd.Series([-0.02, 0.01, -0.01, 0.03])
    assert hit_rate(score, ret, min_score=0.2) == pytest.approx(2 / 3)
    assert rank_ic(score, score**3) == pytest.approx(1.0)
    rows = pd.DataFrame(
        {"score": score, "uncertainty": 0.25, "ret": ret, "outcome": [BEARISH, BASE, BASE, BULLISH]}
    )
    table = bucket_table(rows, [SCENARIO_V1])
    assert table["n"].sum() == 4
    assert table["bullish"].iloc[-1] == 1.0
