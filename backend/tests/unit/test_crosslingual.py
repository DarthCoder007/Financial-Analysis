"""Turkish and English reports of one event join one story; different events stay apart."""

from datetime import UTC, datetime, timedelta

from app.analysis.scoring import aggregate_sentiment, story_items
from app.news.crosslingual import features, figures, same_event
from app.news.stories import StoryItem, cluster, news_flow

NOW = datetime(2026, 11, 26, 18, 0, tzinfo=UTC)
NAMES = ("NVDA", "NVIDIA Corporation")


def item(id: str, title: str, lang: str, hours: float = 1, score: float = 0.6) -> StoryItem:
    return StoryItem(
        id=id,
        kind="news",
        title=title,
        detail=None,
        published_at=NOW - timedelta(hours=hours),
        score=score,
        confidence=0.8,
        importance="medium",
        language=lang,
    )


def ids(items: list[StoryItem]) -> list[list[str]]:
    return sorted(sorted(i.id for i in s.items) for s in cluster(items, names=NAMES))


def test_figures_are_read_in_their_own_language() -> None:
    assert figures("Borusan 127 milyon dolarlık sipariş aldı", "tr") == {"num:1.27e+08"}
    assert figures("Borusan wins $127 million order", "en") == {"num:1.27e+08"}
    assert figures("Gelir %5,2 arttı", "tr") == figures("Revenue rose 5.2%", "en") == {"pct:5.2"}
    assert figures("1.250,5 TL", "tr") == figures("1,250.5 lira", "en") == {"num:1250.5"}
    assert figures("26 Kasım 2026: 3 yeni model", "tr") == frozenset()  # dates and small counts


def test_one_event_in_two_languages_is_one_story() -> None:
    assert ids(
        [
            item("tr", "Nvidia üçüncü çeyrekte rekor gelir açıkladı: 35,1 milyar dolar", "tr", 5),
            item("en", "Nvidia posts record quarterly revenue of $35.1 billion", "en", 3),
            item("other", "Nvidia yeni Blackwell çipini tanıttı", "tr", 2),
        ]
    ) == [["en", "tr"], ["other"]]


def test_terms_and_names_without_figures() -> None:
    a = features("S&P'den Nvidia'ya not indirimi uyarısı", "tr", frozenset({"nvidia"}))
    b = features("S&P warns of a possible Nvidia downgrade", "en", frozenset({"nvidia"}))
    assert same_event(a, b)
    c = features("Nvidia, Blackwell çiplerinin teslimatına başladı", "tr")
    d = features("Nvidia begins Blackwell chip deliveries", "en")
    assert same_event(c, d)


def test_different_events_stay_apart() -> None:
    assert ids(
        [
            item("launch", "Nvidia yeni çipini tanıttı", "tr", 6),
            item("curbs", "China tightens chip export curbs on Nvidia", "en", 4),
            item("move", "Nvidia shares rose after the opening", "en", 2),
        ]
    ) == [["curbs"], ["launch"], ["move"]]
    # Two amounts: two contracts, even with the same words.
    a = features("Nvidia 2 milyar dolarlık yapay zeka anlaşması imzaladı", "tr")
    b = features("Nvidia signs $5 billion AI deal", "en")
    assert not same_event(a, b)


def test_only_within_a_day() -> None:
    assert ids(
        [
            item("tr", "Nvidia rekor gelir açıkladı: 35,1 milyar dolar", "tr", 50),
            item("en", "Nvidia posts record revenue of $35.1 billion", "en", 2),
        ]
    ) == [["en"], ["tr"]]


def test_the_event_counts_once_in_the_score() -> None:
    items = [
        item("tr", "Nvidia üçüncü çeyrekte rekor gelir açıkladı: 35,1 milyar dolar", "tr", 5, 0.8),
        item("en", "Nvidia posts record quarterly revenue of $35.1 billion", "en", 3, 0.8),
        item("bad", "Nvidia faces new lawsuit over chip design", "en", 2, -0.6),
    ]
    flow = news_flow(items, now=NOW, names=NAMES)
    assert (flow.item_count, flow.story_count) == (3, 2)
    stories = cluster(items, names=NAMES)
    score = aggregate_sentiment(story_items(stories), now=NOW, half_life_days=4.0).score
    assert score is not None
    assert score < 0.4  # the good news counts once against the bad one


def test_unknown_language_keeps_the_word_rule() -> None:
    plain = [
        StoryItem("a", "news", "Nvidia posts record revenue", None, NOW, 0.5, 0.8, "medium"),
        StoryItem("b", "news", "Nvidia rekor gelir açıkladı", None, NOW, 0.5, 0.8, "medium"),
    ]
    assert len(cluster(plain, names=NAMES)) == 2
