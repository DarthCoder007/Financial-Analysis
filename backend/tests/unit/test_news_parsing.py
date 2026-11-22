"""Normalization, KAP parsing, RSS parsing and symbol tagging."""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from app.news.collectors.kap import importance_for, parse_disclosure, parse_kap_datetime
from app.news.collectors.rss import parse_feed
from app.news.directory import BistDirectory, company_name_tokens
from app.news.normalize import (
    canonical_url,
    clamp_published,
    clean_summary,
    fold,
    strip_html,
    title_hash,
)
from app.news.sources import FeedSource
from app.news.tagger import SymbolTagger
from app.news.types import RawNewsItem

FIXTURES = Path(__file__).parents[1] / "fixtures"
FETCHED = datetime(2026, 11, 22, 12, 0, tzinfo=UTC)
TR_FEED = FeedSource("example_tr", "Örnek", "https://example-tr.test/rss", "TR", "tr")


def _json(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def directory() -> BistDirectory:
    return BistDirectory.from_kap_rows(_json("kap_companies.json"))


# ── normalize ────────────────────────────────────────────────────────────────


def test_canonical_url_removes_tracking_and_noise() -> None:
    a = canonical_url("http://WWW.Example.com/a/b/?utm_source=rss&id=5&fbclid=x#top")
    b = canonical_url("https://www.example.com/a/b?id=5")
    assert a == b == "https://www.example.com/a/b?id=5"


def test_fold_is_turkish_and_diacritic_insensitive() -> None:
    assert fold("Türk Hava Yolları'nın") == "turk hava yollari nin"
    assert fold("TÜRK HAVA YOLLARI") == "turk hava yollari"
    assert fold("İŞ BANKASI ışık") == "is bankasi isik"
    assert title_hash("Aselsan'dan yeni sözleşme!") == title_hash("ASELSAN'DAN YENİ SÖZLEŞME")


def test_strip_html_and_summary() -> None:
    assert strip_html("<p>A &amp; B</p>\n<br/> C") == "A & B C"
    assert clean_summary("Same title", title="same TITLE") is None
    long = clean_summary("word " * 300)
    assert long is not None
    assert long.endswith("…")
    assert len(long) <= 601


def test_clamp_published() -> None:
    future = datetime(2027, 1, 1, tzinfo=UTC)
    assert clamp_published(None, FETCHED) == FETCHED
    assert clamp_published(future, FETCHED) == FETCHED
    past = datetime(2026, 11, 20, tzinfo=UTC)
    assert clamp_published(past, FETCHED) == past


# ── KAP ──────────────────────────────────────────────────────────────────────


def test_kap_datetime_is_istanbul_local() -> None:
    assert parse_kap_datetime("21.11.2026 16:45:27") == datetime(
        2026, 11, 21, 13, 45, 27, tzinfo=UTC
    )


@pytest.mark.parametrize(
    ("cls", "subject", "n", "expected"),
    [
        ("FR", "Finansal Rapor", 1, "high"),
        ("ODA", "Özel Durum Açıklaması (Genel)", 1, "high"),
        ("ODA", "Payların Geri Alınmasına İlişkin Bildirim", 1, "medium"),
        ("DKB", "Pay Alım Satım Bildirimi", 1, "medium"),
        ("DKB", "SPK İşlem Yasağı Nedeniyle Pay Duyurusu", 34, "low"),
        ("DG", "Şirket Genel Bilgi Formu", 1, "low"),
    ],
)
def test_kap_importance(cls: str, subject: str, n: int, expected: str) -> None:
    assert importance_for(cls, subject, n) == expected


def test_parse_real_kap_rows(directory: BistDirectory) -> None:
    rows = _json("kap_thyao_disclosures.json")
    items = [i for r in rows if (i := parse_disclosure(r, fetched_at=FETCHED))]
    assert len(items) == len(rows)
    traffic = next(i for i in items if i.external_id == "1695191")
    assert traffic.kind == "kap_disclosure"
    assert traffic.url == "https://www.kap.org.tr/tr/Bildirim/1695191"
    assert traffic.title.startswith("TÜRK HAVA YOLLARI A.O. — Özel Durum")
    assert traffic.summary == "Ekim 2026 Trafik Sonuçları"
    assert traffic.importance == "high"
    assert traffic.symbols == {"BIST:THYAO": "source"}
    assert traffic.published_at == datetime(2026, 11, 9, 14, 43, 49, tzinfo=UTC)

    broadcast = next(i for i in items if len(i.symbols) > 10)
    assert broadcast.importance == "low"
    assert "BIST:THYAO" in broadcast.symbols

    filtered = parse_disclosure(rows[0], fetched_at=FETCHED, known_tickers=directory.tickers)
    assert filtered is not None
    assert set(filtered.symbols) <= {f"BIST:{t}" for t in directory.tickers}


def test_parse_kap_skips_incomplete_rows() -> None:
    assert parse_disclosure({"disclosureIndex": 1, "subject": ""}, fetched_at=FETCHED) is None
    bad_date = {"disclosureIndex": 1, "subject": "x", "publishDate": "2026-11-21"}
    assert parse_disclosure(bad_date, fetched_at=FETCHED) is None


# ── RSS ──────────────────────────────────────────────────────────────────────


def test_parse_rss_feed() -> None:
    items = parse_feed((FIXTURES / "rss_tr_sample.xml").read_bytes(), TR_FEED, fetched_at=FETCHED)
    by_title = {i.title: i for i in items}
    assert "Linksiz haber" not in by_title  # no link -> dropped
    thy = by_title["Türk Hava Yolları'nın yolcu sayısı ekimde arttı"]
    assert thy.published_at == datetime(2026, 11, 20, 7, 15, tzinfo=UTC)  # +03:00 -> UTC
    assert thy.summary == "THYAO hisseleri & BIST 100 endeksi güne yükselişle başladı."
    assert thy.category == "Şirketler"
    assert thy.importance == "low"
    assert thy.symbols == {}
    assert by_title["Aselsan'dan 120 milyon dolarlık yeni sözleşme"].summary is None  # == title
    assert by_title["Tarihsiz haber"].published_at == FETCHED
    assert by_title["Gelecekten gelen haber"].published_at == FETCHED


def test_per_symbol_feed_tags_source() -> None:
    feed = FeedSource("yahoo_finance", "Yahoo", "https://x.test/{ticker}", "US", "en")
    items = parse_feed(
        (FIXTURES / "rss_us_sample.xml").read_bytes(),
        feed,
        fetched_at=FETCHED,
        symbol="NASDAQ:AAPL",
    )
    assert all(i.symbols == {"NASDAQ:AAPL": "source"} and i.importance == "medium" for i in items)


# ── directory + tagger ───────────────────────────────────────────────────────


def test_company_name_tokens_strip_legal_suffixes() -> None:
    assert company_name_tokens("TÜRK HAVA YOLLARI A.O.") == ("turk", "hava", "yollari")
    assert company_name_tokens("ASELSAN ELEKTRONİK SANAYİ VE TİCARET A.Ş.") == (
        "aselsan",
        "elektronik",
    )
    assert company_name_tokens("AKBANK T.A.Ş.") == ("akbank",)


def test_directory_tickers_and_oids(directory: BistDirectory) -> None:
    assert directory.oid_for("THYAO") == "4028e4a140f2ed720140f376bebb01a7"
    assert "AKMEN" in directory.tickers
    assert "AKM" not in directory.tickers
    assert "GARAN" in directory.tickers
    assert "TGB" not in directory.tickers
    assert ("aselsan",) in directory.aliases
    assert ("ege",) not in directory.aliases  # generic first word


def _tag(directory: BistDirectory, title: str, summary: str | None = None) -> dict[str, str]:
    item = RawNewsItem(
        kind="news",
        source="t",
        source_name="t",
        region="TR",
        language="tr",
        title=title,
        url="https://x.test",
        published_at=FETCHED,
        fetched_at=FETCHED,
        summary=summary,
    )
    return dict(SymbolTagger(directory, ["NYSE:KO"]).tag(item).symbols)


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("Türk Hava Yolları'nın yolcu sayısı arttı", {"BIST:THYAO": "name"}),
        ("THY'den yeni uçak siparişi", {"BIST:THYAO": "name"}),
        ("THYAO hisseleri yükseldi", {"BIST:THYAO": "ticker"}),
        ("Aselsan'dan yeni sözleşme", {"BIST:ASELS": "name"}),
        (
            "Koç Holding ve Sabancı Holding bilançoları",
            {"BIST:KCHOL": "name", "BIST:SAHOL": "name"},
        ),
        ("Ege Endüstri temettü dağıtacak", {"BIST:EGEEN": "name"}),
        ("Ege bölgesinde ihracat rekoru", {}),
        ("Doğan ailesi açıklama yaptı", {}),
        # Live false positives (2026-11-22) from bare first-word aliases:
        ("Borsalara destek veriyor", {}),  # DSTKF
        ("Nane üretiminde lider oldu", {}),  # LIDFA
        ("Fed (Federal Rezerv) faizi sabit tuttu", {}),  # FMIZP
        ("Rodrigo Paz Pereira göreve başladı", {}),  # RODRG
        ("Gelecek yıl büyük ve doğru adımlar", {}),  # GLCVY, BIGCH, DOGVY
        ("Avrupa borsaları değer kazandı", {}),  # AVHOL, DGRVK
        ("Beşiktaş'tan KAP açıklaması", {"BIST:BJKAS": "name"}),
        ("Vakko yeni mağaza açtı", {"BIST:VAKKO": "name"}),
        ("BORSA İSTANBUL'DA SERT DÜŞÜŞ: THYAO VE SISE", {}),  # shouting: tickers skipped
        ("Apple's CEO calls memory pricing unprecedented", {"NASDAQ:AAPL": "alias"}),
        (
            "Coke maker (NYSE: KO) beats; $NVDA rallies; (SPY) flat",
            {"NYSE:KO": "ticker", "NASDAQ:NVDA": "ticker"},
        ),
    ],
)
def test_tagger(directory: BistDirectory, title: str, expected: dict[str, str]) -> None:
    assert _tag(directory, title) == expected


def test_tagger_ignores_sponsor_names_in_sports_news(directory: BistDirectory) -> None:
    # Live regression (2026-11-22, Dünya): tagged BJKAS, FENER, TCELL and TURSG.
    title = "Basketbol derbisinde kazanan Beşiktaş oldu"
    summary = (
        "Türkiye Sigorta Basketbol Süper Ligi'nin 9. haftasında Beşiktaş Fuzul ile Fenerbahçe "
        "Tarfin takımları Turkcell Basketbol Gelişim Merkezi'nde karşılaştı. "
        "Dev derbiyi Beşiktaş 92-88 kazandı."
    )
    assert _tag(directory, title, summary) == {"BIST:BJKAS": "name", "BIST:FENER": "name"}
    # The same brands outside a sponsorship phrase are still tagged.
    assert _tag(directory, "Turkcell ve Türkiye Sigorta bilançolarını açıkladı") == {
        "BIST:TCELL": "name",
        "BIST:TURSG": "name",
    }
    assert _tag(directory, "Fenerbahçe Basketbol kazandı") == {"BIST:FENER": "name"}


def test_tagger_never_downgrades_source_match(directory: BistDirectory) -> None:
    item = RawNewsItem(
        kind="news",
        source="t",
        source_name="t",
        region="TR",
        language="tr",
        title="Türk Hava Yolları",
        url="https://x.test",
        published_at=FETCHED,
        fetched_at=FETCHED,
    )
    item.add_symbol("BIST:THYAO", "source")
    SymbolTagger(directory).tag(item)
    assert item.symbols == {"BIST:THYAO": "source"}
