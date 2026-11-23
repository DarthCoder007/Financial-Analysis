"""Export and restore of watchlist and positions."""

from collections.abc import Iterator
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
    }
    data = export(client)
    assert set(data["watchlist"]) == {"BIST:THYAO", "NASDAQ:AAPL", "BIST:GARAN", "BIST:ASELS"}
    quantities = {p["symbol"]: p["quantity"] for p in data["positions"]}
    assert quantities == {"BIST:THYAO": 7, "NASDAQ:AAPL": 0.123456, "BIST:ASELS": 1}


def test_empty_backup(client: TestClient) -> None:
    assert export(client)["watchlist"] == []
    assert restore(client, backup()).json()["watchlist_added"] == 0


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
