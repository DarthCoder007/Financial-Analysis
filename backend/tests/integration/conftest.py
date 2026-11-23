"""Shared integration fixtures: every external HTTP call mocked with respx."""

import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx

from app.news.collectors.kap import COMPANIES_URL, DISCLOSURES_URL
from app.news.sources import GENERAL_FEEDS
from app.providers.tefas_provider import PRICE_URL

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
        yield router
