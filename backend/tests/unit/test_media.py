"""Phase 3 rules: volume on the wire, feed catalogue, ticker tags, breaking items and the guarded
watchlist summary. Pure functions only."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from app.db.models import NewsItemRow
from app.news.breaking import Evidence, reason_for
from app.news.collectors.rss import parse_feed, ticker_tags
from app.news.daily_summary import (
    Item,
    SummaryOut,
    pick_items,
    problems,
    render_items,
    template_bullets,
    to_bullets,
)
from app.news.directory import BistDirectory
from app.news.normalize import canonical_url, dedup_title
from app.news.sources import GENERAL_FEEDS
from app.news.tagger import SymbolTagger
from app.services.price_service import wire_volume

T0 = datetime(2026, 11, 26, 9, 0, tzinfo=UTC)


# ── volume ──────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("volume", "moved", "expected"),
    [
        (29_477_407.0, True, 29_477_407),
        (0.0, True, None),  # Yahoo: first hour of a BIST session
        (0.0, False, 0),  # a flat auction bar without trades
        (float("nan"), True, None),  # funds
        (-5.0, True, None),
    ],
)
def test_wire_volume(volume: float, moved: bool, expected: int | None) -> None:
    assert wire_volume(volume, moved=moved) == expected


# ── feeds ───────────────────────────────────────────────────────────────────


def test_feed_catalogue_is_consistent() -> None:
    keys = [f.key for f in GENERAL_FEEDS]
    assert len(keys) == len(set(keys))
    assert len({f.url for f in GENERAL_FEEDS}) == len(keys)
    assert all(f.url.startswith("https://") and not f.is_per_symbol for f in GENERAL_FEEDS)
    tr = {f.key for f in GENERAL_FEEDS if f.region == "TR"}
    us = {f.key for f in GENERAL_FEEDS if f.region == "US"}
    assert {"bloomberght", "aa_ekonomi", "ekonomim", "dunya", "investing_tr", "foreks"} <= tr
    assert {"cnbc_markets", "marketwatch", "investing_us", "seekingalpha", "fed_monetary"} <= us
    assert [f.key for f in GENERAL_FEEDS if f.ticker_tags] == ["seekingalpha"]


@pytest.mark.parametrize(
    ("tags", "expected"),
    [
        ([{"term": "nvda"}], ("NVDA",)),
        ([{"term": "vmrk"}, {"term": "vno"}], ("VMRK", "VNO")),
        ([{"term": "brk-b"}], ("BRK.B",)),
        ([{"term": t} for t in ("a", "b", "c", "d")], ()),  # a roundup
        ([{"term": "Economy"}, {"term": "Top News"}], ()),  # words, not tickers
        ([], ()),
    ],
)
def test_ticker_tags(tags: list[dict[str, str]], expected: tuple[str, ...]) -> None:
    assert ticker_tags(tags) == expected


SA_FEED = b"""<?xml version="1.0"?><rss version="2.0"><channel><title>SA</title>
<item><title>RTX wins $2.53B contract for F-35 engine sustainment</title>
<link>https://seekingalpha.com/news/1-rtx?utm_source=feed_news_all&amp;utm_medium=referral</link>
<category>rtx</category><pubDate>Wed, 26 Nov 2026 02:00:00 GMT</pubDate></item>
<item><title>Chip stocks trade lower</title><link>https://seekingalpha.com/news/2-x</link>
<category>nvda</category><category>aapl</category>
<pubDate>Wed, 26 Nov 2026 02:00:00 GMT</pubDate></item>
</channel></rss>"""


def test_seeking_alpha_tickers_tag_known_us_symbols() -> None:
    source = next(f for f in GENERAL_FEEDS if f.key == "seekingalpha")
    items = parse_feed(SA_FEED, source, fetched_at=T0)
    assert [i.tickers for i in items] == [("RTX",), ("NVDA", "AAPL")]
    assert canonical_url(items[0].url) == "https://seekingalpha.com/news/1-rtx"
    tagger = SymbolTagger(BistDirectory.from_kap_rows([]), ["NYSE:RTX"])
    tagged = [tagger.tag(i).symbols for i in items]
    assert tagged[0] == {"NYSE:RTX": "ticker"}  # followed: exchange known
    assert tagged[1] == {"NASDAQ:NVDA": "ticker", "NASDAQ:AAPL": "ticker"}  # curated table


def test_unknown_tickers_are_not_guessed() -> None:
    source = next(f for f in GENERAL_FEEDS if f.key == "seekingalpha")
    items = parse_feed(SA_FEED, source, fetched_at=T0)
    tagger = SymbolTagger(BistDirectory.from_kap_rows([]))
    assert tagger.tag(items[0]).symbols == {}  # RTX: exchange not known


def test_dedup_title_strips_wire_labels_only() -> None:
    assert dedup_title("Exclusive-Fed holds rates") == dedup_title("Fed holds rates - Reuters")
    assert dedup_title("SON DAKİKA: TCMB faizi sabit tuttu") == "tcmb faizi sabit tuttu"
    assert dedup_title("AA") == "aa"  # nothing left: the title itself
    assert dedup_title("Garanti BBVA - Akbank birleşmesi") == "garanti bbva akbank birlesmesi"


# ── breaking ────────────────────────────────────────────────────────────────


def _evidence(**kw: Any) -> Evidence:
    base: dict[str, Any] = {
        "kind": "kap_disclosure",
        "importance": "high",
        "material": True,
        "score": 0.2,
        "confidence": 0.7,
        "mentions": 1,
    }
    return Evidence(**(base | kw))


@pytest.mark.parametrize(
    ("kw", "expected"),
    [
        ({}, "critical_kap"),
        ({"score": -0.05}, "critical_kap"),  # weight, not direction
        ({"mentions": 2}, "critical_kap"),
        ({"mentions": 3}, None),
        ({"importance": "medium"}, None),
        ({"material": False}, None),
        ({"material": None, "score": None}, None),
        ({"kind": "news", "score": 0.6}, "strong_news"),
        ({"kind": "news", "score": -0.5}, "strong_news"),
        ({"kind": "news", "score": 0.45}, None),
        ({"kind": "news", "score": 0.8, "confidence": 0.5}, None),
        ({"kind": "news", "score": 0.8, "mentions": 2}, None),
        ({"kind": "macro", "score": 0.9}, None),
    ],
)
def test_breaking_reason(kw: dict[str, Any], expected: str | None) -> None:
    assert reason_for(_evidence(**kw)) == expected


# ── watchlist summary ───────────────────────────────────────────────────────


def _row(n: int, *, kind: str = "news", hours: float = 1, **kw: Any) -> NewsItemRow:
    kap = kind == "kap_disclosure"
    values: dict[str, Any] = {
        "id": f"{kind}-{n}",
        "kind": kind,
        "source": "kap" if kap else "aa",
        "source_name": "KAP" if kap else "AA",
        "region": "TR",
        "language": "tr",
        "title": f"Başlık {n}",
        "summary": None,
        "url": f"https://x.test/{n}",
        "category": "Özel Durum Açıklaması (Genel)" if kap else None,
        "importance": "high" if kap else "low",
        "published_at": T0 - timedelta(hours=hours),
        "sentiment_label": "neutral",
        "sentiment_score": 0.0,
        "sentiment_material": True,
        "sentiment_scored_at": T0,
    }
    return NewsItemRow(**(values | kw))


def test_pick_items_weights_stories_and_skips_roundups() -> None:
    rows = [
        ("BIST:THYAO", _row(1, hours=1)),
        ("BIST:THYAO", _row(2, kind="kap_disclosure", hours=3)),
        ("BIST:THYAO", _row(3, hours=2, title="Başlık 1 - Reuters")),  # same story as 1
        ("NASDAQ:AAPL", _row(4, hours=4)),
        ("NASDAQ:AAPL", _row(5, hours=5)),  # roundup of many firms
        ("BIST:ASELS", _row(1, hours=1)),  # the same item tagged twice: once is enough
    ]
    items = pick_items(rows, {"news-5": 7}, {"kap_disclosure-2": "Etki cümlesi."})
    assert [(i.ref, i.id, i.symbol) for i in items] == [
        ("n1", "news-1", "BIST:THYAO"),
        ("n2", "kap_disclosure-2", "BIST:THYAO"),
        ("n3", "news-4", "NASDAQ:AAPL"),
    ]
    assert items[1].summary == "Etki cümlesi."


def _items() -> list[Item]:
    kap = _row(1, kind="kap_disclosure", title="THY — Yeni İş İlişkisi", summary="120 milyon USD")
    rows = [
        ("BIST:THYAO", kap),
        ("BIST:THYAO", _row(2, title="THY'den rekor yolcu")),
        ("NASDAQ:AAPL", _row(3, title="Apple <b>event</b>", language="en")),
    ]
    return pick_items(rows, {}, {})


def test_template_and_rendered_input() -> None:
    items = _items()
    bullets = template_bullets(items)
    assert [b.symbols for b in bullets] == [["BIST:THYAO"], ["NASDAQ:AAPL"]]
    assert bullets[0].text == (
        "THYAO, KAP'ta yeni bildirim yayımladı: Özel Durum Açıklaması (Genel). (+1 gelişme daha)"
    )
    lines = render_items(items)
    assert lines[0].startswith('<news ref="n1" code="THYAO" kind="kap"')
    assert "&lt;b&gt;" in lines[2]
    assert "<b>" not in lines[2]


def _out(*bullets: tuple[str, list[str]]) -> SummaryOut:
    return SummaryOut.model_validate({"bullets": [{"text": t, "ids": i} for t, i in bullets]})


def test_problems_accepts_a_faithful_summary() -> None:
    items = _items()
    out = _out(
        ("THYAO, 120 milyon USD tutarında yeni bir iş ilişkisi duyurdu.", ["n1", "n2"]),
        ("AAPL bir ürün etkinliği düzenleyeceğini açıkladı.", ["n3"]),
    )
    assert problems(out, items) == []
    assert [b.symbols for b in to_bullets(out, items)] == [["BIST:THYAO"], ["NASDAQ:AAPL"]]


@pytest.mark.parametrize(
    ("bullet", "problem"),
    [
        (("THYAO, 130 milyon USD tutarında iş aldı.", ["n1"]), "girdide olmayan sayı"),
        (("THYAO hisseleri yükselecek.", ["n1"]), "öngörü"),
        (("THYAO için alım fırsatı doğdu.", ["n1"]), "öngörü"),
        (("THYAO hissesini almanızı tavsiye ederiz.", ["n1"]), "yasaklı"),
        (("Havayolu şirketi yeni iş duyurdu.", ["n1"]), "varlık kodu yok"),
        (("THYAO yeni iş duyurdu.", ["n9"]), "bilinmeyen kaynak"),
        (("THYAO yeni iş duyurdu, kaynak n1.", ["n1"]), "kaynak kimliği"),
        (("THYAO yeni iş duyurdu!", ["n1"]), "ünlem"),
        (("THYAO bkz. https://kap.org.tr", ["n1"]), "bağlantı"),
    ],
)
def test_problems_reject_rule_breaks(bullet: tuple[str, list[str]], problem: str) -> None:
    found = problems(_out(bullet), _items())
    assert any(problem in p for p in found), found


def test_problems_reject_counts_and_repeats() -> None:
    items = _items()
    assert problems(_out(), items)  # no bullet
    same = ("THYAO yeni iş duyurdu.", ["n1"])
    assert any("tekrar" in p for p in problems(_out(same, same), items))
    four = [("THYAO yeni iş duyurdu.", ["n1"])] * 4
    assert any("madde sayısı" in p for p in problems(_out(*four), items))


def test_pick_items_leave_room_for_quiet_assets() -> None:
    busy = [("NASDAQ:NVDA", _row(n, hours=n, title=f"Nvidia {n}")) for n in range(1, 10)]
    quiet = [("BIST:KRDMD", _row(20, kind="kap_disclosure", hours=12))]
    items = pick_items(busy + quiet, {}, {})
    symbols = [i.symbol for i in items]
    assert symbols.count("NASDAQ:NVDA") == 4
    assert "BIST:KRDMD" in symbols


def test_problems_reject_one_asset_crowding_the_summary() -> None:
    rows = [("NASDAQ:NVDA", _row(n, hours=n, title=f"Nvidia {n}")) for n in range(1, 4)]
    rows.append(("BIST:KRDMD", _row(9, kind="kap_disclosure", hours=5)))
    items = pick_items(rows, {}, {})
    nvda = [i.ref for i in items if i.symbol == "NASDAQ:NVDA"]
    three = [(f"NVDA haberi {n} yayımlandı.", [ref]) for n, ref in enumerate(nvda, 1)]
    assert any("fazla madde" in p for p in problems(_out(*three), items))
    assert problems(_out(*three[:2]), items) == []
