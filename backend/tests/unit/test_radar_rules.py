"""Radar rules, template texts and summary guards (pure functions)."""

from datetime import UTC, date, datetime, timedelta

import numpy as np
import pandas as pd
import pytest

from app.analysis.chart import ChartView
from app.analysis.factors import VolumeCheck, relative_strength, volume_check
from app.domain.indicators.chart_structures import ChartStructure
from app.domain.indicators.timeframes import (
    AlignmentKind,
    TimeframeAlignment,
    WeeklyTrend,
)
from app.domain.symbols import parse_symbol
from app.domain.us_names import US_NAMES
from app.radar.facts import chart_lines, fact_lines, template_summary
from app.radar.rules import (
    HIGH,
    LOW,
    MEDIUM,
    SCORE_MIN,
    Candidate,
    Catalyst,
    TechnicalEvent,
    TechnicalView,
    evaluate,
    technical_events,
    technical_view,
)
from app.radar.summaries import problems, render_context
from app.radar.universe import BIST30, DEFAULT_UNIVERSE
from app.schemas.radar import RadarTrigger
from tests.conftest import make_ohlcv

NOW = datetime(2026, 11, 20, 18, 0, tzinfo=UTC)
T = RadarTrigger


def bars_of(closes: list[float]) -> pd.DataFrame:
    close = np.asarray(closes, dtype="float64")
    idx = pd.bdate_range(end="2026-11-20", periods=len(close), tz="UTC", name="t")
    return pd.DataFrame(
        {"open": close, "high": close * 1.01, "low": close * 0.99, "close": close, "volume": 1e6},
        index=idx,
    )


def zigzag(n: int = 80) -> list[float]:
    return [100 + (0.8 if i % 2 else -0.8) for i in range(n)]


def found(closes: list[float]) -> set[tuple[RadarTrigger, str]]:
    return {(e.trigger, e.direction) for e in technical_events(bars_of(closes))}


def catalyst(
    label: str = "bullish",
    score: float = 0.2,
    *,
    kind: str = "news",
    importance: str = "medium",
    id: str = "news-1",
    story: str | None = None,
) -> Catalyst:
    return Catalyst(
        id=id,
        kind=kind,
        title="Başlık",
        url="https://example.com",
        source_name="Kaynak",
        published_at=NOW,
        label=label,  # type: ignore[arg-type]
        score=score,
        importance=importance,
        story=story,
    )


def event(
    trigger: RadarTrigger = T.MACD_CROSS, direction: str = "bullish", value: float = 29.8
) -> TechnicalEvent:
    return TechnicalEvent(trigger, direction, date(2026, 11, 20), value)  # type: ignore[arg-type]


def view(score: float | None = 0.0, *events: TechnicalEvent) -> TechnicalView:
    return TechnicalView(score, events, NOW)


def traded(ratio: float, move: float) -> VolumeCheck:
    return VolumeCheck(as_of=NOW, last=ratio, average=1.0, ratio=ratio, move=move)


# ── radar.v2: volume confirmation and market regime ──────
@pytest.mark.parametrize(
    ("trigger", "direction", "volume", "priority"),
    [
        (T.BOLLINGER_BREAK, "bullish", traded(1.5, 0.02), MEDIUM),
        (T.SMA_CROSS, "bearish", traded(2.0, -0.02), MEDIUM),
        (T.BOLLINGER_BREAK, "bullish", traded(1.49, 0.02), LOW),
        (T.BOLLINGER_BREAK, "bullish", traded(3.0, -0.02), LOW),  # sold on that volume
        (T.BOLLINGER_BREAK, "bullish", None, LOW),
        (T.RSI_REVERSAL, "bullish", traded(3.0, 0.02), LOW),  # not a breakout
    ],
)
def test_volume_confirms_breakouts(
    trigger: RadarTrigger, direction: str, volume: VolumeCheck | None, priority: int
) -> None:
    seen = TechnicalView(0.0, (event(trigger, direction),), NOW, volume)
    (candidate,) = evaluate(seen, [])
    assert candidate.priority == priority


def test_oversold_reversals_count_less_in_a_bear_market() -> None:
    both = (event(T.RSI_REVERSAL), event(T.MACD_CROSS))
    assert evaluate(TechnicalView(0.0, both, NOW), [])[0].priority == MEDIUM
    (bear,) = evaluate(TechnicalView(0.0, both, NOW, regime="bear_volatile"), [])
    assert bear.priority == LOW
    assert {e.trigger for e in bear.events} == {T.RSI_REVERSAL, T.MACD_CROSS}  # still described
    down = tuple(event(t, "bearish") for t in (T.RSI_REVERSAL, T.MACD_CROSS))
    (bearish,) = evaluate(TechnicalView(0.0, down, NOW, regime="bear_volatile"), [])
    assert bearish.priority == MEDIUM


def test_view_score_has_the_v3_layers() -> None:
    bars = make_ohlcv(300, seed=11)
    index = bars["close"] * 0 + 100 * np.exp(-0.01 * np.arange(len(bars)))
    strength = relative_strength(bars["close"], index)
    assert strength is not None
    assert strength.score > 0
    now = bars.index[-1].to_pydatetime()
    plain = technical_view(bars, now=now)
    v3 = technical_view(bars, now=now, strength=strength, volume=volume_check(bars))
    assert plain.score is not None
    assert v3.score is not None
    assert v3.score != plain.score
    assert v3.events == plain.events


# ── technical events ─────────────────────────────────────
def test_rsi_reversal_needs_a_turn_from_the_oversold_zone() -> None:
    falling = zigzag() + [100 - 1.5 * i for i in range(1, 16)]
    assert (T.RSI_REVERSAL, "bullish") not in found(falling)  # still falling
    turned = [*falling, falling[-1] + 2]
    assert (T.RSI_REVERSAL, "bullish") in found(turned)
    assert (T.RSI_REVERSAL, "bullish") in found([*turned, turned[-1] + 0.5])  # yesterday's turn
    assert (T.RSI_REVERSAL, "bullish") not in found([*turned, turned[-1] - 3])  # undone
    late = [*turned, turned[-1] + 0.5, turned[-1] + 1.0]
    assert (T.RSI_REVERSAL, "bullish") not in found(late)  # two bars ago is too old


def test_rsi_reversal_from_overbought_is_bearish() -> None:
    rising = zigzag() + [100 + 1.5 * i for i in range(1, 16)]
    events = technical_events(bars_of([*rising, rising[-1] - 2]))
    hit = next(e for e in events if e.trigger is T.RSI_REVERSAL)
    assert hit.direction == "bearish"
    assert hit.value >= 68
    assert hit.day == date(2026, 11, 20)


def test_bollinger_break_and_its_undoing() -> None:
    base = zigzag()
    assert (T.BOLLINGER_BREAK, "bullish") in found([*base, 106])
    assert (T.BOLLINGER_BREAK, "bearish") in found([*base, 94])
    assert (T.BOLLINGER_BREAK, "bullish") not in found([*base, 106, 98])  # back below the start
    assert found(base) == set()


def test_crossovers_match_a_naive_recomputation() -> None:
    frame = make_ohlcv(700, seed=7)
    checked = {T.MACD_CROSS: 0, T.SMA_CROSS: 0}
    for end in range(200, 700, 3):
        part = frame.iloc[:end]
        close = part["close"]
        gap = close.rolling(20).mean() - close.rolling(50).mean()
        got = {e.trigger: e for e in technical_events(part) if e.day == part.index[-1].date()}
        crossed_up = gap.iloc[-2] <= 0 < gap.iloc[-1]
        crossed_down = gap.iloc[-2] >= 0 > gap.iloc[-1]
        assert (T.SMA_CROSS in got) == (crossed_up or crossed_down)
        if T.SMA_CROSS in got:
            assert got[T.SMA_CROSS].direction == ("bullish" if crossed_up else "bearish")
        for trigger in checked:
            checked[trigger] += trigger in got
    assert all(n > 2 for n in checked.values()), checked


def test_flat_or_steadily_growing_series_have_no_events() -> None:
    assert found([100.0] * 300) == set()
    assert found([100 * 1.0012**i for i in range(300)]) == set()  # money market fund


@pytest.mark.parametrize("n", [0, 1, 2, 3, 15, 30])
def test_short_history_is_harmless(n: int) -> None:
    result = technical_view(bars_of([100.0 + i % 3 for i in range(n)]), now=NOW)
    assert isinstance(result.events, tuple)


def test_halted_asset_has_no_setup() -> None:
    bars = bars_of([*zigzag(), 106])
    assert technical_view(bars, now=NOW).events
    stale = technical_view(bars, now=NOW + timedelta(days=13))
    assert (stale.score, stale.events) == (None, ())


# ── rules ────────────────────────────────────────────────
def test_technical_news_needs_score_and_same_direction() -> None:
    (c,) = evaluate(view(SCORE_MIN), [catalyst()])
    assert c.technical_news
    assert c.priority == HIGH
    assert c.triggers == (T.TECHNICAL_STRENGTH, T.NEWS)
    assert evaluate(view(SCORE_MIN - 0.001), [catalyst()]) == []
    assert evaluate(view(0.8), [catalyst("bearish", -0.3)]) == []
    assert evaluate(view(0.8), [catalyst("neutral", 0.1)]) == []
    assert evaluate(view(0.8), []) == []
    assert evaluate(None, [catalyst()]) == []
    (down,) = evaluate(view(-0.4), [catalyst("bearish", -0.3)])
    assert (down.direction, down.priority) == ("bearish", HIGH)


def test_catalyst_rule() -> None:
    (kap,) = evaluate(None, [catalyst(kind="kap_disclosure", importance="high")])
    assert (kap.catalyst, kap.technical_news, kap.priority) == (True, False, MEDIUM)
    assert kap.triggers == (T.KAP,)
    (news,) = evaluate(view(), [catalyst("bearish", -0.5)])
    assert (news.direction, news.triggers) == ("bearish", (T.NEWS,))
    assert evaluate(view(), [catalyst(score=0.49)]) == []
    assert evaluate(view(), [catalyst(kind="kap_disclosure")]) == []  # medium importance
    (open_,) = evaluate(
        view(), [catalyst("neutral", 0.0, kind="kap_disclosure", importance="high")]
    )
    assert open_.direction == "neutral"


def test_copies_of_a_story_take_one_place_on_the_card() -> None:
    copies = [catalyst(score=0.9 - i / 100, id=f"n{i}", story="a") for i in range(4)]
    other = catalyst(score=0.6, id="other", story="b")
    (c,) = evaluate(None, [*copies, other])
    assert [x.id for x in c.catalysts] == ["n0", "other"]
    (alone,) = evaluate(None, [copies[0], other])
    assert (c.priority, c.triggers, c.fingerprint) == (
        alone.priority,
        alone.triggers,
        alone.fingerprint,
    )


def test_one_signal_combines_events_and_news() -> None:
    items = [
        catalyst(kind="kap_disclosure", importance="high", id="kap-1"),
        catalyst("bearish", -0.6, id="news-2"),
    ]
    up, down = evaluate(view(0.1, event(T.RSI_REVERSAL)), items)
    assert up.triggers == (T.RSI_REVERSAL, T.KAP)
    assert (up.technical, up.catalyst, up.technical_news) == (True, True, False)
    assert (down.direction, down.technical) == ("bearish", False)


def test_priority_of_chart_signals() -> None:
    (one,) = evaluate(view(0.9, event()), [])
    assert one.priority == LOW
    (two,) = evaluate(view(0.9, event(), event(T.SMA_CROSS)), [])
    assert two.priority == MEDIUM


def test_fingerprint_follows_what_matched() -> None:
    def print_of(v: TechnicalView, *items: Catalyst) -> str:
        return evaluate(v, list(items))[0].fingerprint

    base = print_of(view(0.5, event()), catalyst())
    assert base == print_of(view(0.7, event()), catalyst())  # a drifting score is the same setup
    assert base != print_of(view(0.5, event(T.SMA_CROSS)), catalyst())
    assert base != print_of(view(0.5, event()), catalyst(id="news-9"))
    later = TechnicalEvent(T.MACD_CROSS, "bullish", date(2026, 11, 23))
    assert base != print_of(view(0.5, later), catalyst())


# ── chart story (context, matches nothing) ───────────────
def alignment(kind: AlignmentKind) -> TimeframeAlignment:
    weekly = WeeklyTrend(NOW, "down", -0.021, -0.084, -0.052)
    return TimeframeAlignment(kind, NOW, weekly, "up")


DIVERGENCE = ChartStructure(
    "bullish_divergence", "bullish", date(2026, 11, 13), date(2026, 10, 20), ("rsi",)
)
BOUNCE = ChartView(alignment("counter_trend_bounce"), (DIVERGENCE,))


def test_the_chart_changes_neither_matches_nor_priority() -> None:
    plain = TechnicalView(0.5, (event(),), NOW)
    told = TechnicalView(0.5, (event(),), NOW, chart=BOUNCE)
    assert evaluate(plain, [catalyst()]) == evaluate(told, [catalyst()])


def test_the_chart_story_reaches_the_summary_and_its_guard() -> None:
    v = TechnicalView(0.0, (event(),), NOW, chart=BOUNCE)
    (c,) = evaluate(v, [])
    assert chart_lines(c, v) == [
        "timeframe_alignment: counter_trend_bounce",
        "chart_structures: bullish_divergence",
    ]
    template = template_summary(c, v)
    assert "Haftalık ana trend aşağı yönlü" in template

    def context(shown: TechnicalView) -> str:
        return render_context(
            symbol="BIST:THYAO",
            name=None,
            direction=c.direction,
            facts=fact_lines(c, shown),
            news=[],
            chart=chart_lines(c, shown),
        )

    text = (
        "Günlük grafikte pozitif RSI uyumsuzluğu oluşurken MACD yukarı kesti. Haftalık ana trend "
        "aşağı yönlü; hareket tepki alımı sınırında kalabilir."
    )
    for said in (template, text):
        assert problems(said, context(v)) == []
    assert len(problems(text, context(TechnicalView(0.0, (event(),), NOW)))) == 2


def test_a_signal_from_news_alone_has_no_chart_story() -> None:
    v = TechnicalView(0.0, (), NOW, chart=BOUNCE)
    (c,) = evaluate(v, [catalyst(score=0.8)])
    assert chart_lines(c, v) == []
    assert not any("Zaman uyumu" in line for line in fact_lines(c, v))


# ── texts ────────────────────────────────────────────────
def _cases() -> list[tuple[Candidate, TechnicalView]]:
    out = []
    kap = catalyst(kind="kap_disclosure", importance="high", id="kap-1")
    for direction, sign in (("bullish", 1), ("bearish", -1)):
        for trigger in (T.RSI_REVERSAL, T.MACD_CROSS, T.BOLLINGER_BREAK, T.SMA_CROSS):
            for items in ([], [catalyst(direction, sign * 0.6)]):
                for score in (0.0, sign * 0.52):
                    v = view(score, event(trigger, direction))
                    out += [(c, v) for c in evaluate(v, items)]
    v = view(0.6, event(), event(T.SMA_CROSS), event(T.BOLLINGER_BREAK))
    out += [(c, v) for c in evaluate(v, [kap, catalyst(), catalyst(id="news-3")])]
    out += [
        (c, view())
        for c in evaluate(
            view(), [catalyst("neutral", 0, kind="kap_disclosure", importance="high")]
        )
    ]
    return out


@pytest.mark.parametrize(("c", "v"), _cases())
def test_template_summary_obeys_the_summary_rules(c: Candidate, v: TechnicalView) -> None:
    facts = fact_lines(c, v)
    context = render_context(
        symbol="BIST:THYAO", name=None, direction=c.direction, facts=facts, news=[]
    )
    assert facts
    assert problems(template_summary(c, v), context) == []


@pytest.mark.parametrize(
    "text",
    [
        "Tek cümle.",
        "Bir. İki. Üç.",
        "MACD yukarı kesti. Fiyat yükselecek.",
        "MACD yukarı kesti. Yükselişini sürdürecek gibi.",
        "Bu bir fırsat. Dikkat çekici.",
        "Aracı kurum hedef fiyatını yükseltti. Bu bir yorumdur.",
        "Hemen alın. Kaçırmayın.",
        "RSI 47,3 oldu. Zayıf bir işaret.",
        "",
        "A" * 401,
    ],
)
def test_summary_guard_rejects(text: str) -> None:
    assert problems(text, "1. MACD, sinyal çizgisini yukarı kesti.")


def test_summary_guard_accepts_abbreviations_and_copied_numbers() -> None:
    context = "1. RSI(14) 29,8 değerini gördükten sonra aşırı satım bölgesinden yukarı döndü."
    text = "Türk Hava Yolları A.O. için RSI(14) 29,8 sonrası yukarı döndü. Tek başına zayıf işaret."
    assert problems(text, context) == []


def test_universe() -> None:
    assert len(BIST30) == len(set(BIST30)) == 30
    assert len(DEFAULT_UNIVERSE) == 30 + len(US_NAMES)
    assert parse_symbol("BIST:THYAO") in DEFAULT_UNIVERSE
