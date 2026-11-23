"""Positions, profit/loss, totals and alert badges."""

from collections.abc import Iterator
from datetime import date, datetime
from typing import Any

import httpx
import pandas as pd
import pytest
import respx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.disclaimer import get_disclaimer
from app.core.errors import ProviderUnavailableError
from app.main import create_app
from app.news.repository import SentimentUpdate
from app.news.types import RawNewsItem
from app.providers.registry import ProviderRegistry
from app.providers.tcmb import RATES_URL
from app.radar.rules import TechnicalEvent, TechnicalView
from app.schemas.radar import RadarTrigger
from tests.conftest import FakePriceProvider, test_settings
from tests.integration.conftest import MutableClock
from tests.integration.test_radar_api import RadarProvider

DEV = {"X-Device-Id": "device-folio-0001"}
OTHER = {"X-Device-Id": "device-folio-0002"}
URL = "/api/v1/portfolio"
NOW = datetime.fromisoformat("2026-11-20T10:00:00+00:00")


@pytest.fixture
def clock() -> MutableClock:
    return MutableClock(NOW)


@pytest.fixture
def provider() -> RadarProvider:
    return RadarProvider()  # every price is 100


@pytest.fixture
def client(
    mocked: respx.MockRouter, provider: RadarProvider, clock: MutableClock
) -> Iterator[TestClient]:
    app = create_app(
        test_settings(portfolio_max_items=3),
        registry=ProviderRegistry([provider]),
        llm=None,
        clock=clock,
    )
    with TestClient(app) as c:
        yield c


def put(
    client: TestClient, symbol: str, quantity: object = 10, cost: object = 80, **extra: object
) -> Any:
    body = {"quantity": quantity, "average_cost": cost, **extra}
    return client.put(f"{URL}/{symbol}", json=body, headers=DEV)


def get(client: TestClient, headers: dict[str, str] = DEV) -> Any:
    return client.get(URL, headers=headers).json()


def test_empty_portfolio(client: TestClient) -> None:
    assert get(client) == {
        "positions": [],
        "totals": [],
        "combined": [],
        "fx": None,
        "unconverted": 0,
        "unpriced": 0,
        "max_items": 3,
        "disclaimer": get_disclaimer(),
    }


def test_profit_and_loss_per_currency(client: TestClient) -> None:
    assert put(client, "bist:thyao", 10, 80).status_code == 200
    put(client, "BIST:GARAN", 2.5, 120.5)
    body = put(client, "NASDAQ:AAPL", 1, 50).json()
    by_symbol = {p["symbol"]: p for p in body["positions"]}
    thyao = by_symbol["BIST:THYAO"]
    assert (thyao["cost"], thyao["value"], thyao["pnl"]) == (800, 1000, 200)
    assert thyao["pnl_ratio"] == 0.25
    assert (thyao["currency"], thyao["quote"]["last_price"]) == ("TRY", 100)
    assert thyao["quote_error"] is None
    assert (thyao["new_radar"], thyao["negative_kap"], thyao["alerts_until"]) == (None, None, None)
    garan = by_symbol["BIST:GARAN"]
    assert (garan["cost"], garan["value"], garan["pnl"]) == (301.25, 250, -51.25)
    assert garan["pnl_ratio"] == -0.170124
    assert body["totals"] == [
        {
            "currency": "TRY",
            "positions": 2,
            "cost": 1101.25,
            "value": 1250,
            "pnl": 148.75,
            "pnl_ratio": 0.135074,
        },
        {
            "currency": "USD",
            "positions": 1,
            "cost": 50,
            "value": 100,
            "pnl": 50,
            "pnl_ratio": 1.0,
        },
    ]
    assert get(client, OTHER)["positions"] == []  # per device


def test_combined_balance(
    client: TestClient, mocked: respx.MockRouter, clock: MutableClock
) -> None:
    put(client, "BIST:THYAO", 10, 80)
    body = put(client, "NASDAQ:AAPL", 2, 50).json()
    assert body["fx"] == {
        "pair": "USD/TRY",
        "rate": 50.4028,
        "date": "2026-11-20",
        "source": "TCMB",
    }
    in_try, in_usd = body["combined"]
    assert in_try == {
        "currency": "TRY",
        "positions": 2,
        "cost": 5840.28,
        "value": 11080.56,
        "pnl": 5240.28,
        "pnl_ratio": 0.897265,
    }
    assert (in_usd["currency"], in_usd["value"]) == ("USD", 219.84)
    assert in_usd["pnl_ratio"] == in_try["pnl_ratio"]
    assert body["unconverted"] == 0
    assert [t["currency"] for t in body["totals"]] == ["TRY", "USD"]
    get(client)
    assert mocked.get(RATES_URL).call_count == 1  # cached
    # The last rate is kept (with its date) while TCMB is down, but not for ever.
    mocked.get(RATES_URL).mock(return_value=httpx.Response(503))
    clock.advance(days=1)
    assert get(client)["fx"]["date"] == "2026-11-20"
    clock.advance(days=7)
    assert (get(client)["fx"], get(client)["combined"]) == (None, [])


@pytest.mark.parametrize(
    "response", [httpx.Response(503), httpx.Response(404), httpx.Response(200, text="<html/>")]
)
def test_portfolio_works_without_a_rate(
    client: TestClient, mocked: respx.MockRouter, response: httpx.Response
) -> None:
    mocked.get(RATES_URL).mock(return_value=response)
    put(client, "NASDAQ:AAPL", 2, 50)
    body = get(client)
    assert (body["fx"], body["combined"]) == (None, [])
    assert body["totals"][0]["value"] == 200


def test_fund_without_a_price(client: TestClient, mocked: respx.MockRouter) -> None:
    put(client, "BIST:THYAO", 10, 80)
    portal = client.portal
    assert portal is not None

    async def add() -> None:
        await _state(client).portfolio_service._repo.put(
            DEV["X-Device-Id"], "TEFAS:AFT", quantity=1, average_cost=2, at=NOW
        )

    portal.call(add)
    r = client.get(URL, headers=DEV)
    assert r.status_code == 200
    fund = next(p for p in r.json()["positions"] if p["symbol"] == "TEFAS:AFT")
    assert (fund["currency"], fund["value"]) == ("TRY", None)
    assert r.json()["unpriced"] == 1


def test_update_and_remove(client: TestClient, clock: MutableClock) -> None:
    put(client, "BIST:THYAO", 10, 80)
    clock.advance(minutes=5)
    put(client, "BIST:GARAN", 1, 1)
    clock.advance(minutes=5)
    body = put(client, "BIST:THYAO", 4, 100).json()
    assert [p["symbol"] for p in body["positions"]] == ["BIST:GARAN", "BIST:THYAO"]
    thyao = body["positions"][1]
    assert (thyao["quantity"], thyao["average_cost"], thyao["pnl"]) == (4, 100, 0)
    assert thyao["updated_at"] == "2026-11-20T10:10:00Z"
    after = client.delete(f"{URL}/BIST:THYAO", headers=DEV).json()
    assert [p["symbol"] for p in after["positions"]] == ["BIST:GARAN"]
    assert client.delete(f"{URL}/BIST:THYAO", headers=DEV).status_code == 200


def test_validation(client: TestClient) -> None:
    assert client.get(URL).status_code == 422  # header required
    for quantity, cost in ((0, 1), (-1, 1), (1, 0), (1, -5), ("x", 1), (1, None), (1e13, 1)):
        assert put(client, "BIST:THYAO", quantity, cost).status_code == 422, (quantity, cost)
    for raw in ('{"quantity": NaN, "average_cost": 1}', '{"quantity": 1e999, "average_cost": 1}'):
        r = client.put(f"{URL}/BIST:THYAO", content=raw, headers=DEV)
        assert r.status_code == 422
    assert put(client, "BIST:THYAO", extra=1).status_code == 422
    assert put(client, "THYAO").json()["error"]["code"] == "INVALID_SYMBOL"
    nope = put(client, "NASDAQ:NOPE")
    assert (nope.status_code, nope.json()["error"]["code"]) == (404, "SYMBOL_NOT_FOUND")
    for symbol in ("BIST:THYAO", "BIST:GARAN", "NASDAQ:AAPL"):
        assert put(client, symbol).status_code == 200
    full = put(client, "BIST:AKBNK")
    assert full.status_code == 422
    assert full.json()["error"]["details"] == {"max_items": 3, "list": "portfolio"}
    assert put(client, "BIST:THYAO", 99).status_code == 200  # updating still works


def test_unpriced_position_stays_out_of_the_totals(
    client: TestClient, provider: RadarProvider, clock: MutableClock
) -> None:
    put(client, "BIST:THYAO", 10, 80)
    put(client, "BIST:GARAN", 10, 80)
    _state(client).price_service._cache.clear()
    provider.errors["BIST:GARAN"] = ProviderUnavailableError("down")
    body = get(client)
    garan = next(p for p in body["positions"] if p["symbol"] == "BIST:GARAN")
    assert garan["quote_error"] == "PROVIDER_UNAVAILABLE"
    assert (garan["value"], garan["pnl"], garan["pnl_ratio"]) == (None, None, None)
    assert (garan["cost"], garan["currency"]) == (800, "TRY")
    assert body["unpriced"] == 1
    assert body["totals"][0]["cost"] == 800


def _state(client: TestClient) -> Any:
    assert isinstance(client.app, FastAPI)
    return client.app.state


def _disclosure(
    client: TestClient,
    number: int,
    *,
    at: datetime,
    label: str = "bearish",
    kind: str = "kap_disclosure",
    material: bool = True,
    others: tuple[str, ...] = (),
) -> None:
    repo = _state(client).news_repository
    item = RawNewsItem(
        kind=kind,  # type: ignore[arg-type]
        source="kap",
        source_name="KAP",
        region="TR",
        language="tr",
        title=f"Bildirim {number}",
        url=f"https://www.kap.org.tr/tr/Bildirim/{number}",
        published_at=at,
        fetched_at=at,
        external_id=str(number),
        importance="medium",
        symbols=dict.fromkeys(("BIST:THYAO", *others), "source"),
    )
    score = SentimentUpdate(
        news_id=f"kap-{number}",
        label=label,
        score=-0.3 if label == "bearish" else 0.3,
        confidence=0.8,
        material=material,
        reason=None,
        model="test",
        prompt_version="test",
        scored_at=at,
    )
    assert client.portal is not None
    client.portal.call(repo.save, [item])
    client.portal.call(repo.save_sentiment, [score])


def test_negative_kap_badge(client: TestClient, clock: MutableClock) -> None:
    _disclosure(client, 1, at=clock.now)
    clock.advance(minutes=1)
    put(client, "BIST:THYAO")
    assert get(client)["positions"][0]["negative_kap"] is None  # older than the position
    clock.advance(minutes=1)
    _disclosure(client, 2, at=clock.now, label="bullish")
    _disclosure(client, 3, at=clock.now, material=False)
    assert get(client)["positions"][0]["negative_kap"] is None
    _disclosure(client, 4, at=clock.now)
    clock.advance(minutes=1)
    _disclosure(client, 5, at=clock.now)
    position = get(client)["positions"][0]
    assert position["negative_kap"]["id"] == "kap-5"
    assert position["negative_kap"]["count"] == 2

    def seen(symbol: str = "BIST:THYAO", until: object = position["alerts_until"]) -> int:
        r = client.post(f"{URL}/{symbol}/alerts-seen", json={"until": until}, headers=DEV)
        return r.status_code

    assert seen(until="2026-11-20T10:00:00") == 422  # no offset
    clock.advance(minutes=1)
    _disclosure(client, 6, at=clock.now)  # arrives while the badge is being opened
    assert seen() == 204
    again = get(client)["positions"][0]
    assert again["negative_kap"]["id"] == "kap-6"
    assert again["negative_kap"]["count"] == 1
    assert seen(until="2099-01-01T00:00:00Z") == 204  # capped at the current time
    assert get(client)["positions"][0]["negative_kap"] is None
    clock.advance(minutes=1)
    _disclosure(client, 7, at=clock.now)
    assert get(client)["positions"][0]["negative_kap"]["id"] == "kap-7"
    clock.advance(days=8)
    assert get(client)["positions"][0]["negative_kap"] is None  # after a week
    assert seen("BIST:GARAN") == 204  # not held: nothing to do


def test_radar_badge(
    client: TestClient, clock: MutableClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    put(client, "BIST:THYAO")
    cross = TechnicalEvent(RadarTrigger.MACD_CROSS, "bearish", date(2026, 11, 20))

    def fake(bars: pd.DataFrame, *, now: datetime) -> TechnicalView:
        events = (cross,) if bars.attrs["symbol"] == "BIST:THYAO" else ()
        return TechnicalView(-0.5, events, NOW)

    monkeypatch.setattr("app.radar.scanner.technical_view", fake)
    scanner = _state(client).radar_scanner
    assert client.portal is not None
    client.portal.call(scanner.run)
    position = get(client)["positions"][0]
    assert position["new_radar"]["direction"] == "bearish"
    assert position["new_radar"]["triggers"] == ["macd_cross"]
    until = position["alerts_until"]
    client.post(f"{URL}/BIST:THYAO/alerts-seen", json={"until": until}, headers=DEV)
    assert get(client)["positions"][0]["new_radar"] is None
    clock.advance(minutes=15)
    client.portal.call(scanner.run)
    assert get(client)["positions"][0]["new_radar"] is None  # same signal: not announced again
    clock.advance(minutes=15)
    _disclosure(client, 9, at=clock.now)  # now it agrees with the news: high priority
    client.portal.call(scanner.run)
    assert get(client)["positions"][0]["new_radar"]["priority"] == "high"


def test_alerts(client: TestClient, clock: MutableClock, monkeypatch: pytest.MonkeyPatch) -> None:
    def alerts(headers: dict[str, str] = DEV) -> Any:
        r = client.get("/api/v1/alerts", headers=headers)
        assert r.status_code == 200, r.text
        assert r.json()["disclaimer"] == get_disclaimer()
        return r.json()["items"]

    assert client.get("/api/v1/alerts").status_code == 422
    assert alerts() == []
    _disclosure(client, 1, at=clock.now)
    clock.advance(minutes=1)
    client.post("/api/v1/watchlist", json={"symbol": "BIST:THYAO"}, headers=DEV)
    clock.advance(minutes=1)
    put(client, "BIST:GARAN")
    put(client, "BIST:THYAO")
    assert alerts() == []  # published before the asset was followed
    _disclosure(client, 2, at=clock.now, label="bullish")
    _disclosure(client, 3, at=clock.now, material=False)
    _disclosure(client, 4, at=clock.now, others=("BIST:AKBNK", "BIST:ISCTR"))
    _disclosure(client, 5, at=clock.now, kind="news")
    _disclosure(client, 6, at=clock.now)
    (kap,) = alerts()
    assert (kap["id"], kap["kind"], kap["title"]) == (
        "kap-6-BIST:THYAO",
        "negative_kap",
        "Bildirim 6",
    )
    assert (kap["in_watchlist"], kap["in_portfolio"]) == (True, True)

    cross = TechnicalEvent(RadarTrigger.MACD_CROSS, "bearish", date(2026, 11, 20))

    def fake(bars: pd.DataFrame, *, now: datetime) -> TechnicalView:
        followed = bars.attrs["symbol"] in ("BIST:THYAO", "BIST:GARAN")
        return TechnicalView(-0.5, (cross,) if followed else (), NOW)

    monkeypatch.setattr("app.radar.scanner.technical_view", fake)
    clock.advance(minutes=1)
    assert client.portal is not None
    scanner = _state(client).radar_scanner
    client.portal.call(scanner.run)
    radar, second = alerts()
    assert (radar["kind"], radar["symbol"], radar["direction"]) == (
        "radar",
        "BIST:THYAO",  # GARAN only has a low-priority chart signal
        "bearish",
    )
    assert radar["triggers"] == ["technical_strength", "macd_cross", "kap"]
    assert (radar["title"], second["id"]) == (None, kap["id"])
    clock.advance(minutes=15)
    client.portal.call(scanner.run)
    assert [a["id"] for a in alerts()] == [radar["id"], kap["id"]]  # ids are stable
    assert alerts(OTHER) == []
    clock.advance(hours=24)
    assert alerts() == []


def test_portfolio_symbols_are_refreshed_and_tracked(client: TestClient) -> None:
    put(client, "BIST:THYAO")
    state = _state(client)
    assert client.portal is not None
    assert client.portal.call(state.watchlist_refresher.run) == 1
    state.news_service._tracked.clear()
    assert "BIST:THYAO" in client.portal.call(state.news_service.tracked)


def test_cors_allows_put(client: TestClient) -> None:
    r = client.options(
        f"{URL}/BIST:THYAO",
        headers={
            "Origin": "http://localhost:8081",
            "Access-Control-Request-Method": "PUT",
            "Access-Control-Request-Headers": "x-device-id,content-type",
        },
    )
    assert r.status_code == 200
    assert "PUT" in r.headers["access-control-allow-methods"]


def test_background_scans_avoid_metered_providers(provider: RadarProvider) -> None:
    from app.domain.symbols import parse_symbol
    from app.schemas.common import Interval

    class Licensed(FakePriceProvider):
        name = "licensed"
        metered = True

    licensed = Licensed(provider.data)
    registry = ProviderRegistry([licensed, provider])
    symbol = parse_symbol("NASDAQ:AAPL")
    assert registry.price_provider_for(symbol, Interval.D1, bulk=True) is provider
    assert registry.price_provider_for(symbol, Interval.D1).name == "licensed>fake"
    only = ProviderRegistry([licensed])
    assert only.price_provider_for(symbol, Interval.D1, bulk=True) is licensed
