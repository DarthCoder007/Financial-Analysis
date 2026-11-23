from datetime import UTC, datetime, timedelta

import numpy as np
import pandas as pd
import pytest

from app.analysis.facts import fnum, fpct
from app.analysis.scoring import (
    SCENARIO_MEDIUM,
    SCENARIO_SHORT,
    SCENARIOS,
    ScenarioParams,
    ScoredItem,
    aggregate_sentiment,
    composite,
    confidence_label,
    key_levels,
    scenario_probabilities,
    technical_score,
    uncertainty,
)
from app.domain.indicators.engine import snapshot

NOW = datetime(2026, 11, 22, 12, tzinfo=UTC)


def _trend_frame(drift: float, n: int = 400, seed: int = 1) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range(end="2026-11-20", periods=n, tz="UTC")
    close = 100 * np.exp(np.cumsum(rng.normal(drift, 0.01, n)))
    return pd.DataFrame(
        {
            "open": close,
            "high": close * 1.01,
            "low": close * 0.99,
            "close": close,
            "volume": np.full(n, 1e6),
        },
        index=idx,
    )


@pytest.mark.parametrize("c", [-1.0, -0.6, -0.2, 0.0, 0.13, 0.5, 1.0])
@pytest.mark.parametrize("u", [0.0, 0.37, 1.0])
@pytest.mark.parametrize("params", [SCENARIO_SHORT, SCENARIO_MEDIUM])
def test_probabilities_sum_exactly_to_one(c: float, u: float, params: ScenarioParams) -> None:
    p = scenario_probabilities(c, u, params)
    assert set(p) == set(SCENARIOS)
    assert sum(p.values()) == pytest.approx(1.0, abs=1e-12)
    assert all(0 <= v <= 1 for v in p.values())


def test_probabilities_are_monotonic_and_symmetric() -> None:
    short = SCENARIO_SHORT
    p0 = scenario_probabilities(0.0, 0.2, short)
    assert p0["bullish"] == p0["bearish"]
    assert p0["base"] > p0["bullish"]
    bulls = [scenario_probabilities(c, 0.2, short)["bullish"] for c in (-0.5, 0.0, 0.5, 0.9)]
    assert bulls == sorted(bulls)
    uncertain, certain = (scenario_probabilities(0.4, u, short) for u in (0.9, 0.1))
    assert uncertain["base"] > certain["base"]


@pytest.mark.parametrize("params", [SCENARIO_SHORT, SCENARIO_MEDIUM])
def test_calibrated_probabilities_never_claim_more_than_the_backtest_shows(
    params: ScenarioParams,
) -> None:
    """Realised class frequencies stayed within 0.15-0.55 in every score bucket (ADR 0002)."""
    for c in (-1.0, -0.5, 0.0, 0.5, 1.0):
        for u in (0.0, 0.5, 1.0):
            assert all(0.15 <= v <= 0.55 for v in scenario_probabilities(c, u, params).values())


def test_unproven_direction_is_not_presented_as_confidence() -> None:
    """ADR 0002: change this only together with a backtest that shows directional skill."""
    for params in (SCENARIO_SHORT, SCENARIO_MEDIUM):
        for c in (-1.0, 0.0, 1.0):
            assert confidence_label(scenario_probabilities(c, 0.0, params)) == "low"


def test_technical_score_reads_trend_direction() -> None:
    up = _trend_frame(0.004)
    down = _trend_frame(-0.004)
    t_up = technical_score(snapshot(up), up)
    t_down = technical_score(snapshot(down), down)
    assert t_up.score is not None
    assert t_up.score > 0.3
    assert t_down.score is not None
    assert t_down.score < -0.3
    assert (t_up.trend_label, t_down.trend_label) == ("up", "down")
    assert t_up.missing == ()


def test_short_history_marks_missing_indicators() -> None:
    short = _trend_frame(0.0, n=60)
    t = technical_score(snapshot(short), short)
    assert "ema200" in t.missing
    assert t.score is not None  # still scored from what is available


def _item(
    i: int, score: float, *, days: float, material: bool = True, imp: str = "medium"
) -> ScoredItem:
    return ScoredItem(
        id=f"n{i}",
        published_at=NOW - timedelta(days=days),
        score=score,
        confidence=1.0,
        importance=imp,
        material=material,
    )


def test_sentiment_ignores_noise_and_decays() -> None:
    agg = aggregate_sentiment(
        [_item(1, 0.8, days=0), _item(2, -0.9, days=0, material=False)], now=NOW, half_life_days=4
    )
    assert agg.raw_mean == 0.8  # non-material item excluded
    assert agg.material_count == 1
    assert 0 < (agg.score or 0) < 0.8  # shrunk toward 0 with thin evidence
    fresh = aggregate_sentiment(
        [_item(1, 0.8, days=0), _item(2, -0.8, days=12)], now=NOW, half_life_days=4
    )
    assert (fresh.raw_mean or 0) > 0  # old negative item weighs less
    assert fresh.drivers[0] == "n1"


def test_sentiment_none_without_material_items() -> None:
    agg = aggregate_sentiment([_item(1, 0.0, days=1, material=False)], now=NOW, half_life_days=4)
    assert agg.score is None
    assert agg.drivers == ()


def test_composite_and_uncertainty() -> None:
    assert composite(0.5, None) == 0.5
    assert composite(None, None) == 0.0
    assert composite(0.5, -0.5) == pytest.approx(0.65 * 0.5 - 0.35 * 0.5)
    up = _trend_frame(0.004)
    t = technical_score(snapshot(up), up)
    assert uncertainty(t, None, expects_news=True) > uncertainty(t, 0.4, expects_news=True)
    assert uncertainty(t, -0.6, expects_news=True) > uncertainty(t, 0.6, expects_news=True)
    assert confidence_label({"bullish": 0.6, "base": 0.3, "bearish": 0.1}) == "high"
    assert confidence_label({"bullish": 0.46, "base": 0.34, "bearish": 0.2}) == "medium"
    assert confidence_label({"bullish": 0.4, "base": 0.36, "bearish": 0.24}) == "low"


def test_key_levels_bracket_the_price() -> None:
    frame = _trend_frame(0.0)
    snap = snapshot(frame)
    support, resistance = key_levels(frame, snap, decimals=4)
    close = snap["close"] or 0
    assert all(v < close for v in support)
    assert all(v > close for v in resistance)
    assert support == sorted(support, reverse=True)
    assert resistance == sorted(resistance)


def test_turkish_formatting() -> None:
    assert fnum(1234.5, 2) == "1.234,50"
    assert fnum(-0.0011, 4) == "-0,0011"
    assert fpct(0.0423) == "%4,2"
    assert fpct(-0.131) == "%13,1"


def test_display_decimals() -> None:
    from app.analysis.service import display_decimals

    assert display_decimals("ohlcv", 329.0, 4) == 2
    assert display_decimals("ohlcv", 0.85, 4) == 4
    assert display_decimals("nav", 0.859138, 6) == 6
