"""Buy/sell/dividend log next to the positions it changes."""

from collections.abc import Iterator
from datetime import datetime
from typing import Any

import pytest
import respx
from fastapi.testclient import TestClient

from app.core.disclaimer import get_disclaimer
from app.main import create_app
from app.providers.registry import ProviderRegistry
from tests.conftest import test_settings
from tests.integration.conftest import MutableClock
from tests.integration.test_radar_api import RadarProvider

DEV = {"X-Device-Id": "device-ledger-0001"}
OTHER = {"X-Device-Id": "device-ledger-0002"}
URL = "/api/v1/portfolio"
LOG = f"{URL}/transactions"
THYAO, AAPL = "BIST:THYAO", "NASDAQ:AAPL"
NOW = datetime.fromisoformat("2026-11-20T22:00:00+00:00")  # already the 21st in Istanbul


@pytest.fixture
def client(mocked: respx.MockRouter) -> Iterator[TestClient]:
    app = create_app(
        test_settings(portfolio_max_items=2),
        registry=ProviderRegistry([RadarProvider()]),  # every price is 100
        llm=None,
        clock=MutableClock(NOW),
    )
    with TestClient(app) as c:
        yield c


def post(client: TestClient, kind: str, symbol: str = THYAO, **fields: Any) -> Any:
    return client.post(LOG, json={"symbol": symbol, "kind": kind, **fields}, headers=DEV)


def buy(client: TestClient, quantity: float, price: float, **fields: Any) -> Any:
    r = post(client, "buy", quantity=quantity, price=price, **fields)
    assert r.status_code == 200, r.text
    return r.json()


def sell(client: TestClient, quantity: float, price: float, **fields: Any) -> Any:
    r = post(client, "sell", quantity=quantity, price=price, **fields)
    assert r.status_code == 200, r.text
    return r.json()


def positions(client: TestClient) -> dict[str, tuple[float, float]]:
    body = client.get(URL, headers=DEV).json()
    return {p["symbol"]: (p["quantity"], p["average_cost"]) for p in body["positions"]}


def rejected(r: Any) -> str:
    assert (r.status_code, r.json()["error"]["code"]) == (422, "VALIDATION_ERROR"), r.text
    reason: str = r.json()["error"]["details"]["reason"]
    return reason


def test_buy_sell_and_dividend(client: TestClient) -> None:
    buy(client, 100, 80, executed_on="2026-11-02")
    buy(client, 100, 90, executed_on="2026-11-03")
    assert positions(client) == {THYAO: (200, 85)}

    body = sell(client, 50, 100, executed_on="2026-11-10")
    sold = body["transactions"][0]
    assert (sold["kind"], sold["realized_pnl"], sold["amount"]) == ("sell", 750, 5000)
    assert sold["realized_pnl_ratio"] == pytest.approx(100 / 85 - 1, abs=1e-6)
    assert (sold["quantity_after"], sold["average_cost_after"]) == (150, 85)
    assert positions(client) == {THYAO: (150, 85)}

    body = post(client, "dividend", amount=120.5).json()
    assert body["transactions"][0]["executed_on"] == "2026-11-21"  # today in Istanbul
    assert positions(client) == {THYAO: (150, 85)}
    assert body["totals"] == [{"currency": "TRY", "realized_pnl": 750, "dividends": 120.5}]
    assert body["count"] == 4
    assert body["disclaimer"] == get_disclaimer()


def test_the_log_survives_a_full_sale(client: TestClient) -> None:
    buy(client, 10, 80)
    body = sell(client, 10, 70)
    assert positions(client) == {}
    assert body["transactions"][0]["quantity_after"] == 0
    assert body["totals"][0]["realized_pnl"] == -100
    # Bought again: the cost starts anew. A dividend of the time in between is still accepted.
    assert post(client, "dividend", amount=5).status_code == 200
    buy(client, 4, 60)
    assert positions(client) == {THYAO: (4, 60)}
    assert client.get(LOG, headers=DEV).json()["totals"] == [
        {"currency": "TRY", "realized_pnl": -100, "dividends": 5}
    ]


def test_direct_edits_stay_possible(client: TestClient) -> None:
    """PUT is not logged; the next entry starts from the edited position."""
    put = {"quantity": 40, "average_cost": 50}
    r = client.put(f"{URL}/{THYAO}", json=put, headers=DEV)
    assert r.status_code == 200
    assert client.get(LOG, headers=DEV).json()["transactions"] == []
    assert sell(client, 10, 60)["totals"][0]["realized_pnl"] == 100
    assert positions(client) == {THYAO: (30, 50)}


def test_rejected_entries_change_nothing(client: TestClient) -> None:
    assert rejected(post(client, "sell", quantity=1, price=1)) == "insufficient_quantity"
    assert rejected(post(client, "dividend", amount=1)) == "no_position"
    buy(client, 10, 80, executed_on="2026-11-10")
    r = post(client, "sell", quantity=11, price=1)
    assert rejected(r) == "insufficient_quantity"
    assert r.json()["error"]["details"]["available"] == 10
    early = post(client, "buy", quantity=1, price=1, executed_on="2026-11-09")
    assert rejected(early) == "out_of_order"
    late = post(client, "buy", quantity=1, price=1, executed_on="2026-11-22")
    assert rejected(late) == "future_date"
    assert positions(client) == {THYAO: (10, 80)}
    assert client.get(LOG, headers=DEV).json()["count"] == 1


@pytest.mark.parametrize(
    "body",
    [
        {"kind": "buy", "quantity": 1},
        {"kind": "buy", "quantity": 1, "price": 1, "amount": 1},
        {"kind": "buy", "quantity": 0, "price": 1},
        {"kind": "sell", "quantity": -1, "price": 1},
        {"kind": "dividend", "quantity": 1, "price": 1},
        {"kind": "dividend"},
        {"kind": "split", "quantity": 1, "price": 1},
        {"kind": "buy", "quantity": 1, "price": 1, "fee": 1},
        {"kind": "buy", "quantity": 1, "price": 1, "executed_on": "0001-01-01"},
    ],
)
def test_invalid_bodies(client: TestClient, body: dict[str, Any]) -> None:
    r = client.post(LOG, json={"symbol": THYAO, **body}, headers=DEV)
    assert (r.status_code, r.json()["error"]["code"]) == (422, "VALIDATION_ERROR")


def test_a_buy_is_checked_like_a_new_position(client: TestClient) -> None:
    r = post(client, "buy", "BIST:NOPE", quantity=1, price=1)
    assert (r.status_code, r.json()["error"]["code"]) == (404, "SYMBOL_NOT_FOUND")
    r = post(client, "buy", "nonsense!", quantity=1, price=1)
    assert (r.status_code, r.json()["error"]["code"]) == (422, "INVALID_SYMBOL")
    for symbol in (THYAO, AAPL):
        assert post(client, "buy", symbol, quantity=1, price=1).status_code == 200
    r = post(client, "buy", "BIST:GARAN", quantity=1, price=1)
    assert r.json()["error"]["details"] == {"max_items": 2, "list": "portfolio"}
    assert post(client, "buy", THYAO, quantity=1, price=1).status_code == 200


def test_undo_restores_the_position(client: TestClient) -> None:
    buy(client, 10, 80)
    buy(client, 10, 90)
    body = sell(client, 20, 100)
    newest, second, first = body["transactions"]
    assert [t["removable"] for t in body["transactions"]] == [True, False, False]
    r = client.delete(f"{LOG}/{first['id']}", headers=DEV)
    assert rejected(r) == "not_latest"

    for entry, expected in (
        (newest, {THYAO: (20, 85)}),
        (second, {THYAO: (10, 80)}),
        (first, {}),
    ):
        r = client.delete(f"{LOG}/{entry['id']}", headers=DEV)
        assert r.status_code == 200, r.text
        assert positions(client) == expected
    assert r.json()["transactions"] == []


def test_undo_never_overwrites_an_edit(client: TestClient) -> None:
    entry = buy(client, 10, 80)["transactions"][0]
    put = {"quantity": 12, "average_cost": 80}
    client.put(f"{URL}/{THYAO}", json=put, headers=DEV)
    log = client.get(LOG, params={"symbol": THYAO}, headers=DEV).json()
    assert log["transactions"][0]["removable"] is False
    r = client.delete(f"{LOG}/{entry['id']}", headers=DEV)
    assert rejected(r) == "position_changed"
    assert positions(client) == {THYAO: (12, 80)}


def test_a_dividend_can_always_be_removed(client: TestClient) -> None:
    buy(client, 10, 80)
    dividend = post(client, "dividend", amount=5).json()["transactions"][0]
    buy(client, 10, 90)
    r = client.delete(f"{LOG}/{dividend['id']}", headers=DEV)
    assert r.json()["totals"] == [{"currency": "TRY", "realized_pnl": 0, "dividends": 0}]
    assert positions(client) == {THYAO: (20, 85)}


def test_devices_and_assets_are_separate(client: TestClient) -> None:
    entry = buy(client, 10, 80)["transactions"][0]
    post(client, "buy", AAPL, quantity=1, price=50)
    post(client, "sell", AAPL, quantity=1, price=70)
    assert client.get(LOG, headers=OTHER).json()["transactions"] == []
    r = client.delete(f"{LOG}/{entry['id']}", headers=OTHER)
    assert (r.status_code, r.json()["error"]["code"]) == (404, "NOT_FOUND")

    log = client.get(LOG, headers=DEV).json()
    assert (log["symbol"], log["count"]) == (None, 3)
    assert {t["currency"]: t["realized_pnl"] for t in log["totals"]} == {"TRY": 0, "USD": 20}
    only = client.get(LOG, params={"symbol": "nasdaq:aapl", "limit": 1}, headers=DEV).json()
    assert (only["symbol"], only["count"], len(only["transactions"])) == (AAPL, 2, 1)


def test_newest_date_first(client: TestClient) -> None:
    buy(client, 10, 80, executed_on="2026-11-10")
    post(client, "dividend", amount=5, executed_on="2026-11-01")
    log = client.get(LOG, headers=DEV).json()
    assert [t["kind"] for t in log["transactions"]] == ["buy", "dividend"]


def test_device_id_is_required(client: TestClient) -> None:
    assert client.get(LOG).status_code == 422
    assert client.delete(f"{LOG}/1").status_code == 422


def test_performance_periods(client: TestClient) -> None:
    empty = client.get(f"{URL}/performance", headers=DEV).json()
    assert (empty["books"], empty["unpriced"]) == ([], 0)
    assert empty["disclaimer"] == get_disclaimer()

    buy(client, 10, 80, executed_on="2026-11-02")  # every close is 100
    body = client.get(f"{URL}/performance", headers=DEV).json()
    try_book = next(b for b in body["books"] if b["currency"] == "TRY")
    by = {p["period"]: p for p in try_book["periods"]}
    assert (by["total"]["value"], by["total"]["pnl"]) == (1000, 200)
    assert by["total"]["pnl_ratio"] == pytest.approx(0.25)
    assert (by["day"]["pnl"], by["week"]["pnl"]) == (0, 0)  # flat prices, bought earlier
    assert (by["month"]["base"], by["month"]["pnl"], by["month"]["entered"]) == (800, 200, 1)
    assert client.get(f"{URL}/performance", headers=OTHER).json()["books"] == []
