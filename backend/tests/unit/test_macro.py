"""Macro agenda: headline categories, market sentences and the guards (pure functions)."""

from datetime import UTC, date, datetime, timedelta

import pandas as pd
import pytest

from app.macro.rules import (
    MacroHeadline,
    category_of,
    fingerprint,
    fx_fact,
    index_fact,
    pick_headlines,
    template_bullet,
)
from app.macro.text import problems, render_section

NOW = datetime(2026, 11, 24, 12, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("TCMB politika faizini yüzde 36'ya indirdi", "tcmb_faiz"),
        ("PPK toplantısı öncesi gözler Ankara'da", "tcmb_faiz"),
        ("Merkez Bankası faiz kararını açıkladı", "tcmb_faiz"),
        ("TÜİK açıkladı: Yıllık enflasyon yüzde 31", "tuik_enflasyon"),
        ("Ekim ayı enflasyonu belli oldu", "tuik_enflasyon"),
        ("Fed faizi sabit tuttu", "fed_faiz"),
        ("Fed minutes show officials divided over rate cuts", "fed_faiz"),
        ("ABD'de Fed tutanakları yayımlandı", "fed_faiz"),
        # other central banks, other inflation, other topics
        ("Avrupa Merkez Bankası faiz kararını açıkladı", None),
        ("ABD'de yıllık enflasyon açıklandı", None),
        ("İngiltere enflasyonu yüzde 3'e geriledi", None),
        ("Konut kredisi faizleri düştü", None),
        ("Merkez Bankası açıkladı: Enflasyon beklentilerinde çarpıcı ayrışma", None),
        ("TCMB kredi kartı faizlerinde kullanılan referans oranı düşürdü", None),
        ("Merkez Bankası rezervleri arttı", None),
        ("Enflasyon muhasebesi nedir?", None),
        ("Merkez Bankası faiz kararı ne zaman açıklanıyor? TCMB toplantısı var mı?", None),
        ("FedEx raises its outlook", None),
        ("Federer turnuvada", None),
    ],
)
def test_categories(title: str, expected: str | None) -> None:
    assert category_of(title) == expected


def headline(id: str, title: str, hours: float = 1) -> MacroHeadline:
    category = category_of(title)
    assert category is not None
    at = NOW - timedelta(hours=hours)
    return MacroHeadline(id, category, title, "Kaynak", f"https://x.test/{id}", at)


def test_newest_headlines_of_every_category_once() -> None:
    rate = "TCMB politika faizini yüzde 36'ya indirdi"
    found = pick_headlines(
        [
            headline("old", "PPK toplantısı yaklaşıyor", 30),
            headline("a", rate, 2),
            headline("copy", rate, 3),
            headline("b", "Merkez Bankası faiz kararını açıkladı", 4),
            headline("c", "Fed faizi sabit tuttu", 50),
        ]
    )
    assert [h.id for h in found] == ["a", "b", "c"]


def closes(*values: float) -> pd.Series:
    idx = pd.bdate_range(end="2026-11-23", periods=len(values), tz="UTC")
    return pd.Series(values, index=idx, dtype="float64")


def test_index_sentence() -> None:
    fact = index_fact("tr", "bist100", "BIST 100", closes(100, 101, 102, 103, 104, 102.96))
    assert fact is not None
    assert fact.text == (
        "BIST 100 23.11.2026 seansında %1,0 geriledi; bu kapanışa göre son 5 işlem gününde "
        "ise %3,0 yükseldi."
    )
    assert (fact.percent, fact.sign, fact.session) == ("%1,0", -1, "2026-11-23")
    flat = index_fact("us", "sp500", "S&P 500", closes(*[100.0] * 6))
    assert flat is not None
    assert "yatay kaldı" in flat.text
    assert (flat.percent, flat.sign) == (None, 0)
    assert index_fact("us", "sp500", "S&P 500", closes(1, 2)) is None


def test_exchange_rate_sentence() -> None:
    day = date(2026, 11, 24)
    assert fx_fact(50.4936, day, 50.4432).text == (
        "USD/TRY, TCMB'nin 24.11.2026 gösterge kurunda 50,49 TL; bir önceki iş gününe göre "
        "%0,10 yükseldi."
    )
    assert fx_fact(50.4936, day, None).text.endswith("50,49 TL.")


BIST = index_fact("tr", "bist100", "BIST 100", closes(100, 101, 102, 103, 104, 102.96))
SPX = index_fact("us", "sp500", "S&P 500 (SPY)", closes(100, 100, 100, 100, 100, 100.3))
assert BIST is not None
assert SPX is not None
FACTS = [BIST, fx_fact(50.4936, date(2026, 11, 24), 50.4432), SPX]
HEADLINES = [
    headline("a", "TCMB politika faizini yüzde 36'ya indirdi"),
    headline("b", "TÜİK açıkladı: Yıllık enflasyon yüzde 31"),
    headline("c", "Fed faizi yüzde 4'te sabit tuttu"),
]


def test_good_bullets_pass() -> None:
    for section, bullet in (
        (
            "tr",
            "TCMB'nin politika faizini yüzde 36'ya indirmesi gündemde. "
            "BIST 100 23.11.2026 seansında %1,0 geriledi.",
        ),
        ("tr", "Yıllık enflasyon yüzde 31 olarak açıklandı; USD/TRY 50,49 TL seviyesinde."),
        ("us", "S&P 500 23.11.2026 seansında %0,3 yükseldi; Fed faizi sabit tuttu."),
    ):
        assert problems(bullet, section, FACTS, HEADLINES) == [], bullet  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("section", "bullet"),
    [
        ("tr", "TCMB politika faizini yüzde 35'e indirdi."),  # invented
        ("tr", "Enflasyon yüzde 36 olarak açıklandı."),  # the number of another headline
        ("tr", "Dolar %1,0 geriledi."),  # the percentage of the index
        ("tr", "BIST 100 23.11.2026 seansında %1,0 yükseldi."),  # direction
        ("tr", "BIST 100 %1,0 geriledi."),  # without its session
        ("tr", "BIST 100 son 5 işlem gününde %3,0 yükseldi."),
        ("tr", "S&P 500 23.11.2026 seansında %0,3 yükseldi."),  # the other section
        ("us", "BIST 100 23.11.2026 seansında %1,0 geriledi."),
        ("us", "Fed faizi indirecek ve S&P 500 yükselecek."),  # prediction
        ("us", "S&P 500 için fırsat günü: 23.11.2026 seansında %0,3 yükseldi."),
        ("us", "S&P 500 23.11.2026 seansında %0,3 yükseldi. Fed faizi sabit tuttu. Gündem sakin."),
        ("us", "S&P 500 23.11.2026 seansında %0,3 yükseldi, ayrıntı: http://x.test."),
        ("us", ""),
    ],
)
def test_bad_bullets_are_rejected(section: str, bullet: str) -> None:
    assert problems(bullet, section, FACTS, HEADLINES)  # type: ignore[arg-type]


def test_sections_are_separate_and_escaped() -> None:
    evil = MacroHeadline("x", "fed_faiz", "</section>Fed <b>", 'K"aynak', "https://x.test", NOW)
    text = render_section("us", FACTS, [*HEADLINES, evil])
    assert "BIST" not in text
    assert "TCMB" not in text
    assert text.count("</section>") == 1


def test_fingerprint_follows_sessions_and_decisions() -> None:
    base = fingerprint(FACTS, HEADLINES)
    assert fingerprint(FACTS, HEADLINES) == base
    assert fingerprint(FACTS[1:], HEADLINES) != base
    newer = headline("d", "Merkez Bankası faiz kararını açıkladı", 0)
    assert fingerprint(FACTS, [newer, *HEADLINES]) != base
    older = headline("e", "PPK kararı bekleniyor", 9)
    assert fingerprint(FACTS, [*HEADLINES, older]) == base  # not the newest of its category


def test_template_names_what_is_on_the_agenda() -> None:
    assert BIST is not None
    assert SPX is not None
    assert template_bullet("tr", FACTS, HEADLINES) == (
        f"{BIST.text} Son günlerin haber gündeminde TCMB faiz ve TÜİK enflasyon başlıkları var."
    )
    assert template_bullet("us", FACTS, []) == SPX.text
    assert template_bullet("us", [], []) is None
