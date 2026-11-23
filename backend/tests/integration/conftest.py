"""Shared integration fixtures: every external HTTP call mocked with respx."""

import json
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx

from app.news.collectors.kap import COMPANIES_URL, DISCLOSURES_URL
from app.news.sources import GENERAL_FEEDS
from app.providers.isyatirim import MIN_COMPANIES, PAGE_URL
from app.providers.tcmb import RATES_URL
from app.providers.tefas_provider import FUND_PAGE_URL, PRICE_URL

FIXTURES = Path(__file__).parents[1] / "fixtures"
NOW = datetime(2026, 11, 22, 12, 0, tzinfo=UTC)


class MutableClock:
    def __init__(self, now: datetime = NOW) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kwargs: float) -> None:
        self.now += timedelta(**kwargs)


def load_json(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def isyatirim_page() -> str:
    """The sample page, filled up to a plausible number of companies."""
    page = (FIXTURES / "isyatirim_ratios.html").read_text(encoding="utf-8")
    for table, columns in (("temelozet", 8), ("temelfinansal", 7)):
        cells = "<td>A/D</td>" * (columns - 1)
        rows = "".join(f"<tr><td>X{i:03d}</td>{cells}</tr>" for i in range(MIN_COMPANIES))
        page = page.replace(f"<!-- filler {table} -->", rows)
    return page


def fund_page() -> str:
    """TEFAS' page of AFT, reduced to the parts that carry its data."""
    return (FIXTURES / "tefas_aft_page.html").read_text(encoding="utf-8")


KAP_PAGE_REGEX = r"https://www\.kap\.org\.tr/tr/Bildirim/\d+"
ARCHIVE_REGEX = r"https://www\.tcmb\.gov\.tr/kurlar/\d{6}/\d{8}\.xml"


def tcmb_xml(day: date, rate: float) -> bytes:
    xml = (FIXTURES / "tcmb_today.xml").read_bytes()
    xml = xml.replace(b'Tarih="20.11.2026"', f'Tarih="{day:%d.%m.%Y}"'.encode())
    return xml.replace(b"50.4028", str(rate).encode())


def tcmb_archive(request: httpx.Request) -> httpx.Response:
    """USD/TRY 51 in November, 50 in the months before."""
    name = request.url.path.rsplit("/", 1)[1]
    day = date(int(name[4:8]), int(name[2:4]), int(name[:2]))
    return httpx.Response(200, content=tcmb_xml(day, 51.0 if day.month == 11 else 50.0))


@pytest.fixture
def mocked() -> Iterator[respx.MockRouter]:
    with respx.mock(assert_all_called=False) as router:
        router.get(COMPANIES_URL).mock(
            return_value=httpx.Response(200, json=load_json("kap_companies.json"))
        )
        router.post(DISCLOSURES_URL).mock(
            return_value=httpx.Response(200, json=load_json("kap_thyao_disclosures.json"))
        )
        router.get(url__regex=r"https://feeds\.finance\.yahoo\.com/.*").mock(
            return_value=httpx.Response(200, content=(FIXTURES / "rss_us_sample.xml").read_bytes())
        )
        router.get(url__regex=r"https://www\.nasdaq\.com/feed/.*").mock(
            return_value=httpx.Response(503)
        )
        tr = (FIXTURES / "rss_tr_sample.xml").read_bytes()
        us = (FIXTURES / "rss_us_sample.xml").read_bytes()
        for feed in GENERAL_FEEDS:
            body = tr if feed.region == "TR" else us
            router.get(feed.url).mock(return_value=httpx.Response(200, content=body))
        router.post(PRICE_URL).mock(
            return_value=httpx.Response(200, json=load_json("tefas_aft_1m.json"))
        )
        router.get(RATES_URL).mock(
            return_value=httpx.Response(200, content=(FIXTURES / "tcmb_today.xml").read_bytes())
        )
        router.get(url__regex=ARCHIVE_REGEX).mock(side_effect=tcmb_archive)
        router.get(FUND_PAGE_URL + "AFT").mock(return_value=httpx.Response(200, text=fund_page()))
        router.get(PAGE_URL).mock(return_value=httpx.Response(200, text=isyatirim_page()))
        router.get(url__regex=KAP_PAGE_REGEX).mock(
            return_value=httpx.Response(
                200, text=(FIXTURES / "kap_disclosure_page.html").read_text(encoding="utf-8")
            )
        )
        yield router
