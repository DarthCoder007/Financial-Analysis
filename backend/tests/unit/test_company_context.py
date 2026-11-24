"""Company names in Turkish news: the whole BIST directory, without false positives."""

from datetime import UTC, datetime

import pytest

from app.news.company_context import cased_tokens, weak_aliases
from app.news.directory import BistDirectory, company_name_tokens
from app.news.normalize import tokens
from app.news.tagger import SymbolTagger
from app.news.types import RawNewsItem

NOW = datetime(2026, 11, 24, 12, 0, tzinfo=UTC)
COMPANIES = {
    "KCHOL": "KOÇ HOLDİNG A.Ş.",
    "KOCMT": "KOÇ METALURJİ A.Ş.",
    "SISE": "TÜRKİYE ŞİŞE VE CAM FABRİKALARI A.Ş.",
    "SMRTG": "SMART GÜNEŞ ENERJİSİ TEKNOLOJİLERİ ÜRETİM SANAYİ VE TİCARET A.Ş.",
    "GUNES": "GÜNEŞ SİGORTA A.Ş.",
    "DOHOL": "DOĞAN ŞİRKETLER GRUBU HOLDİNG A.Ş.",
    "DGNMO": "DOĞANLAR MOBİLYA GRUBU İMALAT SANAYİ VE TİCARET A.Ş.",
    "KONTR": "KONTROLMATİK TEKNOLOJİ ENERJİ VE MÜHENDİSLİK A.Ş.",
    "KATMR": "KATMERCİLER ARAÇ ÜSTÜ EKİPMAN SANAYİ VE TİCARET A.Ş.",
    "KARSN": "KARSAN OTOMOTİV SANAYİİ VE TİCARET A.Ş.",
    "ZOREN": "ZORLU ENERJİ ELEKTRİK ÜRETİM A.Ş.",
    "MAVI": "MAVİ GİYİM SANAYİ VE TİCARET A.Ş.",
    "AVHOL": "AVRUPA YATIRIM HOLDİNG A.Ş.",
    "GSIPD": "GOLDMAN SACHS INTERNATIONAL",
    "CCOLA": "COCA-COLA İÇECEK A.Ş.",
    "FROTO": "FORD OTOMOTİV SANAYİ A.Ş.",
    "TURSG": "TÜRKİYE SİGORTA A.Ş.",
    "TCELL": "TURKCELL İLETİŞİM HİZMETLERİ A.Ş.",
    "FENER": "FENERBAHÇE FUTBOL A.Ş.",
    "AKFGY": "AKFEN GAYRİMENKUL YATIRIM ORTAKLIĞI A.Ş.",
    "AKFYE": "AKFEN YENİLENEBİLİR ENERJİ A.Ş.",
    "A1CAP": "A1 CAPITAL YATIRIM MENKUL DEĞERLER A.Ş.",
    "BINHO": "1000 YATIRIMLAR HOLDİNG A.Ş.",
}


@pytest.fixture(scope="module")
def tagger() -> SymbolTagger:
    rows = [
        {"stockCode": t, "kapMemberTitle": title, "mkkMemberOid": t}
        for t, title in COMPANIES.items()
    ]
    return SymbolTagger(BistDirectory.from_kap_rows(rows))


def tag(tagger: SymbolTagger, title: str, summary: str | None = None, lang: str = "tr") -> set[str]:
    item = RawNewsItem(
        kind="news",
        source="t",
        source_name="t",
        region="TR",
        language=lang,
        title=title,
        url="https://x.test",
        published_at=NOW,
        fetched_at=NOW,
        summary=summary,
    )
    return {s[5:] for s in tagger.tag(item).symbols if s.startswith("BIST:")}


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        # title roots of companies without a curated nickname
        ("Katmerciler 45 milyon dolarlık ihracat sözleşmesi imzaladı", {"KATMR"}),
        ("Katmerciler'den KAP'a açıklama: yeni ihale kazandı", {"KATMR"}),
        ("Karsan'ın bilançosu açıklandı", {"KARSN"}),
        ("Kontrolmatik hisseleri devre kesti", {"KONTR"}),
        ("Zorlu Enerji santral satışı için teklif aldı", {"ZOREN"}),
        ("Akfen Yenilenebilir yeni santral yatırımına başladı", {"AKFYE"}),
        ("Smart Güneş fabrika kapasitesini artırıyor", {"SMRTG"}),
        ("Koç Holding temettü kararı aldı", {"KCHOL"}),
    ],
)
def test_every_listed_company_can_be_tagged(
    tagger: SymbolTagger, title: str, expected: set[str]
) -> None:
    assert tag(tagger, title) == expected


@pytest.mark.parametrize(
    "title",
    [
        # everyday words, names and places
        "Koç burcu için bugün şirket kurmak isteyenlere öneriler",
        "Koç: Şirket hisselerini almadım",
        "Bir şişe suyun fiyatı 20 TL oldu",
        "Şişe fiyatlarına zam, üretim maliyeti arttı",
        "Güneş enerjisi yatırımları rekor kırdı",
        "Güneş tutulması nedeniyle borsa erken mi kapanacak?",
        "Prof. Dr. Güneş: Faiz kararı şirketleri etkiler",
        "Aydın Doğan'ın sermaye yorumu",
        "Yeni doğan çetesi davasında milyon liralık ceza",
        "Mavi akım projesinde fiyat anlaşması",
        "Zorlu bir yıl: şirketler bilanço açıklıyor",
        "Zorlu geçen yılda ihracat milyar dolara ulaştı",
        # group, foreign parent, employer of a quoted analyst, institutions, numbers
        "Katmerciler ailesi yeni şirket kurdu",
        "Goldman Sachs petrol fiyatı tahminini açıkladı",
        "Coca-Cola Europacific şirketine rekabet soruşturması",
        "Ford küresel üretim kapasitesini azaltıyor",
        "Avrupa Yatırım Bankası 100 milyon euro kredi verdi",
        "A1 Capital Genel Müdür Yardımcısı altın fiyatlarını yorumladı",
        "Dow Jones 1000 puan yükseldi, hisse alımları arttı",
        # no business context, or not written as a name
        "Katmerciler köyünde şenlik düzenlendi",
        "Karsan ve arkadaşları tatile çıktı",
        "karsan katmerciler gibi sözcükler şirketlerde yaygınlaşıyor",
        # part of another word
        "Katmercilerköy fabrika yangını şirketi durdurdu",
    ],
)
def test_words_that_do_not_mean_the_company(tagger: SymbolTagger, title: str) -> None:
    assert tag(tagger, title) == set()


@pytest.mark.parametrize(
    ("title", "summary"),
    [
        ("Türkiye Sigorta Basketbol Süper Ligi'nde haftanın maçları", None),
        ("Voleybolda derbi heyecanı", "Turkcell Kadınlar Ligi'nde sponsor Koç Holding salonda"),
        ("Şampiyonlar Ligi yarı final hakemleri belli oldu", "Maçın sponsoru Karsan"),
        ("Koç Holding'in desteklediği milli takım finalde", "Altın madalya maçı bu akşam"),
    ],
)
def test_sponsors_in_sports_news_are_not_tagged(
    tagger: SymbolTagger, title: str, summary: str | None
) -> None:
    assert tag(tagger, title, summary) == set()


def test_clubs_and_finance_news_about_sports_keep_their_tags(tagger: SymbolTagger) -> None:
    assert tag(tagger, "Fenerbahçe derbi maçını kazandı") == {"FENER"}
    assert tag(tagger, "Turkcell ligin isim sponsoru oldu, hisseleri yükseldi") == {"TCELL"}
    assert tag(tagger, "Fenerbahçe Futbol bedelli sermaye artırımı açıkladı") == {"FENER"}


def test_title_roots_are_only_used_in_turkish_texts(tagger: SymbolTagger) -> None:
    assert tag(tagger, "Karsan shares rise after TL bond sale", lang="en") == set()


def test_shared_and_ambiguous_roots_are_no_aliases() -> None:
    names = {t: company_name_tokens(title) for t, title in COMPANIES.items()}
    found = weak_aliases(names)
    for root in ("koc", "sise", "gunes", "dogan", "akfen", "zorlu", "mavi", "ford", "turkiye"):
        assert (root,) not in found
    assert found[("katmerciler",)] == "KATMR"
    assert found[("zorlu", "enerji")] == "ZOREN"
    assert ("avrupa", "yatirim") not in found
    assert not any(a[0].isdigit() for a in found)


def test_cased_tokens_are_the_words_used_for_matching() -> None:
    text = "ASELSAN'ın İhracatı %12,5 arttı; Şişecam & Koç-Holding: 3. çeyrek"
    assert [w for w, _ in cased_tokens(text)] == tokens(text)
    assert cased_tokens("İş bankası") == [("is", True), ("bankasi", False)]
