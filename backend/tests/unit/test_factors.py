"""composite.v3 layers, market regime and invalidation level (pure functions)."""

from datetime import UTC, date, datetime
from typing import get_args

import numpy as np
import pandas as pd
import pytest

from app.analysis.factors import (
    RS_MAX,
    VOLUME_BOOST,
    VOLUME_CUT,
    AdjustedTechnical,
    RelativeStrength,
    VolumeCheck,
    adjust_technical,
    bullish_factor,
    relative_strength,
    valuation_score,
    volume_check,
)
from app.analysis.facts import (
    market_risk,
    regime_line,
    session_note,
    strength_lines,
    valuation_line,
    volume_line,
    with_note,
)
from app.analysis.invalidation import invalidation
from app.analysis.scoring import (
    BEAR_UNCERTAINTY,
    SCENARIO_MEDIUM,
    SCENARIO_SHORT,
    TechnicalScore,
    composite,
    confidence_label,
    scenario_probabilities,
    technical_score,
    uncertainty,
)
from app.domain.indicators.engine import snapshot
from app.domain.indicators.timeframes import AlignmentKind
from app.domain.market_hours import completed_bars, last_session
from app.llm.guards import allowed_numbers, check_text
from app.regime.rules import Regime, classify
from app.schemas.common import Market
from app.schemas.fundamentals import Fundamentals
from tests.conftest import make_ohlcv

NOW = datetime(2026, 11, 20, 18, 0, tzinfo=UTC)
IDX = pd.bdate_range(end="2026-11-20", periods=30, tz="UTC")


def frame(close: np.ndarray, spread: float = 0.01) -> pd.DataFrame:
    idx = pd.bdate_range(end="2026-11-20", periods=len(close), tz="UTC")
    return pd.DataFrame(
        {
            "open": close,
            "high": close * (1 + spread),
            "low": close * (1 - spread),
            "close": close,
            "volume": np.full(len(close), 1e6),
        },
        index=idx,
    )


def steady(rate: float, n: int = 300) -> np.ndarray:
    return 100 * np.exp(rate * np.arange(n))


def line(step: float) -> pd.Series:
    """30 sessions that move by the same ratio every day."""
    return pd.Series(100 * (1 + step) ** np.arange(30), index=IDX)


def tech(
    score: float | None = 0.4, *, trend: float = 0.5, reversion: float = -0.2
) -> TechnicalScore:
    return TechnicalScore(score, trend, 0.3, reversion, "up", "positive", "normal", 1.0, ())


def volume(ratio: float, move: float = 0.01) -> VolumeCheck:
    return VolumeCheck(NOW, ratio * 1e6, 1e6, ratio, move)


# ── regime ───────────────────────────────────────────────
def test_regime_of_rising_flat_and_falling_indices() -> None:
    bull, bear = classify(frame(steady(0.001))), classify(frame(steady(-0.001)))
    flat = classify(frame(100 + np.sin(np.arange(300) / 3)))
    assert bull is not None
    assert bear is not None
    assert flat is not None
    assert (bull.kind, flat.kind, bear.kind) == ("bull", "sideways", "bear_volatile")
    assert bull.return_20d == pytest.approx(np.exp(0.02) - 1, abs=1e-6)
    assert bull.as_of.date() == date(2026, 11, 20)


def test_a_crash_in_an_uptrend_is_volatile_not_bullish() -> None:
    close = steady(0.002)
    close[-6:] *= np.array([0.97, 0.94, 0.93, 0.9, 0.91, 0.88])
    bars = frame(close)
    bars.loc[bars.index[-6:], "high"] *= 1.04
    regime = classify(bars)
    assert regime is not None
    assert regime.volatility_percentile >= 0.9
    assert regime.kind == "bear_volatile"


def test_regime_needs_history_and_has_no_lookahead() -> None:
    assert classify(frame(steady(0.001, 199))) is None
    assert classify(frame(steady(0.001, 10))) is None
    bars = make_ohlcv(400, seed=5)
    assert classify(bars.iloc[:350]) == classify(bars.iloc[:350].copy())


def test_unfinished_sessions_are_left_out() -> None:
    bars = frame(steady(0.001, 30))
    trading = datetime(2026, 11, 20, 10, 0, tzinfo=UTC)  # Friday, BIST open, US closed
    assert len(completed_bars(bars, Market.BIST, trading)) == 29
    assert len(completed_bars(bars, Market.NYSE, trading)) == 30
    assert len(completed_bars(bars, Market.BIST, NOW)) == 30  # after the close
    assert len(completed_bars(bars, Market.TEFAS, trading)) == 30
    assert last_session(Market.BIST, trading) == date(2026, 11, 19)
    assert last_session(Market.BIST, NOW) == date(2026, 11, 20)
    assert last_session(Market.BIST, datetime(2026, 11, 22, 12, tzinfo=UTC)) == date(2026, 11, 20)
    assert last_session(Market.BIST, datetime(2026, 11, 23, 5, tzinfo=UTC)) == date(2026, 11, 20)


# ── relative strength ────────────────────────────────────
@pytest.mark.parametrize(
    ("own", "index", "sign"),
    [
        (0.004, -0.004, 1),  # ahead of a falling index
        (-0.002, -0.006, 1),  # falls less
        (-0.004, 0.004, -1),  # behind a rising index
        (0.001, 0.005, -1),  # rises less
        (0.006, 0.002, 0),  # ahead of a rising index: no bonus
        (-0.006, -0.002, 0),  # behind a falling index: no second penalty
        (0.004, 0.0, 0),  # flat index
    ],
)
def test_relative_strength_only_acts_on_divergence(own: float, index: float, sign: int) -> None:
    rs = relative_strength(line(own), line(index))
    assert rs is not None
    assert np.sign(rs.score) == sign
    assert abs(rs.score) <= 1
    assert rs.alpha_5d == pytest.approx((1 + own) ** 5 - (1 + index) ** 5)
    assert rs.alpha_20d == pytest.approx((1 + own) ** 20 - (1 + index) ** 20)


def test_relative_strength_compares_common_sessions() -> None:
    own, index = line(0.004), line(-0.004)
    holiday = own.drop(own.index[-3])
    rs = relative_strength(holiday, index)
    assert rs is not None
    assert rs.benchmark_5d == pytest.approx(0.996**6 - 1)  # six index days, five of them common
    assert relative_strength(own.iloc[-20:], index) is None  # too short
    assert relative_strength(own.iloc[:-8], index) is None  # halted: last common session too old


# ── volume ───────────────────────────────────────────────
def test_volume_is_compared_with_its_average() -> None:
    bars = frame(steady(0.001, 40))
    bars.loc[bars.index[-1], "volume"] = 2e6
    check = volume_check(bars)
    assert check is not None
    assert check.ratio == pytest.approx(2 / 1.05, abs=1e-4)
    assert check.level == "high"
    assert check.confirms(0.4)
    assert not check.confirms(-0.4)
    assert volume_check(bars.iloc[-19:]) is None
    assert volume_check(bars.assign(volume=np.nan)) is None  # funds
    assert volume_check(bars.assign(volume=0.0)) is None  # indices


@pytest.mark.parametrize(
    ("ratio", "level"),
    [(1.5, "high"), (1.49, "normal"), (0.75, "normal"), (0.74, "low")],
)
def test_volume_thresholds(ratio: float, level: str) -> None:
    assert volume(ratio).level == level


# ── adjusted technical score ─────────────────────────────
def adjusted(
    t: TechnicalScore,
    rs: float | None = None,
    v: VolumeCheck | None = None,
    regime: str | None = None,
) -> AdjustedTechnical:
    strength = None if rs is None else RelativeStrength(NOW, 0.0, 0.0, 0.0, 0.0, rs)
    return adjust_technical(t, strength=strength, volume=v, regime=regime)  # type: ignore[arg-type]


def test_without_data_the_score_is_unchanged() -> None:
    got = adjusted(tech(0.4))
    assert (got.score, got.base) == (0.4, 0.4)
    assert (got.relative_strength, got.volume, got.regime) == (0, 0, 0)
    assert adjusted(tech(None), 1.0, volume(2.0), "bear_volatile").score is None


def test_layers_add_up_and_are_capped() -> None:
    assert adjusted(tech(0.4), rs=1.0).score == pytest.approx(0.4 + RS_MAX)
    assert adjusted(tech(0.4), rs=-1.0).score == pytest.approx(0.4 - RS_MAX)
    assert adjusted(tech(0.4), v=volume(2.0)).score == pytest.approx(0.4 * VOLUME_BOOST)
    assert adjusted(tech(0.4), v=volume(2.0, move=-0.01)).score == 0.4  # against the score
    assert adjusted(tech(-0.4), v=volume(2.0, move=-0.01)).score == pytest.approx(-0.44)
    assert adjusted(tech(-0.4), v=volume(0.5)).score == pytest.approx(-0.4 * VOLUME_CUT)
    top = adjusted(tech(0.99), 1.0, volume(3.0))
    assert top.score == 1.0
    for got in (top, adjusted(tech(0.3, reversion=0.8), -0.4, volume(0.4), "bear_volatile")):
        assert got.base is not None
        total = got.base + got.relative_strength + got.volume + got.regime
        assert got.score == pytest.approx(total)


def test_oversold_signals_count_less_in_a_bear_market() -> None:
    rebound = tech(0.1, trend=-0.6, reversion=0.8)
    calm, bear = adjusted(rebound, regime="sideways"), adjusted(rebound, regime="bear_volatile")
    assert calm.score is not None
    assert bear.score is not None
    assert bear.score == pytest.approx(calm.score - 0.5 * 0.15 * 0.8)
    assert bullish_factor(bear, "bear_volatile") == 0.5
    assert bullish_factor(calm, "sideways") == 1.0
    # Overbought readings and trend-following scores are not touched.
    assert adjusted(tech(0.4, reversion=-0.8), regime="bear_volatile").score == 0.4
    assert bullish_factor(adjusted(tech(0.4)), "bear_volatile") == 1.0  # only the reversal

    cautious = composite(bear.score, 0.5, bullish_factor=0.5)
    assert 0 < cautious < composite(calm.score, 0.5)
    assert composite(-0.4, None, bullish_factor=0.5) == -0.4  # only a positive score shrinks
    u = uncertainty(rebound, 0.5, expects_news=True)
    u_bear = uncertainty(rebound, 0.5, expects_news=True, bear_market=True)
    assert u_bear == pytest.approx(u + BEAR_UNCERTAINTY)
    p = scenario_probabilities(composite(calm.score, 0.5), u, SCENARIO_SHORT)
    p_bear = scenario_probabilities(cautious, u_bear, SCENARIO_SHORT)
    assert p_bear["bullish"] < p["bullish"]


def test_protections_overlap_and_never_raise_a_score() -> None:
    a, reversal = adjusted(tech(0.4)), adjusted(tech(0.1, trend=-0.6, reversion=0.8))
    assert bullish_factor(a, "bull", "counter_trend_bounce") == 0.5
    assert bullish_factor(a, "bear_volatile", "counter_trend_bounce") == 0.5
    for regime in (None, "bull", "sideways", "bear_volatile"):
        for kind in (None, *get_args(AlignmentKind)):
            for x in (a, reversal):
                factor = bullish_factor(x, regime, kind)
                assert 0 < factor <= bullish_factor(x, regime) <= 1
                # only a positive composite score is scaled
                assert composite(-0.4, None, bullish_factor=factor) == -0.4
                assert 0 < composite(0.4, None, bullish_factor=factor) <= 0.4
    for kind in get_args(AlignmentKind):
        if kind != "counter_trend_bounce":
            assert bullish_factor(a, "bull", kind) == 1.0


def test_v3_cannot_claim_more_confidence_than_v2() -> None:
    """ADR 0002/0011: the layers move the score, never the calibrated probability range."""
    for params in (SCENARIO_SHORT, SCENARIO_MEDIUM):
        for c in (-1.0, 0.0, 1.0):
            probs = scenario_probabilities(c, BEAR_UNCERTAINTY, params)
            assert confidence_label(probs) == "low"


# ── valuation ────────────────────────────────────────────
def test_valuation_score() -> None:
    low, high = valuation_score(4.0, 0.7, []), valuation_score(30.0, 8.0, [])
    assert low is not None
    assert high is not None
    assert -1 <= high < 0 < low <= 1
    assert valuation_score(12.0, 2.0, []) == 0.0
    assert valuation_score(None, None, ["pe", "pb"]) == -0.75
    assert valuation_score(-3.0, None, []) == -0.5  # a loss
    assert valuation_score(None, None, []) is None
    assert composite(None, None, valuation=0.02) == 0.02
    assert composite(0.5, None, valuation=-0.01) == pytest.approx(0.49)


# ── invalidation ─────────────────────────────────────────
def level(**values: object) -> tuple[float, str] | None:
    defaults: dict[str, object] = {
        "close": 100.0,
        "atr": 2.0,
        "support": [],
        "resistance": [],
        "bullish": 0.4,
        "bearish": 0.2,
        "decimals": 2,
        "currency": "TRY",
    }
    got = invalidation(**(defaults | values))  # type: ignore[arg-type]
    return (got.level, got.condition) if got else None


def test_invalidation_below_the_nearest_usable_support() -> None:
    assert level(support=[99.5, 97.0, 80.0]) == (
        96.5,  # 99.5 is closer than half an ATR: noise
        "96,50 ₺ altında günlük kapanış yükseliş senaryosunu geçersiz kılar",
    )
    assert level(support=[90.0]) == (
        96.0,  # farther than three ATR: two ATR below the close
        "96,00 ₺ altında günlük kapanış yükseliş senaryosunu geçersiz kılar",
    )


def test_invalidation_of_a_falling_scenario_is_above_the_price() -> None:
    got = level(bullish=0.2, bearish=0.4, resistance=[103.0], currency="USD", weekly=True)
    assert got == (
        103.5,
        "103,50 $ üzerinde haftalık kapanış düşüş senaryosunu geçersiz kılar",
    )


def test_invalidation_of_funds_and_edge_cases() -> None:
    fund = level(close=0.859138, atr=0.004, decimals=6, nav=True)
    assert fund == (
        0.851138,
        "0,851138 ₺ altında açıklanan günlük fiyat yükseliş senaryosunu geçersiz kılar",
    )
    assert level(atr=None) is None
    assert level(close=None) is None
    assert level(atr=0.0) is None  # a price that never moves
    wild = level(atr=80.0)
    assert wild is not None
    assert wild[0] == 50.0  # never below half of the price


# ── facts ────────────────────────────────────────────────
REGIME = Regime("bear_volatile", NOW, 100.0, 105.0, 110.0, -0.062, 0.93)


def test_fact_lines_carry_every_number_the_guard_has_to_know() -> None:
    v = Fundamentals(
        symbol="BIST:THYAO",
        currency="TRY",
        price=329.0,
        market_cap=1.0,
        pe=3.1,
        pb=None,
        not_meaningful=["pb"],
        period="2026-09",
        source="İş Yatırım",
        fetched_at=NOW,
        disclaimer="x",
    )
    rs = RelativeStrength(NOW, 0.021, 0.05, -0.013, -0.062, 0.5)
    lines = [
        regime_line(REGIME, "BIST 100"),
        *strength_lines(rs, "BIST 100", 0.05),
        volume_line(volume(1.82), 0.4, 0.04),
        valuation_line(v, 0.01),
        "96,50 ₺ altında günlük kapanış yükseliş senaryosunu geçersiz kılar.",
    ]
    allowed = allowed_numbers(lines)
    text = (
        "Endeks 20 günde %6,2 geriledi; hisse 3,4 puan önde, hacim 1,82 katı, F/K 3,10 ve 96,50 ₺ "
        "altında kapanış senaryoyu geçersiz kılar."
    )
    assert check_text(text, allowed) == []
    assert check_text("Hacim 2,4 katı.", allowed) == ["girdide olmayan sayı: '2,4'"]
    assert "teyitli" in volume_line(volume(1.82), 0.4)
    assert "zayıf" in volume_line(volume(0.5), 0.4)
    assert "anlamlı değil" in valuation_line(v)


def test_parts_of_a_report_that_end_on_different_sessions_say_so() -> None:
    rs = RelativeStrength(datetime(2026, 11, 23, tzinfo=UTC), -0.03, 0.2, -0.062, 0.0, 0.5)
    assert strength_lines(rs, "BIST 100")[0].startswith("23.11.2026 kapanışına göre son 5 işlem")
    note = session_note(rs, "BIST 100", date(2026, 11, 24))
    assert note is not None
    assert "BIST 100 ile kıyası 23.11.2026, piyasa geneli bölümü 24.11.2026 kapanışına" in note
    assert session_note(rs, "BIST 100", date(2026, 11, 23)) is None
    assert session_note(rs, "BIST 100", None) is None
    assert session_note(None, "", date(2026, 11, 24)) is None
    assert with_note(["a"] * 6, note) == [*["a"] * 5, note]
    assert with_note(["a", "b"], None) == ["a", "b"]


def test_only_a_bear_market_adds_a_risk() -> None:
    risk = market_risk(REGIME, "BIST 100")
    assert risk is not None
    assert risk.startswith("Genel piyasa baskısı: BIST 100")
    calm = Regime("bull", NOW, 1.0, 1.0, 1.0, 0.1, 0.5)
    assert market_risk(calm, "BIST 100") is None
    assert market_risk(None, "") is None


def test_technical_base_is_the_v2_score() -> None:
    bars = make_ohlcv(400, seed=9)
    t = technical_score(snapshot(bars), bars)
    assert adjusted(t).score == t.score
