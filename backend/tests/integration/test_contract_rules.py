"""Contract-wide rules: mandatory disclaimer, hostile input never reaches a 5xx."""

import base64
from typing import Any

import pytest
import respx
from fastapi.testclient import TestClient

from app.core.disclaimer import get_disclaimer

# A response that carries any of these fields shows model output to the user.
ANALYTICAL_FIELDS = {
    "dominant_scenario",
    "scenarios",
    "sentiment",
    "sentiment_summary",
    "technical_status",
    "setups",
    "new_radar",
    "triggers",
    "pe",
    "bullets",
    "triggered_value",
    "risk",
    "bist100",
    "intraday",
    "hit_rate",
    "realized_pnl",
    "trend",
    "direction",  # breaking developments, alerts
}


def _fields(schema: Any, components: dict[str, Any], seen: set[str]) -> set[str]:
    found: set[str] = set()
    if isinstance(schema, dict):
        ref = schema.get("$ref", "")
        if ref and ref not in seen:
            seen.add(ref)
            found |= _fields(components[ref.rsplit("/", 1)[-1]], components, seen)
        found |= set(schema.get("properties", {}))
        for value in schema.values():
            found |= _fields(value, components, seen)
    elif isinstance(schema, list):
        for value in schema:
            found |= _fields(value, components, seen)
    return found


def test_every_analytical_response_has_a_required_disclaimer(client: TestClient) -> None:
    spec = client.get("/openapi.json").json()
    components = spec["components"]["schemas"]
    checked = []
    for path, operations in spec["paths"].items():
        for method, operation in operations.items():
            if "200" not in operation["responses"]:
                continue  # 204: no body
            schema = operation["responses"]["200"]["content"]["application/json"]["schema"]
            if _fields(schema, components, set()) & ANALYTICAL_FIELDS:
                checked.append((method, path))
                model = components[schema["$ref"].rsplit("/", 1)[-1]]
                assert "disclaimer" in model["required"], (method, path)
    # prices, analysis, fundamentals, fund profile and benchmark, radar and its audit, alerts,
    # digest, directory, rates, four news (feed, asset, breaking, watchlist summary), three each
    # of watchlist, portfolio, transactions and price alerts
    assert len(checked) >= 27


@pytest.mark.parametrize(
    "url",
    [
        "/api/v1/news/feed",
        "/api/v1/assets/BIST:THYAO/news",
        "/api/v1/watchlist",
        "/api/v1/portfolio",
        "/api/v1/radar",
        "/api/v1/radar/performance",
        "/api/v1/portfolio/transactions",
        "/api/v1/portfolio/performance",
        "/api/v1/news/portfolio",
        "/api/v1/assets/BIST:THYAO/prices?range=1mo",
        "/api/v1/alerts",
        "/api/v1/price-alerts",
        "/api/v1/digest",
        "/api/v1/assets/BIST:THYAO/fundamentals",
        "/api/v1/assets/TEFAS:AFT/fund-profile",
    ],
)
def test_disclaimer_is_served(mocked: respx.MockRouter, client: TestClient, url: str) -> None:
    r = client.get(url, headers={"X-Device-Id": "device-rules-01"})
    assert r.json()["disclaimer"] == get_disclaimer()


def _cursor(raw: str) -> str:
    return base64.urlsafe_b64encode(raw.encode()).decode()


@pytest.mark.parametrize(
    "path",
    [
        "/news/feed?since=2026-11-20T00:00:00",  # no offset
        "/news/feed?since=0001-01-01T00:00:00%2B14:00",  # overflows in UTC
        "/news/feed?since=9999-12-31T23:59:59-14:00",
        f"/news/feed?cursor={_cursor('0001-01-01T00:00:00+14:00|x')}",
        f"/news/feed?cursor={_cursor('2026-11-20T00:00:00|x')}",
        "/news/feed?cursor=%00",
        "/assets/BIST:THYAO%0A.IS/prices",  # newline survives suffix stripping
        "/assets/BIST:..-/prices",
        "/assets/BIST:THYAO'--/prices",
        "/assets/TEFAS:ABCD/prices",
        "/assets/search?q=" + "x" * 65,
        "/assets/BIST:THYAO/indicators?set=" + "sma2," * 200 + "x",
    ],
)
def test_hostile_input_is_a_422(client: TestClient, path: str) -> None:
    r = client.get(f"/api/v1{path}")
    assert r.status_code == 422, r.text
    assert r.json()["error"]["code"] in {"VALIDATION_ERROR", "INVALID_SYMBOL"}
