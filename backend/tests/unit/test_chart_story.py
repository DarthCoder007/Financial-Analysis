"""Chart view, its Turkish facts and the guard for named structures (pure functions)."""

import re
from datetime import UTC, date, datetime, timedelta
from typing import get_args

import numpy as np
import pandas as pd
import pytest

from app.analysis.chart import MAX_STRUCTURES, SessionNote, chart_view
from app.analysis.facts import alignment_lines, alignment_risk, session_line, structure_line
from app.analysis.narrative import NarrativeOut, validate
from app.domain.indicators.chart_structures import ChartStructure, LevelName, StructureKind
from app.domain.indicators.timeframes import AlignmentKind, TimeframeAlignment, WeeklyTrend
from app.llm.guards import (
    allowed_numbers,
    check_text,
    predictions,
    unsupported_structures,
)
from app.schemas.common import Market
from tests.conftest import make_ohlcv

NOW = datetime(2026, 11, 20, 18, 0, tzinfo=UTC)
WEEKLY = WeeklyTrend(NOW, "down", -0.021, -0.084, -0.052)


def aligned(kind: AlignmentKind = "counter_trend_bounce") -> TimeframeAlignment:
    return TimeframeAlignment(kind, NOW, WEEKLY, "up")


def structure(kind: StructureKind, name: LevelName | None = None) -> ChartStructure:
    return ChartStructure(
        kind=kind,
        direction="neutral",
        day=date(2026, 11, 18),
        since=date(2026, 10, 20),
        basis=("rsi", "macd"),
        level=None if name is None else 318.456,
        level_name=name,
        percentile=0.0833,
        volume_ratio=1.62,
    )


EVERY = [
    structure(kind, name)
    for kind in get_args(StructureKind)
    for name in (get_args(LevelName) if kind.startswith(("support", "resistance")) else (None,))
]
LINES = [
    *(x for k in get_args(AlignmentKind) for x in alignment_lines(aligned(k), -0.12)),
    *(structure_line(s, 2) for s in EVERY),
    session_line(SessionNote(NOW, 0.0042, "positive")),
    session_line(SessionNote(NOW, None, "neutral")),
    alignment_risk(aligned()) or "",
]


@pytest.mark.parametrize("line", LINES)
def test_every_line_passes_the_guards_itself(line: str) -> None:
    """The template narrative shows these sentences, so they obey the same rules as the LLM."""
    assert check_text(line, allowed_numbers([line])) == []
    assert predictions(line) == []
    assert line[0].isupper()
    assert line.endswith(".")
    assert not re.search(r"\b(al|sat|alın|satın)\b", line.lower())


def test_lines_state_the_numbers_of_their_structure() -> None:
    assert structure_line(structure("support_retest", "sma50"), 2) == (
        "Destek testi: 18.11.2026 seansında SMA50 seviyesi (318,46) test edildi ve fiyat üzerinde "
        "tutundu."
    )
    breakout = structure_line(structure("resistance_breakout", "resistance"), 2)
    assert "hacim onaylı: 20 günlük ortalamanın 1,62 katı" in breakout
    assert "en dar %8 diliminde" in structure_line(structure("bollinger_squeeze"), 2)
    story, line = alignment_lines(aligned(), -0.12)
    assert "EMA20'nin %2,1 altında" in line
    assert "SMA50'nin %8,4 altında" in line
    assert "son 8 haftada %5,2 geriledi" in line
    assert story.endswith("Bu katmanın birleşik skora etkisi -0,12.")


def test_only_a_bounce_is_a_risk() -> None:
    for kind in get_args(AlignmentKind):
        assert (alignment_risk(aligned(kind)) is not None) is (kind == "counter_trend_bounce")
    assert alignment_risk(None) is None


# ── guard ────────────────────────────────────────────────
STORY = (
    "Haftalık ana trend aşağı yönlü sürerken günlük grafikte pozitif RSI uyumsuzluğu görülüyor; "
    "ancak haftalık direnç aşılmadan hareket tepki alımı sınırında kalabilir."
)


def test_the_story_of_the_request_passes_with_its_structures() -> None:
    context = "\n".join(
        [*alignment_lines(aligned()), structure_line(structure("bullish_divergence"), 2)]
    )
    assert unsupported_structures(STORY, context) == []
    assert check_text(STORY, allowed_numbers([context])) == []


@pytest.mark.parametrize(
    ("text", "missing"),
    [
        (STORY, ["pozitif uyumsuzluk", "tepki yükselişi"]),
        ("RSI'da negatif uyumsuzluk var.", ["negatif uyumsuzluk"]),
        ("Boğa tuzağı görünümü.", ["tepki yükselişi"]),
        ("Bollinger bantlarında sıkışma sürüyor.", ["sıkışma"]),
        ("Teknik göstergeler ile haber akışı arasında uyumsuzluk var.", []),
        ("Fiyat yakın direncin altında.", []),
    ],
)
def test_structures_cannot_be_invented(text: str, missing: list[str]) -> None:
    assert unsupported_structures(text, "1. Fiyat yatay.") == missing


def test_a_divergence_cannot_change_its_sign() -> None:
    context = structure_line(structure("bearish_divergence"), 2)
    assert unsupported_structures("Negatif uyumsuzluk var.", context) == []
    assert unsupported_structures("Pozitif uyumsuzluk var.", context) == ["pozitif uyumsuzluk"]


def test_the_narrative_guard_uses_it() -> None:
    out = NarrativeOut(
        summary="Dengeli.",
        bullish_thesis="Sıkışma yukarı çözülürse.",
        base_thesis="Aralık korunursa.",
        bearish_thesis="Destek altına inerse.",
        rationale=["Pozitif uyumsuzluk görülüyor.", "Trend yatay."],
        risks=["Oynaklık."],
    )
    _, problems = validate(out, allowed_numbers([""]), "1. Trend yatay.")
    assert problems == [
        "bullish_thesis: girdide olmayan grafik yapısı: 'sıkışma'",
        "rationale[0]: girdide olmayan grafik yapısı: 'pozitif uyumsuzluk'",
    ]
    context = "\n".join(
        structure_line(structure(k), 2) for k in ("bollinger_squeeze", "bullish_divergence")
    )
    assert validate(out, allowed_numbers([""]), context)[1] == []


# ── view ─────────────────────────────────────────────────
def test_the_running_session_does_not_count() -> None:
    bars = make_ohlcv(700, seed=4)
    friday = bars.index[-1].to_pydatetime()
    open_now = friday + timedelta(hours=12)  # 15:00 in Istanbul
    shocked = bars.copy()
    shocked.iloc[-1] *= 1.4
    assert chart_view(bars, Market.BIST, open_now) == chart_view(shocked, Market.BIST, open_now)
    closed = friday + timedelta(hours=20)
    assert chart_view(bars, Market.BIST, closed).alignment is not None


def test_funds_only_get_close_based_structures() -> None:
    for seed in range(25):
        bars = make_ohlcv(400, seed=seed)
        for c in ("open", "high", "low"):
            bars[c] = bars["close"]
        bars["volume"] = np.nan
        view = chart_view(bars, Market.TEFAS, NOW)
        assert view.alignment is not None
        assert {s.kind for s in view.structures} <= {"bullish_divergence", "bearish_divergence"}
        assert all(s.level is None and s.volume_ratio is None for s in view.structures)


def test_view_of_little_or_no_data() -> None:
    empty = make_ohlcv(10).iloc[:0]
    for bars in (empty, make_ohlcv(5), pd.DataFrame(make_ohlcv(70))):
        view = chart_view(bars, Market.NASDAQ, NOW)
        assert view.structures == ()
    assert chart_view(empty, Market.NASDAQ, NOW).alignment is None
    for seed in range(10):
        found = chart_view(make_ohlcv(400, seed=seed), Market.NASDAQ, NOW).structures
        assert len(found) <= MAX_STRUCTURES
