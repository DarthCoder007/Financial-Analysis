import respx
from fastapi.testclient import TestClient

from app.core.disclaimer import get_disclaimer
from app.main import create_app
from app.providers.registry import ProviderRegistry
from app.schemas.common import TechnicalStatus
from tests.conftest import FakePriceProvider, test_settings
from tests.integration.conftest import NOW

DEV = {"X-Device-Id": "device-test-0001"}
OTHER = {"X-Device-Id": "device-test-0002"}


def _client(fake_provider: FakePriceProvider, **overrides: object) -> TestClient:
    app = create_app(
        test_settings(**overrides),
        registry=ProviderRegistry([fake_provider]),
        llm=None,
        clock=lambda: NOW,
    )
    return TestClient(app)


def test_watchlist_crud(mocked: respx.MockRouter, fake_provider: FakePriceProvider) -> None:
    with _client(fake_provider) as c:
        empty = c.get("/api/v1/watchlist", headers=DEV).json()
        assert empty == {"items": [], "max_items": 50, "disclaimer": get_disclaimer()}
        r = c.post("/api/v1/watchlist", json={"symbol": "bist:thyao"}, headers=DEV)
        assert r.status_code == 200, r.text
        c.post("/api/v1/watchlist", json={"symbol": "NASDAQ:AAPL"}, headers=DEV)
        again = c.post("/api/v1/watchlist", json={"symbol": "BIST:THYAO"}, headers=DEV).json()
        # same added_at (fixed test clock) -> tie broken by symbol
        assert [i["symbol"] for i in again["items"]] == ["BIST:THYAO", "NASDAQ:AAPL"]

        item = again["items"][0]
        assert item["market"] == "BIST"
        assert item["quote"]["currency"] == "TRY"
        assert item["quote"]["data_as_of"].startswith("2026-11-20")
        assert item["quote_error"] is None
        assert item["analysis"] is None  # nothing cached yet
        assert item["technical_status"] in set(TechnicalStatus)

        c.get("/api/v1/assets/BIST:THYAO/analysis")
        brief = c.get("/api/v1/watchlist", headers=DEV).json()["items"][0]["analysis"]
        assert brief["dominant_scenario"] in {"bullish", "base", "bearish"}

        assert c.get("/api/v1/watchlist", headers=OTHER).json()["items"] == []  # per device
        news = c.app.state.news_service  # type: ignore[attr-defined]
        assert c.portal is not None
        assert "BIST:THYAO" in c.portal.call(news.tracked)

        after = c.delete("/api/v1/watchlist/BIST:THYAO", headers=DEV).json()
        assert [i["symbol"] for i in after["items"]] == ["NASDAQ:AAPL"]
        assert c.delete("/api/v1/watchlist/BIST:THYAO", headers=DEV).status_code == 200


def test_watchlist_validation(mocked: respx.MockRouter, fake_provider: FakePriceProvider) -> None:
    with _client(fake_provider, watchlist_max_items=1) as c:
        assert c.get("/api/v1/watchlist").status_code == 422  # header required
        assert c.get("/api/v1/watchlist", headers={"X-Device-Id": "x"}).status_code == 422
        nope = c.post("/api/v1/watchlist", json={"symbol": "NASDAQ:NOPE"}, headers=DEV)
        assert nope.status_code == 404
        assert nope.json()["error"]["code"] == "SYMBOL_NOT_FOUND"
        bad = c.post("/api/v1/watchlist", json={"symbol": "THYAO"}, headers=DEV)
        assert bad.json()["error"]["code"] == "INVALID_SYMBOL"
        extra = c.post("/api/v1/watchlist", json={"symbol": "BIST:THYAO", "x": 1}, headers=DEV)
        assert extra.status_code == 422
        assert (
            c.post("/api/v1/watchlist", json={"symbol": "BIST:THYAO"}, headers=DEV).status_code
            == 200
        )
        full = c.post("/api/v1/watchlist", json={"symbol": "NASDAQ:AAPL"}, headers=DEV)
        assert full.status_code == 422
        assert full.json()["error"]["message"] == "Watchlist is full (1 items)"
        assert c.get("/api/v1/watchlist", headers=DEV).json()["max_items"] == 1
