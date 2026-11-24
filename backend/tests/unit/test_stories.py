"""72-hour stories and the news flow (pure functions)."""

from datetime import UTC, datetime, timedelta
from itertools import permutations

import pytest

from app.analysis.scoring import aggregate_sentiment, story_items
from app.news.flow import flow_info, flow_line
from app.news.stories import StoryItem, cluster, news_flow

NOW = datetime(2026, 11, 24, 18, 0, tzinfo=UTC)
NAMES = ("ASELS", "ASELSAN ELEKTRONİK SANAYİ VE TİCARET A.Ş.")


def item(
    id: str,
    title: str,
    hours: float = 1,
    *,
    score: float = 0.6,
    kap: bool = False,
    detail: str | None = None,
    confidence: float = 0.8,
    importance: str = "medium",
) -> StoryItem:
    return StoryItem(
        id=id,
        kind="kap_disclosure" if kap else "news",
        title=f"ASELSAN A.Ş. — {title}" if kap else title,
        detail=detail,
        published_at=NOW - timedelta(hours=hours),
        score=score,
        confidence=confidence,
        importance=importance,
    )


def ids(items: list[StoryItem]) -> list[list[str]]:
    return [[i.id for i in s.items] for s in cluster(items, names=NAMES)]


# ── grouping ─────────────────────────────────────────────
def test_copies_of_one_report_are_one_story() -> None:
    assert ids(
        [
            item("a", "Aselsan'dan Polonya'ya radar sistemi ihracatı", 10),
            item("b", "Aselsan Polonya'ya radar sistemi ihraç edecek", 8),
            item("c", "Aselsan yeni fabrikasının temelini attı", 5),
        ]
    ) == [["a", "b"], ["c"]]


def test_a_disclosure_and_its_reports_are_one_story() -> None:
    found = cluster(
        [
            item("kap", "Yeni İş İlişkisi", 20, kap=True, detail="Savunma Sanayii Başkanlığı"),
            item("news", "Aselsan 100 milyon dolarlık sözleşme imzaladı", 18, importance="high"),
            item("late", "Aselsan sözleşme imzaladı", -40, score=0.1),
        ],
        names=NAMES,
    )
    assert [[i.id for i in s.items] for s in found] == [["kap", "news"], ["late"]]
    assert found[0].lead.id == "kap"  # although the report weighs more


def test_different_figures_are_different_events() -> None:
    assert (
        len(
            ids(
                [
                    item("a", "Aselsan 100 milyon dolarlık yurt dışı sözleşmesi imzaladı", 9),
                    item("b", "Aselsan 250 milyon dolarlık yurt dışı sözleşmesi imzaladı", 8),
                ]
            )
        )
        == 2
    )


def test_daily_buyback_notices_are_one_developing_story() -> None:
    subject = "Payların Geri Alınmasına İlişkin Bildirim"
    detail = "{}.11.2026 Tarihli Pay Geri Alım İşlemleri"
    days = [item(f"k{d}", subject, 24 * d, kap=True, detail=detail.format(24 - d)) for d in (3, 2)]
    later = [item(f"k{d}", subject, 24 * d, kap=True, detail=detail.format(24 - d)) for d in (1, 0)]
    assert ids([*later, *days]) == [["k3", "k2", "k1", "k0"]]


def test_dates_distinguish_nothing() -> None:
    title = "Aselsan Polonya radar sistemi ihracatı {}"
    for a, b in (("24 Kasım", "25 Kasım"), ("24.11.2026", "25.12.2027"), ("2026", "2027")):
        assert len(ids([item("a", title.format(a), 9), item("b", title.format(b), 8)])) == 1


def test_the_company_name_connects_nothing() -> None:
    assert (
        len(
            ids(
                [
                    item("a", "Aselsan Elektronik Sanayi genel kurul tarihi", 3),
                    item("b", "Aselsan Elektronik Sanayi ortaklık görüşmesi", 2),
                ]
            )
        )
        == 2
    )


def test_items_more_than_72_hours_apart_are_separate() -> None:
    title = "Aselsan Polonya'ya radar sistemi ihraç edecek"
    assert len(ids([item("a", title, 80), item("b", title, 1)])) == 2
    assert len(ids([item("a", title, 72), item("b", title, 1)])) == 1


def test_one_loosely_related_title_does_not_chain_two_stories() -> None:
    same = [item(f"a{i}", "Aselsan Polonya radar sistemi ihracatı", 20 - i) for i in range(4)]
    bridge = item("x", "Polonya radar sistemi ihracatı fabrika temel atma töreni", 10)
    other = [item(f"b{i}", "Aselsan fabrika temel atma töreni", 8 - i) for i in range(4)]
    groups = ids([*same, bridge, *other])
    assert not any({"a0", "b0"} <= set(g) for g in groups)


def test_result_does_not_depend_on_the_order() -> None:
    items = [
        item("a", "Aselsan'dan Polonya'ya radar sistemi ihracatı", 10),
        item("b", "Aselsan Polonya'ya radar sistemi ihraç edecek", 10),
        item("c", "Yeni İş İlişkisi", 9, kap=True),
        item("d", "Aselsan yeni fabrikasının temelini attı", 5),
    ]
    results = {str(ids(list(p))) for p in permutations(items)}
    assert len(results) == 1
    assert cluster([]) == []


# ── score ────────────────────────────────────────────────
def score_of(items: list[StoryItem]) -> float:
    agg = aggregate_sentiment(story_items(cluster(items, names=NAMES)), now=NOW, half_life_days=4.0)
    assert agg.score is not None
    return agg.score


def test_copies_do_not_inflate_the_news_score() -> None:
    title = "Aselsan Polonya'ya radar sistemi ihraç edecek"
    one = [item("a", title, 2)]
    copies = [item(f"c{i}", title, 2) for i in range(12)]
    assert score_of(copies) == score_of(one)
    other = item("b", "Aselsan yeni fabrikasının temelini attı", 2)
    assert score_of([*one, other]) > score_of(one)  # a second event does count


def test_a_contradicting_copy_moderates_its_story() -> None:
    title = "Aselsan Polonya'ya radar sistemi ihraç edecek"
    mixed = [item("a", title, 2, score=0.6), item("b", title, 1, score=-0.2)]
    (story,) = cluster(mixed, names=NAMES)
    assert story.score == pytest.approx(0.2)
    assert story.direction == "bullish"


# ── flow ─────────────────────────────────────────────────
EVENTS = (
    "Aselsan yeni fabrikasının temelini attı",
    "Aselsan Polonya'ya radar sistemi ihraç edecek",
    "Aselsan kâr dağıtım politikasını güncelledi",
)


def test_momentum_builds_up_with_new_stories_on_consecutive_days() -> None:
    one_day = news_flow([item(str(i), t, 2 + i) for i, t in enumerate(EVENTS)], now=NOW)
    chain = news_flow([item(str(i), t, 2 + 24 * i) for i, t in enumerate(EVENTS)], now=NOW)
    assert (one_day.streak_days, chain.streak_days) == (1, 3)
    assert one_day.momentum is not None
    assert chain.momentum is not None
    assert chain.momentum == pytest.approx(3 * one_day.momentum, abs=1e-3)
    assert 0 < chain.momentum < 1
    bearish = news_flow(
        [item(str(i), t, 2 + 24 * i, score=-0.6) for i, t in enumerate(EVENTS)], now=NOW
    )
    assert bearish.momentum == -chain.momentum
    assert bearish.direction == "bearish"


def test_a_repeated_story_neither_prolongs_the_streak_nor_adds_momentum() -> None:
    title = EVENTS[1]
    once = news_flow([item("a", title, 50)], now=NOW, names=NAMES)
    daily = news_flow(
        [item("a", title, 50), item("b", title, 26), item("c", title, 2)], now=NOW, names=NAMES
    )
    assert (daily.item_count, daily.story_count, daily.streak_days) == (3, 1, 1)
    assert daily.momentum == once.momentum


def test_a_gap_breaks_the_streak() -> None:
    flow = news_flow([item("a", EVENTS[0], 60), item("b", EVENTS[1], 2)], now=NOW)
    assert flow.streak_days == 1


def test_only_the_last_72_hours_count() -> None:
    flow = news_flow([item("a", EVENTS[0], 73), item("b", EVENTS[1], -1)], now=NOW)
    assert (flow.item_count, flow.momentum, flow.direction) == (0, None, None)
    assert flow_info(flow) is None
    assert flow_line(flow) is None


def test_fact_sentence() -> None:
    chain = news_flow([item(str(i), t, 2 + 24 * i) for i, t in enumerate(EVENTS)], now=NOW)
    assert flow_line(chain) == (
        "Son 72 saatte finansal açıdan önemli 3 haber/bildirim 3 ayrı olayda toplandı; olay akışı "
        "ağırlıklı olumlu, 3 gün üst üste aynı yönde yeni olay var."
    )
    assert flow_line(news_flow([item("a", EVENTS[0])], now=NOW)) is None  # nothing to group
    info = flow_info(chain)
    assert info is not None
    assert (info.window_hours, info.item_count, info.story_count) == (72, 3, 3)
    assert len(info.stories) == 3
