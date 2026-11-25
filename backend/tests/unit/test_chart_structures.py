"""Divergence, squeeze and level behaviour (pure functions)."""

from collections.abc import Sequence

import numpy as np
import pandas as pd
import pytest

from app.domain.indicators.chart_structures import (
    SQUEEZE_SHARE,
    ChartStructure,
    chart_structures,
)
from tests.conftest import make_ohlcv


def frame(
    close: Sequence[float] | np.ndarray,
    *,
    spread: float = 0.003,
    volume: Sequence[float] | np.ndarray | float = 1e6,
) -> pd.DataFrame:
    c = np.asarray(close, dtype=float)
    idx = pd.bdate_range(end="2026-11-20", periods=len(c), tz="UTC", name="t")
    return pd.DataFrame(
        {
            "open": c,
            "high": c * (1 + spread),
            "low": c * (1 - spread),
            "close": c,
            "volume": volume,
        },
        index=idx,
    )


def legs(*points: tuple[float, int]) -> np.ndarray:
    """Straight lines: (target, sessions), starting at 100."""
    out, last = [], 100.0
    for target, n in points:
        out += list(np.linspace(last, target, n + 1)[1:])
        last = target
    return np.array(out)


def kinds(bars: pd.DataFrame, *, close_only: bool = False) -> set[str]:
    return {s.kind for s in chart_structures(bars, close_only=close_only)}


def one(bars: pd.DataFrame, kind: str, *, close_only: bool = False) -> ChartStructure:
    return next(s for s in chart_structures(bars, close_only=close_only) if s.kind == kind)


# steep fall, recovery, slow fall to a slightly lower low, four bars up
BULLISH = legs((101, 60), (99, 20), (80, 10), (88, 8), (79, 14), (81, 4))
BEARISH = 200 - BULLISH


# ── divergence ───────────────────────────────────────────
def test_bullish_divergence() -> None:
    bars = frame(BULLISH)
    found = one(bars, "bullish_divergence")
    assert found.direction == "bullish"
    assert "rsi" in found.basis
    assert found.day == bars.index[-5].date()
    assert found.since == bars.index[-27].date()


def test_bearish_divergence_is_the_mirror_image() -> None:
    found = one(frame(BEARISH), "bearish_divergence")
    assert found.direction == "bearish"
    assert found.basis == one(frame(BULLISH), "bullish_divergence").basis


def test_no_divergence_without_a_lower_low() -> None:
    higher = legs((101, 60), (99, 20), (80, 10), (88, 8), (82, 14), (84, 4))
    assert "bullish_divergence" not in kinds(frame(higher))
    level = legs((101, 60), (99, 20), (80, 10), (88, 8), (79.98, 14), (82, 4))  # inside the noise
    assert "bullish_divergence" not in kinds(frame(level))


def test_no_divergence_when_the_indicators_confirm_the_low() -> None:
    slow = [99.0 - 0.3 * i + (0.5 if i % 2 else -0.5) for i in range(20)]
    accelerating = [*legs((101, 60), (99, 20)), *slow, *np.linspace(94, 96, 8)]
    accelerating += [*np.linspace(94, 70, 9), 71.0, 71.5, 72.0, 72.5]
    assert "bullish_divergence" not in kinds(frame(accelerating))


def test_pivots_need_distance_and_confirmation() -> None:
    close = legs((101, 60), (99, 20), (80, 10), (83, 3), (79, 4), (81, 4))  # seven bars apart
    assert "bullish_divergence" not in kinds(frame(close))
    assert "bullish_divergence" not in kinds(frame(BULLISH[:-2]))  # two bars do not confirm a low


def test_a_divergence_ends_with_a_lower_close_or_with_age() -> None:
    broken = np.append(BULLISH, [78.0])
    assert "bullish_divergence" not in kinds(frame(broken))
    old = np.append(BULLISH, np.full(12, 81.0) + 0.01 * np.arange(12))
    assert "bullish_divergence" not in kinds(frame(old))


# ── squeeze ──────────────────────────────────────────────
def quiet_after_noise(quiet: int = 40) -> list[float]:
    wide = [100 + (4 if i % 2 else -4) for i in range(160)]
    return wide + [100 + (0.3 if i % 2 else -0.3) for i in range(quiet)]


def test_squeeze_is_the_narrowest_share_of_the_last_sessions() -> None:
    found = one(frame(quiet_after_noise(25)), "bollinger_squeeze")
    assert found.direction == "neutral"
    assert found.percentile is not None
    assert found.percentile <= SQUEEZE_SHARE
    assert "bollinger_squeeze" not in kinds(frame(quiet_after_noise(0)))


@pytest.mark.parametrize(
    ("last", "kind"), [(103.0, "squeeze_breakout_up"), (97.0, "squeeze_breakout_down")]
)
def test_breakout_needs_volume(last: float, kind: str) -> None:
    close = [*quiet_after_noise(25), last]
    loud = np.full(len(close), 1e6)
    loud[-1] = 2e6
    found = one(frame(close, volume=loud), kind)
    assert found.volume_ratio is not None
    assert found.volume_ratio >= 1.3
    assert found.volume_confirmed
    assert "bollinger_squeeze" not in kinds(frame(close, volume=loud))
    assert kind not in kinds(frame(close))  # the same move with average volume
    assert kind not in kinds(frame([*close, 100.0], volume=np.append(loud, 1e6)))  # came back


def test_a_wide_band_has_no_squeeze_breakout() -> None:
    close = [*quiet_after_noise(0), 115.0]
    loud = np.full(len(close), 1e6)
    loud[-1] = 3e6
    assert "squeeze_breakout_up" not in kinds(frame(close, volume=loud))


# ── levels ───────────────────────────────────────────────
def box(n: int = 120) -> list[float]:
    """Between 96 and 104, ending in the middle."""
    return [100 + 4 * float(np.sin(2 * np.pi * i / 20)) for i in range(n + 1)]


def test_resistance_breakout_and_its_volume() -> None:
    close = [*box(), 102.0, 104.0, 107.0]
    quiet = one(frame(close), "resistance_breakout")
    assert quiet.level_name == "resistance"
    assert quiet.level == pytest.approx(104 * 1.003)
    assert not quiet.volume_confirmed
    loud = np.full(len(close), 1e6)
    loud[-1] = 2e6
    assert one(frame(close, volume=loud), "resistance_breakout").volume_confirmed


def test_resistance_rejection_and_support_retest() -> None:
    up = one(frame([*box(), 103.0, 104.2, 101.0]), "resistance_rejection")
    assert (up.direction, up.level_name) == ("bearish", "resistance")
    down = one(frame([*box(), 97.0, 95.8, 99.0]), "support_retest")
    assert (down.direction, down.level_name) == ("bullish", "support")


def test_support_breakdown() -> None:
    found = one(frame([*box(), 98.0, 96.0, 93.0]), "support_breakdown")
    assert (found.direction, found.level_name) == ("bearish", "support")


def test_moving_averages_are_levels_too() -> None:
    falling = legs((130, 100), (100, 130), (101, 10))
    close = [*falling, *np.linspace(101, 112, 4)]
    bars = frame(close)
    names = {s.level_name for s in chart_structures(bars)}
    assert names <= {"resistance", "support", "sma50", "ema200"}
    assert "resistance_breakout" in kinds(bars)


def test_a_price_far_from_every_level_has_no_event() -> None:
    assert not {
        k for k in kinds(frame([*box(), 100.2, 100.1, 100.2])) if k.startswith("resistance")
    }


# ── data limits ──────────────────────────────────────────
def test_funds_only_have_the_close_based_divergence() -> None:
    nav = frame(BULLISH, spread=0.0, volume=np.nan)
    assert kinds(nav, close_only=True) == {"bullish_divergence"}
    squeeze = frame(quiet_after_noise(25), spread=0.0, volume=np.nan)
    assert kinds(squeeze, close_only=True) == set()
    still = frame(np.full(200, 1.0), spread=0.0, volume=np.nan)
    assert chart_structures(still, close_only=True) == []


def test_without_volume_there_is_no_confirmed_breakout() -> None:
    close = [*quiet_after_noise(25), 103.0]
    found = chart_structures(frame(close, volume=np.nan))
    assert not {s.kind for s in found} & {"squeeze_breakout_up", "squeeze_breakout_down"}
    assert all(s.volume_ratio is None and not s.volume_confirmed for s in found)


def test_short_history_and_lookahead() -> None:
    assert chart_structures(make_ohlcv(40)) == []
    bars = make_ohlcv(400, seed=5)
    for cut in (320, 350, 380):
        changed = bars.copy()
        changed.iloc[cut:] *= 2
        assert chart_structures(bars.iloc[:cut]) == chart_structures(changed.iloc[:cut])


def test_at_most_one_event_of_a_kind() -> None:
    for seed in range(30):
        found = [s.kind for s in chart_structures(make_ohlcv(400, seed=seed))]
        assert len(found) == len(set(found))
