"""Export and restore of watchlist, positions and transaction log."""

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
import respx
from fastapi.testclient import TestClient

from app.main import create_app
from app.providers.registry import ProviderRegistry
from tests.conftest import FakePriceProvider, test_settings
from tests.integration.conftest import MutableClock

DEV = {"X-Device-Id": "device-backup-001"}
NEW = {"X-Device-Id": "device-backup-002"}
URL = "/api/v1/backup"
LOG = "/api/v1/portfolio/transactions"


@pytest.fixture
def clock() -> MutableClock:
    return MutableClock()


@pytest.fixture
def client(
    mocked: respx.MockRouter, fake_provider: FakePriceProvider, clock: MutableClock
) -> Iterator[TestClient]:
    app = create_app(
        test_settings(watchlist_max_items=4, portfolio_max_items=3),
        registry=ProviderRegistry([fake_provider]),
        llm=None,
        clock=clock,
    )
    with TestClient(app) as c:
        yield c


def fill(client: TestClient, clock: MutableClock) -> None:
    for symbol in ("BIST:THYAO", "NASDAQ:AAPL", "BIST:GARAN"):
        clock.advance(minutes=1)
        client.post("/api/v1/watchlist", json={"symbol": symbol}, headers=DEV)
    for symbol, quantity in (("BIST:THYAO", 120.5), ("NASDAQ:AAPL", 0.123456)):
        clock.advance(minutes=1)
        client.put(
            f"/api/v1/portfolio/{symbol}",
            json={"quantity": quantity, "average_cost": 310.2},
            headers=DEV,
        )


def export(client: TestClient, headers: dict[str, str] = DEV) -> Any:
    r = client.get(URL, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def restore(client: TestClient, backup: Any, headers: dict[str, str] = NEW) -> Any:
    return client.post(f"{URL}/restore", json=backup, headers=headers)


def backup(**changes: Any) -> dict[str, Any]:
    return {
        "format": "finance-app-backup",
        "version": 1,
        "exported_at": "2026-11-22T12:00:00Z",
        "watchlist": [],
        "positions": [],
    } | changes


def test_round_trip_to_another_device(client: TestClient, clock: MutableClock) -> None:
    fill(client, clock)
    data = export(client)
    assert data["watchlist"] == ["BIST:GARAN", "NASDAQ:AAPL", "BIST:THYAO"]
    assert data["positions"][0] == {
        "symbol": "NASDAQ:AAPL",
        "quantity": 0.123456,
        "average_cost": 310.2,
    }
    assert "device" not in str(data)
    r = restore(client, data)
    assert r.json() == {
        "watchlist_added": 3,
        "watchlist_kept": 0,
        "positions_added": 2,
        "positions_replaced": 0,
        "transactions_added": 0,
        "transactions_kept": 0,
    }
    copy = export(client, NEW)
    assert {**copy, "exported_at": ""} == {**data, "exported_at": ""}  # same order
    assert len(client.get("/api/v1/watchlist", headers=NEW).json()["items"]) == 3
    assert len(client.get("/api/v1/portfolio", headers=NEW).json()["positions"]) == 2


def test_restore_merges(client: TestClient, clock: MutableClock) -> None:
    fill(client, clock)
    r = restore(
        client,
        backup(
            watchlist=["BIST:THYAO", "bist:asels", "BIST:ASELS"],
            positions=[
                {"symbol": "BIST:THYAO", "quantity": 7, "average_cost": 5},
                {"symbol": "BIST:ASELS", "quantity": 1, "average_cost": 2},
            ],
        ),
        DEV,
    )
    assert r.json() == {
        "watchlist_added": 1,
        "watchlist_kept": 1,
        "positions_added": 1,
        "positions_replaced": 1,
        "transactions_added": 0,
        "transactions_kept": 0,
    }
    data = export(client)
    assert set(data["watchlist"]) == {"BIST:THYAO", "NASDAQ:AAPL", "BIST:GARAN", "BIST:ASELS"}
    quantities = {p["symbol"]: p["quantity"] for p in data["positions"]}
    assert quantities == {"BIST:THYAO": 7, "NASDAQ:AAPL": 0.123456, "BIST:ASELS": 1}


def test_empty_backup(client: TestClient) -> None:
    assert export(client)["watchlist"] == []
    assert restore(client, backup()).json()["watchlist_added"] == 0


def trade(client: TestClient, kind: str, headers: dict[str, str] = DEV, **fields: Any) -> Any:
    body = {"symbol": "BIST:THYAO", "kind": kind, **fields}
    r = client.post(LOG, json=body, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def log(client: TestClient, headers: dict[str, str] = DEV) -> Any:
    body = client.get(LOG, headers=headers).json()
    return body | {"transactions": [t | {"id": 0} for t in body["transactions"]]}


def fill_log(client: TestClient, clock: MutableClock) -> None:
    trade(client, "buy", quantity=100, price=80.1)
    clock.advance(minutes=1)
    trade(client, "buy", quantity=33.333333, price=90.123456)
    clock.advance(minutes=1)
    trade(client, "sell", quantity=50, price=100)
    # The same dividend twice at the same time: two entries, not one.
    trade(client, "dividend", amount=12.5)
    trade(client, "dividend", amount=12.5)


def counts(r: Any) -> tuple[int, int]:
    assert r.status_code == 200, r.text
    return r.json()["transactions_added"], r.json()["transactions_kept"]


def test_log_round_trip(client: TestClient, clock: MutableClock) -> None:
    fill_log(client, clock)
    # Sold completely: in the log only.
    trade(client, "buy", symbol="NASDAQ:AAPL", quantity=3, price=300)
    trade(client, "sell", symbol="NASDAQ:AAPL", quantity=3, price=290)
    data = export(client)
    assert len(data["transactions"]) == 7
    assert "device" not in str(data)
    assert counts(restore(client, data)) == (7, 0)
    assert log(client, NEW) == log(client)  # amounts, results, order and what can be undone
    assert {**export(client, NEW), "exported_at": ""} == {**data, "exported_at": ""}

    # The restored log goes on as the original would.
    latest = client.get(LOG, params={"symbol": "BIST:THYAO"}, headers=NEW).json()
    sale = next(t for t in latest["transactions"] if t["kind"] == "sell")
    assert sale["removable"]
    assert client.delete(f"{LOG}/{sale['id']}", headers=NEW).status_code == 200
    assert export(client, NEW)["positions"][0]["quantity"] == pytest.approx(133.333333)


def test_restoring_twice_adds_nothing(client: TestClient, clock: MutableClock) -> None:
    fill_log(client, clock)
    data = export(client)
    before = log(client)
    assert counts(restore(client, data, DEV)) == (0, 5)  # the device it comes from
    assert log(client) == before
    assert counts(restore(client, data)) == (5, 0)
    assert counts(restore(client, data)) == (0, 5)
    shifted = [
        t | {"symbol": t["symbol"].lower(), "created_at": t["created_at"].replace("Z", "+00:00")}
        for t in data["transactions"]
    ]
    assert counts(restore(client, data | {"transactions": shifted})) == (0, 5)
    assert log(client, NEW) == before


def test_simultaneous_restores_add_once(client: TestClient, clock: MutableClock) -> None:
    fill_log(client, clock)
    data = export(client)
    with ThreadPoolExecutor(4) as pool:
        results = [counts(r) for r in pool.map(lambda _: restore(client, data), range(4))]
    assert sorted(results) == [(0, 5), (0, 5), (0, 5), (5, 0)]
    assert log(client, NEW)["count"] == 5


def test_undone_entry_comes_back_once(client: TestClient, clock: MutableClock) -> None:
    fill_log(client, clock)
    data = export(client)
    entries = client.get(LOG, headers=DEV).json()["transactions"]
    dividend = next(t for t in entries if t["kind"] == "dividend")
    client.delete(f"{LOG}/{dividend['id']}", headers=DEV)
    assert counts(restore(client, data, DEV)) == (1, 4)
    assert log(client)["count"] == 5


def test_old_backup_after_newer_trades(client: TestClient, clock: MutableClock) -> None:
    trade(client, "buy", quantity=100, price=80)
    data = export(client)
    clock.advance(minutes=1)
    trade(client, "buy", NEW, quantity=10, price=90)
    assert counts(restore(client, data)) == (1, 0)
    body = log(client, NEW)
    assert [t["quantity"] for t in body["transactions"]] == [10, 100]  # by time, not by id
    # The position is the one of the file, so the newer trade can no longer be undone.
    assert export(client, NEW)["positions"][0]["quantity"] == 100
    assert [t["removable"] for t in body["transactions"]] == [False, False]


def test_file_without_log(client: TestClient, clock: MutableClock) -> None:
    fill_log(client, clock)
    old = export(client)
    del old["transactions"]
    before = log(client)
    assert counts(restore(client, old, DEV)) == (0, 0)
    assert log(client) == before
    assert counts(restore(client, old)) == (0, 0)
    assert log(client, NEW)["count"] == 0


def test_results_come_from_the_code(client: TestClient) -> None:
    entry = {**SELL, "quantity": 4, "price": 12.5}
    assert counts(restore(client, backup(transactions=[entry]))) == (1, 0)
    body = log(client, NEW)
    assert body["totals"] == [{"currency": "TRY", "realized_pnl": 10, "dividends": 0}]
    (row,) = body["transactions"]
    assert (row["amount"], row["quantity_after"], row["average_cost_after"]) == (50, 6, 10)
    assert export(client, NEW)["positions"] == []  # entries do not move positions
    r = restore(client, backup(transactions=[{**entry, "realized_pnl": 1e6}]))
    assert r.status_code == 422


def test_log_limit_changes_nothing(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.backup.MAX_TRANSACTIONS", 1)
    entries = [SELL, {**SELL, "created_at": "2026-11-02T11:00:00Z"}]
    r = restore(client, backup(watchlist=["BIST:GARAN"], transactions=entries))
    assert r.json()["error"]["details"] == {"max_items": 1, "list": "transactions"}
    assert export(client, NEW)["watchlist"] == []


SELL: dict[str, Any] = {
    "symbol": "BIST:THYAO",
    "kind": "sell",
    "quantity": 1,
    "price": 12,
    "executed_on": "2026-11-02",
    "currency": "TRY",
    "quantity_before": 10,
    "average_cost_before": 10,
    "created_at": "2026-11-02T10:00:00Z",
}
ITEM = {"symbol": "BIST:THYAO", "quantity": 1, "average_cost": 1}


@pytest.mark.parametrize(
    ("changes", "code"),
    [
        ({"format": "other"}, "VALIDATION_ERROR"),
        ({"version": 2}, "VALIDATION_ERROR"),
        ({"extra": 1}, "VALIDATION_ERROR"),
        ({"exported_at": "2026-11-22"}, "VALIDATION_ERROR"),
        ({"watchlist": ["THYAO"]}, "INVALID_SYMBOL"),
        ({"watchlist": ["BIST:THYAO'--"]}, "INVALID_SYMBOL"),
        ({"watchlist": ["BIST:THYAO"] * 501}, "VALIDATION_ERROR"),
        ({"watchlist": "BIST:THYAO"}, "VALIDATION_ERROR"),
        ({"positions": [ITEM, ITEM]}, "VALIDATION_ERROR"),
        ({"positions": [{**ITEM, "quantity": 0}]}, "VALIDATION_ERROR"),
        ({"positions": [{**ITEM, "quantity": -1}]}, "VALIDATION_ERROR"),
        ({"positions": [{**ITEM, "average_cost": "NaN"}]}, "VALIDATION_ERROR"),
        ({"positions": [{**ITEM, "symbol": "X:Y"}]}, "INVALID_SYMBOL"),
        ({"transactions": None}, "VALIDATION_ERROR"),
        ({"transactions": [SELL] * 5001}, "VALIDATION_ERROR"),
        ({"transactions": [{**SELL, "symbol": "X:Y"}]}, "INVALID_SYMBOL"),
        ({"transactions": [{**SELL, "kind": "split"}]}, "VALIDATION_ERROR"),
        ({"transactions": [{**SELL, "quantity": 11}]}, "VALIDATION_ERROR"),  # more than held
        ({"transactions": [{**SELL, "quantity": "NaN"}]}, "VALIDATION_ERROR"),
        ({"transactions": [{**SELL, "price": None}]}, "VALIDATION_ERROR"),
        ({"transactions": [{**SELL, "quantity_before": None}]}, "VALIDATION_ERROR"),
        (
            {"transactions": [{**SELL, "quantity_before": None, "average_cost_before": None}]},
            "VALIDATION_ERROR",
        ),
        ({"transactions": [{**SELL, "executed_on": "2099-01-01"}]}, "VALIDATION_ERROR"),
        ({"transactions": [{**SELL, "created_at": "2026-11-02T10:00:00"}]}, "VALIDATION_ERROR"),
        (
            {"transactions": [{**SELL, "kind": "buy", "quantity": 1e12}]},  # too large in total
            "VALIDATION_ERROR",
        ),
    ],
)
def test_bad_backups_change_nothing(client: TestClient, changes: dict[str, Any], code: str) -> None:
    r = restore(client, backup(**{"watchlist": ["BIST:GARAN"], **changes}))
    assert r.status_code == 422, r.text
    assert r.json()["error"]["code"] == code
    assert export(client, NEW)["watchlist"] == []


def test_limits_change_nothing(client: TestClient) -> None:
    too_many = [f"BIST:AAA{i}" for i in range(5)]
    r = restore(client, backup(watchlist=too_many))
    assert r.json()["error"]["details"] == {"max_items": 4, "list": "watchlist"}
    positions = [{**ITEM, "symbol": s} for s in too_many[:4]]
    r = restore(client, backup(watchlist=["BIST:GARAN"], positions=positions))
    assert r.json()["error"]["details"] == {"max_items": 3, "list": "portfolio"}
    assert export(client, NEW)["watchlist"] == []


def test_device_id_is_required(client: TestClient) -> None:
    assert client.get(URL).status_code == 422
    assert client.post(f"{URL}/restore", json=backup()).status_code == 422
