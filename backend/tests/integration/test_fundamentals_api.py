"""P/E, P/B and market value of BIST companies: page, fallback and failures."""

import json
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from app.core.disclaimer import FORBIDDEN_PHRASES_TR, get_disclaimer
from app.main import create_app
from app.providers.isyatirim import PAGE_URL
from app.providers.registry import ProviderRegistry
from app.providers.yfinance_fundamentals import YFinanceFundamentals
from tests.conftest import test_settings
from tests.integration.conftest import MutableClock, isyatirim_page
from tests.integration.test_radar_api import RadarProvider

YAHOO: dict[str, dict[str, Any]] = {
    "GARAN.IS": {
        "currency": "TRY",
        "financialCurrency": "TRY",
        "marketCap": 605_640_000_000,
        "trailingPE": 5.04,
        "priceToBook": 1.17,
        "previousClose": 144.2,
    },
    "THYAO.IS": {
        "currency": "TRY",
        "financialCurrency": "USD",
        "marketCap": 454_020_000_000,
        "priceToBook": 19.12,
        "previousClose": 329.0,
    },
}


@pytest.fixture
def yahoo(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    calls: list[str] = []

    def load(ticker: str) -> dict[str, Any]:
        calls.append(ticker)
        if ticker == "DOWN.IS":
            raise RuntimeError("connection reset")
        return YAHOO.get(ticker, {})

    monkeypatch.setattr(YFinanceFundamentals, "_load", staticmethod(load))
    return calls


@pytest.fixture
def clock() -> MutableClock:
    return MutableClock()


@pytest.fixture
def client(mocked: respx.MockRouter, yahoo: list[str], clock: MutableClock) -> Iterator[TestClient]:
    app = create_app(
        test_settings(), registry=ProviderRegistry([RadarProvider()]), llm=None, clock=clock
    )
    with TestClient(app) as c:
        yield c


def get(client: TestClient, symbol: str) -> Any:
    return client.get(f"/api/v1/assets/{symbol}/fundamentals")


def test_figures_of_a_company(
    client: TestClient, mocked: respx.MockRouter, yahoo: list[str]
) -> None:
    body = get(client, "bist:thyao").json()
    assert body == {
        "symbol": "BIST:THYAO",
        "currency": "TRY",
        "price": 329.0,
        "market_cap": 454_020_000_000.0,
        "pe": 3.1,
        "pb": 0.4,
        "not_meaningful": [],
        "period": "2026-09",
        "sector": "Havayolları ve Hizm.",
        "source": "İş Yatırım",
        "fetched_at": "2026-11-22T12:00:00Z",
        "disclaimer": get_disclaimer(),
    }
    sasa = get(client, "BIST:SASA").json()
    assert (sasa["pe"], sasa["pb"], sasa["not_meaningful"]) == (None, 0.4, ["pe"])
    # One download serves every company.
    assert mocked.get(PAGE_URL).call_count == 1
    assert yahoo == []
    text = json.dumps(body | {"disclaimer": ""}, ensure_ascii=False).lower()
    assert not any(p in text for p in (*FORBIDDEN_PHRASES_TR, "ucuz", "pahalı", "hedef"))


def test_only_bist(client: TestClient, yahoo: list[str]) -> None:
    for symbol in ("NASDAQ:AAPL", "NYSE:KO", "TEFAS:AFT"):
        r = get(client, symbol)
        assert (r.status_code, r.json()["error"]["code"]) == (422, "MARKET_NOT_SUPPORTED")
    assert get(client, "THYAO").json()["error"]["code"] == "INVALID_SYMBOL"
    assert yahoo == []


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(503),
        httpx.Response(403),
        httpx.Response(200, text="<html>Bakım çalışması</html>"),
        httpx.ConnectError("no route"),
        httpx.DecodingError("bad gzip"),
    ],
)
def test_yahoo_answers_when_the_page_is_unavailable(
    client: TestClient, mocked: respx.MockRouter, response: httpx.Response | Exception
) -> None:
    if isinstance(response, Exception):
        mocked.get(PAGE_URL).mock(side_effect=response)
    else:
        mocked.get(PAGE_URL).mock(return_value=response)
    garan = get(client, "BIST:GARAN").json()
    assert (garan["source"], garan["pe"], garan["pb"]) == ("Yahoo Finance", 5.0, 1.2)
    assert garan["period"] is None
    # Reports in USD: Yahoo's ratios mix currencies.
    thyao = get(client, "BIST:THYAO").json()
    assert (thyao["pe"], thyao["pb"], thyao["not_meaningful"]) == (None, None, [])
    assert thyao["market_cap"] == 454_020_000_000
    assert thyao["disclaimer"] == get_disclaimer()


def test_unknown_company_and_total_outage(client: TestClient, mocked: respx.MockRouter) -> None:
    assert get(client, "BIST:NOPE").json()["error"]["code"] == "SYMBOL_NOT_FOUND"
    r = get(client, "BIST:DOWN")
    assert (r.status_code, r.json()["error"]["code"]) == (503, "PROVIDER_UNAVAILABLE")


def test_last_page_is_kept_during_an_outage(
    client: TestClient, mocked: respx.MockRouter, clock: MutableClock
) -> None:
    get(client, "BIST:GARAN")
    mocked.get(PAGE_URL).mock(return_value=httpx.Response(503))
    clock.advance(hours=7)
    body = get(client, "BIST:GARAN").json()
    assert (body["source"], body["fetched_at"]) == ("İş Yatırım", "2026-11-22T12:00:00Z")
    clock.advance(days=3)
    assert get(client, "BIST:GARAN").json()["source"] == "Yahoo Finance"
    mocked.get(PAGE_URL).mock(return_value=httpx.Response(200, text=isyatirim_page()))
    clock.advance(minutes=3)
    assert get(client, "BIST:GARAN").json()["source"] == "İş Yatırım"
