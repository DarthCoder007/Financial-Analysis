"""Smoke tests against real TEFAS, KAP and RSS endpoints. Run: `uv run pytest -m live`."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from tests.conftest import test_settings

pytestmark = pytest.mark.live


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
