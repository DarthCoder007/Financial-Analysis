"""Smoke tests against real TEFAS, KAP and RSS endpoints. Run: `uv run pytest -m live`."""

import asyncio
import json
import re
from collections.abc import Iterator

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.providers.http import build_http_client
from app.providers.tefas_provider import FUND_PAGE_URL
from tests.conftest import test_settings

pytestmark = pytest.mark.live
CHUNK = r"<script>self\.__next_f\.push\((\[1,.*?\])\)</script>"


@pytest.fixture(scope="module")
def live_client() -> Iterator[TestClient]:
    with TestClient(
        create_app(test_settings(http_backoff_seconds=0.5, kap_min_interval_seconds=1.0))
    ) as c:
        yield c


@pytest.mark.parametrize("fund", ["AFT", "TCD", "MAC"])
def test_live_tefas_nav(live_client: TestClient, fund: str) -> None:
    p = live_client.get(f"/api/v1/assets/TEFAS:{fund}/prices?range=6mo")
    assert p.status_code == 200, p.text
    body = p.json()
    assert body["provenance"]["price_kind"] == "nav"
    assert body["currency"] == "TRY"
    assert len(body["bars"]) > 80
    assert all(b["o"] == b["h"] == b["l"] == b["c"] > 0 for b in body["bars"])

    i = live_client.get(f"/api/v1/assets/TEFAS:{fund}/indicators?range=6mo")
    assert i.status_code == 200, i.text
    latest = i.json()["latest"]
    assert latest["close"] == body["bars"][-1]["c"]
    assert latest["rsi14"] is not None
    assert latest["atr14"] is not None
    assert latest["atr14"] >= 0


@pytest.mark.parametrize("fund", ["AFT", "GTA", "TTE"])
def test_live_fund_profile_and_benchmark(live_client: TestClient, fund: str) -> None:
    r = live_client.get(f"/api/v1/assets/TEFAS:{fund}/fund-profile")
    assert r.status_code == 200, r.text
    profile = r.json()
    assert all(profile[k] for k in ("founder", "category", "risk", "investors", "size"))
    assert 1 <= len(profile["allocation"]) <= 5
    assert sum(s["weight"] for s in profile["allocation"]) == pytest.approx(1, abs=0.02)

    r = live_client.get(f"/api/v1/assets/TEFAS:{fund}/fund-benchmark")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["sources"][:2] == ["TEFAS", "TCMB"]
    periods = {p["range"]: p for p in body["periods"]}
    assert set(periods) == {"1mo", "3mo", "6mo", "1y"}
    assert all(p["usd_try"] is not None and p["bist100"] is not None for p in periods.values())
    assert all(p["valued_to"] < p["price_to"] for p in periods.values())

    # TEFAS publishes returns itself (percent, calendar months; ours are days like the price chart):
    # they agree whenever both start at the same price.
    own = asyncio.run(_published_returns(fund))
    bars = live_client.get(f"/api/v1/assets/TEFAS:{fund}/prices?range=1y").json()["bars"]
    days = [b["t"][:10] for b in bars]
    compared = 0
    for key, months in (("1mo", 1), ("3mo", 3), ("6mo", 6)):
        period = periods[key]
        start = pd.Timestamp(period["price_to"]) - pd.DateOffset(months=months)
        if next(d for d in days if d >= start.date().isoformat()) == period["price_from"]:
            published = own[f"getiri{months}a"]
            assert period["fund"] * 100 == pytest.approx(published, abs=0.01), key
            compared += 1
    if not compared:
        pytest.skip("no period starts on the same day today")


async def _published_returns(fund: str) -> dict[str, float]:
    async with build_http_client(test_settings()) as http:
        html = (await http.get(FUND_PAGE_URL + fund)).text
    stream = "".join(json.loads(c)[1] for c in re.findall(CHUNK, html, re.S))
    marker = '"periyodikData":'
    found: dict[str, float] = json.JSONDecoder().raw_decode(
        stream, stream.index(marker + "{") + len(marker)
    )[0]
    return found


@pytest.mark.parametrize(
    ("symbol", "kind"), [("BIST:THYAO", "kap_disclosure"), ("NASDAQ:AAPL", "news")]
)
def test_live_symbol_news(live_client: TestClient, symbol: str, kind: str) -> None:
    r = live_client.get(f"/api/v1/assets/{symbol}/news?limit=10")
    assert r.status_code == 200, r.text
    items = r.json()["items"]
    assert items, f"no news for {symbol}"
    assert any(i["kind"] == kind for i in items)
    assert all(symbol in i["symbols"] for i in items)
    times = [i["published_at"] for i in items]
    assert times == sorted(times, reverse=True)
