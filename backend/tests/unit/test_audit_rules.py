"""Which closes a signal is compared with, and what counts as a hit."""

import math
from dataclasses import replace
from datetime import UTC, date, datetime

import numpy as np
import pandas as pd
import pytest

from app.audit.rules import (
    MIN_SAMPLES,
    Claim,
    Sample,
    due_date,
    evaluate,
    first_per_session,
    reference_day,
    regime_at,
    tally,
    weekday_after,
)
from app.schemas.common import Market


def at(raw: str) -> datetime:
    return datetime.fromisoformat(raw).replace(tzinfo=UTC)


def sample(
    claim: Claim = "bullish", when: str = "2026-11-12T10:00", source: str = "radar"
) -> Sample:
    return Sample(
        source="radar" if source == "radar" else "report",
        source_id=1,
        symbol="BIST:THYAO",
        market=Market.BIST,
        claim=claim,
        setups=("technical",),
        regime=None,
        version="radar.v2",
        at=at(when),
    )


def closes(values: list[float], end: str = "2026-11-20") -> pd.Series:
    index = pd.bdate_range(end=end, periods=len(values), tz="UTC")
    return pd.Series(values, index=index, dtype="float64")


@pytest.mark.parametrize(
    ("when", "expected"),
    [
        ("2026-11-12T10:00", date(2026, 11, 12)),  # trading: the close of that day
        ("2026-11-12T20:00", date(2026, 11, 12)),  # after the close
        ("2026-11-12T03:00", date(2026, 11, 11)),  # before the open
        ("2026-11-15T12:00", date(2026, 11, 13)),  # Sunday
    ],
)
def test_reference_day(when: str, expected: date) -> None:
    assert reference_day(Market.BIST, at(when)) == expected


def test_due_dates_skip_weekends() -> None:
    assert weekday_after(date(2026, 11, 12), 5) == date(2026, 11, 19)
    assert due_date(sample(), 10) == date(2026, 11, 26)


def test_close_to_close_after_five_sessions() -> None:
    # 12 Nov is the 7th bar from the end (12, 13, 16, 17, 18, 19, 20).
    prices = closes([90, 100, 101, 102, 103, 104, 110, 50])
    found = evaluate(sample(), prices, 5, "bull")
    assert found is not None
    assert (found.entry_date, found.exit_date) == (date(2026, 11, 12), date(2026, 11, 19))
    assert (found.entry_close, found.exit_close) == (100, 110)
    assert found.return_ratio == pytest.approx(0.10)
    assert (found.hit, found.regime, found.threshold) == (True, "bull", None)


def test_the_outcome_must_exist() -> None:
    prices = closes([100.0] * 8)
    assert evaluate(sample(), prices, 10, None) is None
    assert evaluate(sample(when="2026-11-16T10:00"), prices, 5, None) is None
    assert evaluate(sample(when="2026-01-01T10:00"), prices, 5, None) is None  # no entry bar


def test_halts_are_not_sessions() -> None:
    # The asset did not trade on the 16th: its fifth session is the 20th.
    prices = closes([90, 100, 101, 102, 103, 104, 110, 120]).drop(
        pd.Timestamp("2026-11-16", tz="UTC")
    )
    found = evaluate(sample(), prices, 5, None)
    assert found is not None
    assert found.exit_date == date(2026, 11, 20)


@pytest.mark.parametrize(
    ("claim", "last", "hit"),
    [
        ("bullish", 101, True),
        ("bullish", 99, False),
        ("bearish", 99, True),
        ("bearish", 101, False),
        ("bullish", 100, False),  # unchanged is a miss
        ("bearish", 100, False),
    ],
)
def test_radar_hit(claim: Claim, last: float, hit: bool) -> None:
    found = evaluate(sample(claim), closes([100, 100, 100, 100, 100, last, last]), 5, None)
    assert found is not None
    assert found.hit is hit


def noisy(last_return: float, n: int = 100) -> pd.Series:
    """1% daily noise up to the reference day, flat afterwards except for the last bar."""
    steps = np.where(np.arange(n) % 2 == 0, 0.01, -0.01)
    values = [100.0]
    for s in steps:
        values.append(values[-1] * math.exp(s))
    values += [values[-1]] * 4 + [values[-1] * math.exp(last_return)]
    return closes(values, end="2026-11-19")


@pytest.mark.parametrize(
    ("last_return", "realised"),
    [(0.02, "bullish"), (-0.02, "bearish"), (0.005, "base"), (0.0, "base")],
)
def test_report_classes_are_those_of_the_backtest(last_return: float, realised: str) -> None:
    claims: tuple[Claim, ...] = ("bullish", "base", "bearish")
    for claim in claims:
        found = evaluate(sample(claim, source="report"), noisy(last_return), 5, None)
        assert found is not None
        assert found.hit is (claim == realised)
        # half of sigma (1%) times the square root of five days
        assert found.threshold == pytest.approx(0.5 * 0.01 * math.sqrt(5), rel=0.02)


def test_a_report_needs_history_for_its_classes() -> None:
    assert evaluate(sample("base", source="report"), closes([100.0] * 20), 5, None) is None


def test_later_prices_do_not_change_the_threshold() -> None:
    a = evaluate(sample("base", source="report"), noisy(0.0), 5, None)
    b = evaluate(sample("base", source="report"), noisy(0.5), 5, None)
    assert a is not None
    assert b is not None
    assert a.threshold == b.threshold


def test_one_report_per_asset_and_session() -> None:
    first = sample("base", "2026-11-12T08:00", "report")
    again = replace(first, source_id=2, at=at("2026-11-12T11:00"), claim="bullish")
    other = replace(first, source_id=3, symbol="BIST:GARAN")
    next_day = replace(first, source_id=4, at=at("2026-11-13T08:00"))
    kept = first_per_session([next_day, again, other, first])
    assert sorted(s.source_id for s in kept) == [1, 3, 4]


def test_regime_is_the_one_known_at_the_time() -> None:
    index = pd.bdate_range(end="2026-11-20", periods=400, tz="UTC")
    up = np.concatenate([np.linspace(100, 200, 390), np.linspace(150, 60, 10)])
    bars = pd.DataFrame({"high": up + 1, "low": up - 1, "close": up}, index=index)
    assert regime_at(bars, Market.BIST, at("2026-11-05T20:00")) == "bull"
    assert regime_at(bars, Market.BIST, at("2026-11-20T20:00")) == "bear_volatile"
    assert regime_at(bars.iloc[:30], Market.BIST, at("2026-11-20T20:00")) is None
    assert regime_at(None, Market.BIST, at("2026-11-20T20:00")) is None


def test_tally() -> None:
    assert tally([]).hit_rate is None
    few = tally([(True, 0.02), (False, -0.01)])
    assert (few.samples, few.hits, few.hit_rate, few.average_return) == (2, 1, 0.5, 0.005)
    assert few.sufficient is False
    assert tally([(True, 0.01)] * MIN_SAMPLES).sufficient is True
