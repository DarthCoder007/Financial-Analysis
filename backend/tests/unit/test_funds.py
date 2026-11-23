"""TEFAS fund page, asset groups, dated TCMB rates and the benchmark windows."""

from datetime import date, timedelta

import httpx
import pandas as pd
import pytest
import respx

from app.core.errors import ProviderUnavailableError, SymbolNotFoundError
from app.domain.fund_allocation import MAX_GROUPS, AssetKind, classify, group
from app.domain.fund_benchmark import rate_return, valuation_day, windows
from app.domain.symbols import parse_symbol
from app.providers.tcmb import ARCHIVE_URL, TcmbClient
from app.providers.tefas_provider import (
    FUND_PAGE_URL,
    TefasFundPages,
    founder_of,
    parse_fund_page,
)
from app.schemas.common import Range
from tests.integration.conftest import FIXTURES, fund_page, tcmb_xml

AFT = parse_symbol("TEFAS:AFT")


# ── Fund page ───────────────────────────────────────────────────────────


def test_page_of_a_fund() -> None:
    page = parse_fund_page(fund_page(), "AFT")
    assert page.name == "AK PORTFÖY YENİ TEKNOLOJİLER YABANCI HİSSE SENEDİ FONU"
    assert (page.founder, page.category, page.risk) == ("AK PORTFÖY", "Hisse Senedi Fonu", 6)
    assert (page.investors, page.size) == (124177, 12_846_037_994.86)
    assert page.allocation is not None
    assert dict(page.allocation) == pytest.approx(
        {
            "Ters-Repo": 0.0003,
            "Yabancı Hisse Senedi": 0.9972,
            "Yatırım Fonları Katılma Payları": 0.0025,
        }
    )


@pytest.mark.parametrize(
    ("old", "new", "field"),
    [
        ('"riskDegeri\\":\\"6\\"', '"riskDegeri\\":null', "risk"),
        ('"riskDegeri\\":\\"6\\"', '"riskDegeri\\":\\"9\\"', "risk"),
        ('"riskDegeri\\":\\"6\\"', '"riskDegeri\\":\\"2.5\\"', "risk"),
        ('"riskDegeri\\"', '"baskaAd\\"', "risk"),
        ('"yatirimciSayi\\":124177', '"yatirimciSayi\\":-1', "investors"),
        ('"yatirimciSayi\\":124177', '"yatirimciSayi\\":\\"çok\\"', "investors"),
        ('"portBuyukluk\\":12846037994.86', '"portBuyukluk\\":0', "size"),
        ('"portBuyukluk\\":12846037994.86', '"portBuyukluk\\":true', "size"),
        ('"fonKategori\\":\\"Hisse Senedi Fonu\\"', '"fonKategori\\":\\"\\"', "category"),
        ('"fonUnvan\\"', '"unvan\\"', "name"),
        ('"fonUnvan\\"', '"unvan\\"', "founder"),
        ('"varlikData\\"', '"dagilim\\"', "allocation"),
        ('"portfoyOrani\\":0.25', '"portfoyOrani\\":null', "allocation"),
        ('"varlikData\\":[{', '"varlikData\\":[[{', "allocation"),
    ],
)
def test_a_missing_value_leaves_the_others(old: str, new: str, field: str) -> None:
    html = fund_page()
    old, new = "\\" + old, "\\" + new
    assert old in html
    page = parse_fund_page(html.replace(old, new), "AFT")
    assert getattr(page, field) is None
    complete = parse_fund_page(html, "AFT")
    others = {"risk", "investors", "size", "category", "allocation"} - {field}
    assert all(getattr(page, f) == getattr(complete, f) for f in others)


@pytest.mark.parametrize(
    "html",
    [
        "",
        "<html><body>Bakım çalışması</body></html>",
        fund_page()[:400],
        fund_page().replace("AFT", "GTA"),  # another fund's page
        '<script>self.__next_f.push([1,"\\"profilData\\":{}"])</script>',
        "<script>self.__next_f.push([1,{}])</script><script>self.__next_f.push([nope])</script>",
    ],
)
def test_unreadable_page_is_rejected(html: str) -> None:
    with pytest.raises(ValueError, match="no data"):
        parse_fund_page(html, "AFT")


@pytest.mark.parametrize(
    ("title", "founder"),
    [
        ("AK PORTFÖY YENİ TEKNOLOJİLER YABANCI HİSSE SENEDİ FONU", "AK PORTFÖY"),
        ("MARMARA CAPITAL PORTFÖY HİSSE SENEDİ (TL) FONU", "MARMARA CAPITAL PORTFÖY"),
        ("X PORTFÖY YÖNETİMİ A.Ş. DEĞİŞKEN FON", "X PORTFÖY YÖNETİMİ"),
        (
            "VİENNALİFE EMEKLİLİK VE HAYAT A.Ş. KATKI EMEKLİLİK YATIRIM FONU",
            "VİENNALİFE EMEKLİLİK VE HAYAT A.Ş.",
        ),
        ("GARANTİ ALTIN FONU", None),
        ("PORTFÖY", None),
        ("BİR PORTFÖYLÜ FON", None),
    ],
)
def test_founder_is_the_beginning_of_the_title(title: str, founder: str | None) -> None:
    assert founder_of(title) == founder


@pytest.mark.parametrize(
    ("answer", "error"),
    [
        (httpx.Response(404), SymbolNotFoundError),
        (httpx.Response(403), ProviderUnavailableError),
        (httpx.Response(503), ProviderUnavailableError),
        (httpx.Response(200, text="<html></html>"), ProviderUnavailableError),
        (httpx.ConnectError("no route"), ProviderUnavailableError),
        (httpx.DecodingError("bad gzip"), ProviderUnavailableError),
    ],
)
async def test_page_failures(answer: httpx.Response | Exception, error: type[Exception]) -> None:
    with respx.mock() as router:
        route = router.get(FUND_PAGE_URL + "AFT")
        if isinstance(answer, Exception):
            route.mock(side_effect=answer)
        else:
            route.mock(return_value=answer)
        async with httpx.AsyncClient() as http:
            with pytest.raises(error):
                await TefasFundPages(http, attempts=1, backoff_seconds=0).fetch(AFT)


# ── Asset groups ────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("published", "kind"),
    [
        ("Hisse Senedi", AssetKind.EQUITY),
        ("Yabancı Hisse Senedi", AssetKind.FOREIGN_EQUITY),
        ("Devlet Tahvili", AssetKind.GOVERNMENT_DEBT),
        ("Hazine Bonosu", AssetKind.GOVERNMENT_DEBT),
        ("Döviz Cinsi Kamu İç Borçlanma Araçları", AssetKind.GOVERNMENT_DEBT),
        ("Kamu Dış Borçlanma Araçları", AssetKind.GOVERNMENT_DEBT),
        ("Özel Sektör Tahvili", AssetKind.CORPORATE_DEBT),
        ("Özel Sektör Dış Borçlanma Araçları", AssetKind.CORPORATE_DEBT),
        ("Finansman Bonosu", AssetKind.CORPORATE_DEBT),
        ("Yabancı Kamu Borçlanma Araçları", AssetKind.FOREIGN_DEBT),
        ("Yabancı Özel Sektör Borçlanma Araçları", AssetKind.FOREIGN_DEBT),
        ("Kamu Kira Sertifikaları", AssetKind.LEASE_CERTIFICATE),
        ("Özel Sektör Yurt Dışı Kira Sertifikaları", AssetKind.LEASE_CERTIFICATE),
        ("Ters-Repo", AssetKind.MONEY_MARKET),
        ("Repo", AssetKind.MONEY_MARKET),
        ("Takasbank Para Piyasası", AssetKind.MONEY_MARKET),
        ("BİST Taahhütlü İşlem Pazarı Alım", AssetKind.MONEY_MARKET),
        ("Vadeli Mevduat", AssetKind.DEPOSIT),
        ("Mevduat (Altın)", AssetKind.DEPOSIT),
        ("Katılma Hesabı (TL)", AssetKind.DEPOSIT),
        ("Kıymetli Madenler", AssetKind.PRECIOUS_METAL),
        ("KIYMETLİ MADENLER CİNSİNDEN BYF", AssetKind.PRECIOUS_METAL),
        ("Kıymetli Madenler Cinsinden Kamu Kira Sertifikaları", AssetKind.PRECIOUS_METAL),
        ("Yatırım Fonları Katılma Payları", AssetKind.FUND),
        ("Yabancı Borsa Yatırım Fonları", AssetKind.FUND),
        ("Gayrimenkul Yatırım Fonları Katılma Payları", AssetKind.FUND),
        ("Girişim Sermayesi Yatırımları", AssetKind.REAL_ASSET),
        ("Gayrı Menkul Sertifikası", AssetKind.REAL_ASSET),
        ("Vadeli İşlemler Nakit Teminatları", AssetKind.DERIVATIVE),
        ("Türev Araçları", AssetKind.DERIVATIVE),
        ("Yabancı Menkul Kıymet", AssetKind.OTHER),
        ("Eurobonds", AssetKind.OTHER),
        ("Yeni Bir Tür", AssetKind.OTHER),
    ],
)
def test_published_types_are_grouped(published: str, kind: AssetKind) -> None:
    assert classify(published) is kind


def test_small_groups_are_merged() -> None:
    shares = group(
        [
            ("Hisse Senedi", 0.50),
            ("Yabancı Hisse Senedi", 0.20),
            ("Devlet Tahvili", 0.10),
            ("Hazine Bonosu", 0.05),
            ("Ters-Repo", 0.06),
            ("Mevduat (TL)", 0.04),
            ("Kıymetli Madenler", 0.03),
            ("Diğer", 0.02),
            ("Türev Araçları", 0.0),
        ]
    )
    assert shares is not None
    assert len(shares) == MAX_GROUPS
    assert [(s.kind.value, s.weight) for s in shares] == [
        ("equity", 0.5),
        ("foreign_equity", 0.2),
        ("government_debt", 0.15),
        ("money_market", 0.06),
        ("other", 0.09),
    ]


def test_five_groups_stay_as_they_are() -> None:
    names = ["Hisse Senedi", "Devlet Tahvili", "Ters-Repo", "Mevduat (TL)", "Kıymetli Madenler"]
    shares = group([(n, 0.2) for n in names])
    assert shares is not None
    assert AssetKind.OTHER not in {s.kind for s in shares}
    borrowed = group([("Devlet Tahvili", 1.2), ("Repo", -0.2)])
    assert borrowed is not None
    assert [(s.kind.value, s.weight) for s in borrowed] == [
        ("government_debt", 1.2),
        ("money_market", -0.2),
    ]


@pytest.mark.parametrize(
    "rows",
    [
        [],
        [("Hisse Senedi", 0.6)],  # rows are missing
        [("Hisse Senedi", 0.6), ("Repo", 0.6)],
        [("Hisse Senedi", float("nan"))],
    ],
)
def test_incomplete_allocation_is_not_shown(rows: list[tuple[str, float]]) -> None:
    assert group(rows) is None


# ── USD/TRY of a past day ───────────────────────────────────────────────


async def _rate_on(day: date, answers: dict[date, httpx.Response]) -> tuple[float, date]:
    with respx.mock() as router:
        for d, answer in answers.items():
            router.get(ARCHIVE_URL.format(day=d)).mock(return_value=answer)
        async with httpx.AsyncClient() as http:
            quote = await TcmbClient(http, attempts=1, backoff_seconds=0).usd_try_on(day)
    return quote.rate, quote.date


async def test_rate_of_a_day_and_of_a_holiday() -> None:
    friday, thursday = date(2026, 11, 20), date(2026, 11, 19)
    xml = httpx.Response(200, content=(FIXTURES / "tcmb_today.xml").read_bytes())
    assert await _rate_on(friday, {friday: xml}) == (50.4028, friday)
    assert await _rate_on(date(2026, 11, 22), {friday: xml}) == (50.4028, friday)  # Sunday
    holiday = {
        friday: httpx.Response(404),
        thursday: httpx.Response(200, content=tcmb_xml(thursday, 50.3)),
    }
    assert await _rate_on(friday, holiday) == (50.3, thursday)


@pytest.mark.parametrize(
    "answer",
    [
        httpx.Response(503),
        httpx.Response(403),
        httpx.Response(200, text="<html>Bakım</html>"),
        httpx.Response(200, content=tcmb_xml(date(2026, 11, 19), 50.3)),  # not the day asked for
    ],
)
async def test_rate_failures(answer: httpx.Response) -> None:
    with pytest.raises(ProviderUnavailableError):
        await _rate_on(date(2026, 11, 20), {date(2026, 11, 20): answer})


async def test_the_search_for_a_rate_ends() -> None:
    day = date(2026, 11, 20)
    with pytest.raises(ProviderUnavailableError, match="no rate"):
        await _rate_on(
            day,
            {
                d: httpx.Response(404)
                for d in (day - timedelta(days=i) for i in range(11))
                if d.weekday() < 5
            },
        )


# ── Benchmark windows ───────────────────────────────────────────────────

TODAY = date(2026, 11, 23)


def series(start: str, end: str = "2026-11-23", first: float = 100.0) -> pd.Series:
    days = pd.bdate_range(start, end, tz="UTC")
    return pd.Series([first + i for i in range(len(days))], index=days)


def test_windows_start_at_the_first_price_in_the_range() -> None:
    nav, index = series("2025-11-03"), series("2025-11-03", "2026-11-23", 10_000.0)
    found = windows(nav, index, TODAY)
    assert [w.range for w in found] == [Range.M1, Range.M3, Range.M6, Range.Y1]
    month, quarter = found[0], found[1]
    assert (month.price_from, month.price_to) == (date(2026, 10, 23), TODAY)
    # A price dated Monday values the fund at Friday's close.
    assert (month.valued_from, month.valued_to) == (date(2026, 10, 22), date(2026, 11, 20))
    assert month.fund == pytest.approx(
        nav[pd.Timestamp(TODAY, tz="UTC")] / nav[pd.Timestamp("2026-10-23", tz="UTC")] - 1
    )
    assert month.bist100 == pytest.approx(
        index[pd.Timestamp("2026-11-20", tz="UTC")] / index[pd.Timestamp("2026-10-22", tz="UTC")]
        - 1
    )
    # 23 August 2026 is a Sunday.
    assert (quarter.price_from, quarter.valued_from) == (date(2026, 8, 24), date(2026, 8, 21))


def test_todays_unfinished_index_bar_is_not_used() -> None:
    nav, index = series("2026-10-01"), series("2026-10-01", first=10_000.0)
    before = windows(nav, index, TODAY)[0].bist100
    index.iloc[-1] *= 2
    assert windows(nav, index, TODAY)[0].bist100 == before


def test_periods_a_fund_has_no_prices_for_are_left_out() -> None:
    assert [w.range for w in windows(series("2026-07-01"), None, TODAY)] == [Range.M1, Range.M3]
    assert windows(series("2026-11-20"), None, TODAY) == []
    assert windows(series("2025-11-03", "2026-09-16"), None, TODAY) == []  # closed fund
    assert windows(series("2025-11-03")[:0], None, TODAY) == []


def test_without_the_index_the_fund_is_still_compared() -> None:
    month = windows(series("2026-10-01"), None, TODAY)[0]
    assert month.bist100 is None
    assert month.fund > 0
    assert (month.valued_from, month.valued_to) == (date(2026, 10, 22), date(2026, 11, 20))
    # The index data starts after the first valuation day.
    assert windows(series("2026-10-01"), series("2026-11-10"), TODAY)[0].bist100 is None


def test_valuation_day_skips_holidays() -> None:
    index = series("2026-10-01")
    index = index.drop(pd.Timestamp("2026-10-29", tz="UTC"))
    assert valuation_day(date(2026, 10, 30), index) == date(2026, 10, 28)
    assert valuation_day(date(2026, 10, 30), None) == date(2026, 10, 29)
    stale = series("2026-10-01", "2026-10-09")
    assert valuation_day(TODAY, stale) == date(2026, 11, 20)


def test_rate_return() -> None:
    a, b = date(2026, 10, 22), date(2026, 11, 20)
    assert rate_return({a: 50.0, b: 51.0}, a, b) == pytest.approx(0.02)
    assert rate_return({a: 50.0}, a, b) is None
