"""End-to-end news + TEFAS through the API, with every external HTTP call mocked by respx."""

import json
import re
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from app.main import create_app
from app.news.collectors.kap import COMPANIES_URL, DISCLOSURES_URL
from app.news.sources import GENERAL_FEEDS
from app.providers.tefas_provider import PRICE_URL
from tests.conftest import test_settings

FIXTURES = Path(__file__).parents[1] / "fixtures"
NOW = datetime(2026, 11, 22, 12, 0, tzinfo=UTC)


def _json(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


@pytest.fixture
def mocked() -> Iterator[respx.MockRouter]:
    with respx.mock(assert_all_called=False) as router:
        router.get(COMPANIES_URL).mock(
            return_value=httpx.Response(200, json=_json("kap_companies.json"))
        )
        router.post(DISCLOSURES_URL).mock(
            return_value=httpx.Response(200, json=_json("kap_thyao_disclosures.json"))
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
            return_value=httpx.Response(200, json=_json("tefas_aft_1m.json"))
        )
        yield router


@pytest.fixture
def api(mocked: respx.MockRouter) -> Iterator[TestClient]:
    # Real registry (yfinance + TEFAS); only TEFAS is exercised here.
    app = create_app(test_settings(), clock=lambda: NOW)
    with TestClient(app) as c:
        yield c


def test_bist_symbol_news_reads_through_kap(api: TestClient, mocked: respx.MockRouter) -> None:
    r = api.get("/api/v1/assets/BIST:THYAO/news?limit=5")
    assert r.status_code == 200, r.text
    body = r.json()
    assert len(body["items"]) == 5
    assert body["next_cursor"]
    first = body["items"][0]
    assert first["kind"] == "kap_disclosure"
    assert first["source"] == "kap"
    assert "BIST:THYAO" in first["symbols"]
    assert first["sentiment"] is None
    # request body carried THYAO's member OID
    sent = json.loads(mocked.routes[1].calls[0].request.content)
    assert sent["mkkMemberOidList"] == ["4028e4a140f2ed720140f376bebb01a7"]

    page2 = api.get(f"/api/v1/assets/BIST:THYAO/news?limit=5&cursor={body['next_cursor']}").json()
    ids = {i["id"] for i in body["items"]} | {i["id"] for i in page2["items"]}
    assert len(ids) == 10

    # TTL: a second first-page call does not hit KAP again
    calls = mocked.routes[1].call_count
    api.get("/api/v1/assets/BIST:THYAO/news")
    assert mocked.routes[1].call_count == calls


def test_us_symbol_news_survives_one_failing_feed(api: TestClient) -> None:
    r = api.get("/api/v1/assets/NASDAQ:AAPL/news")
    assert r.status_code == 200
    items = r.json()["items"]
    assert {i["source"] for i in items} == {"yahoo_finance"}  # nasdaq feed returned 503
    assert all(i["symbols"][0] == "NASDAQ:AAPL" for i in items)
    health = api.get("/api/v1/health").json()
    errors = {s["source"]: s["last_error"] for s in health["news_sources"]}
    assert errors["nasdaq:NASDAQ:AAPL"]


def test_fund_news_is_empty_not_an_error(api: TestClient) -> None:
    r = api.get("/api/v1/assets/TEFAS:AFT/news")
    assert r.status_code == 200
    assert r.json() == {"items": [], "next_cursor": None}


def test_general_collection_feed_and_dedup(api: TestClient) -> None:
    service = api.app.state.news_service  # type: ignore[attr-defined]
    api.portal.call(service.refresh_directory)  # type: ignore[union-attr]
    stats = api.portal.call(service.collect_general)  # type: ignore[union-attr]
    # Six TR feeds serve the same XML: only the first copy of each article is stored.
    tr_new = sum(
        s.new for k, s in stats.items() if k in {f.key for f in GENERAL_FEEDS if f.region == "TR"}
    )
    assert tr_new == 5

    feed = api.get("/api/v1/news/feed?market=BIST&kind=news&limit=50").json()["items"]
    titles = [i["title"] for i in feed]
    assert len(titles) == len(set(titles)) == 5
    thy = next(i for i in feed if i["title"].startswith("Türk Hava Yolları"))
    assert thy["symbols"] == ["BIST:THYAO"]
    assert thy["url"].endswith("thy-yolcu?utm_source=rss&utm_medium=feed")  # original URL kept

    us = api.get("/api/v1/news/feed?market=US").json()["items"]
    apple = next(i for i in us if i["title"].startswith("Apple"))
    assert set(apple["symbols"]) == {"NASDAQ:AAPL", "NASDAQ:NVDA"}

    kap = api.get("/api/v1/news/feed?market=BIST&kind=kap_disclosure").json()["items"]
    assert kap
    assert all(i["kind"] == "kap_disclosure" for i in kap)


def test_feed_validation(api: TestClient) -> None:
    assert api.get("/api/v1/news/feed?market=MARS").status_code == 422
    assert api.get("/api/v1/news/feed?limit=0").status_code == 422
    r = api.get("/api/v1/news/feed?cursor=garbage")
    assert r.status_code == 422
    assert r.json()["error"]["message"] == "Invalid cursor"


def test_tefas_prices_and_indicators(api: TestClient) -> None:
    p = api.get("/api/v1/assets/TEFAS:AFT/prices?range=1mo")
    assert p.status_code == 200, p.text
    body = p.json()
    assert body["provenance"]["price_kind"] == "nav"
    assert body["provenance"]["source"] == "tefas"
    assert body["name"]
    assert body["currency"] == "TRY"
    assert all(b["o"] == b["h"] == b["l"] == b["c"] and b["v"] is None for b in body["bars"])

    i = api.get("/api/v1/assets/TEFAS:AFT/indicators?range=1mo&set=rsi14,sma5,atr5,bbands")
    assert i.status_code == 200, i.text
    latest = i.json()["latest"]
    assert latest["close"] == body["bars"][-1]["c"]
    # NAVs keep TEFAS' 6-decimal precision (regression: was rounded to 4)
    last_nav = _json("tefas_aft_1m.json")["resultList"][-1]["fiyat"]
    assert body["bars"][-1]["c"] == round(last_nav, 6)
    assert round(last_nav, 6) != round(last_nav, 4)
    assert latest["ema200"] is None  # only ~1 month of history in the fixture

    h = api.get("/api/v1/assets/TEFAS:AFT/prices?interval=1h&range=1mo")
    assert h.status_code == 422
    assert "one price per day" in h.json()["error"]["message"]

    w = api.get("/api/v1/assets/TEFAS:AFT/prices?interval=1wk&range=1mo").json()
    assert 4 <= len(w["bars"]) <= 6


def test_openapi_includes_news_contract(api: TestClient) -> None:
    paths = api.get("/openapi.json").json()["paths"]
    assert "/api/v1/assets/{symbol}/news" in paths
    assert "/api/v1/news/feed" in paths


def test_regex_helper_sanity() -> None:
    assert re.match(r"https://feeds\.finance\.yahoo\.com/.*", "https://feeds.finance.yahoo.com/rss")
