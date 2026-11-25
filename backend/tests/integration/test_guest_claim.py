"""Guest mode stays complete, and guest data moves to the account once."""

import datetime as dt
from collections.abc import Iterator
from typing import Any

import pytest
import respx
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from app.db.models import (
    MorningDigestRow,
    PortfolioPositionRow,
    PortfolioTransactionRow,
    PriceAlertRow,
    WatchlistItemRow,
)
from app.main import create_app
from app.providers.registry import ProviderRegistry
from tests.conftest import test_settings
from tests.integration.conftest import MutableClock
from tests.integration.test_radar_api import RadarProvider

API = "/api/v1"
PHONE = {"X-Device-Id": "device-phone-0001"}
TABLET = {"X-Device-Id": "device-tablet-0001"}
EMAIL, PASSWORD = "ayse@example.com", "Papatya.2026"
THYAO, AAPL, KCHOL = "BIST:THYAO", "NASDAQ:AAPL", "BIST:KCHOL"
OWNED = (
    WatchlistItemRow,
    PortfolioPositionRow,
    PortfolioTransactionRow,
    PriceAlertRow,
    MorningDigestRow,
)


@pytest.fixture
def clock() -> MutableClock:
    return MutableClock()


@pytest.fixture
def client(mocked: respx.MockRouter, clock: MutableClock) -> Iterator[TestClient]:
    app = create_app(
        test_settings(auth_rate_limit_ip_per_minute=1000, watchlist_max_items=2),
        registry=ProviderRegistry([RadarProvider()]),  # every price is 100
        llm=None,
        clock=clock,
    )
    with TestClient(app) as c:
        yield c


def ok(r: Any) -> Any:
    assert r.status_code in (200, 201), r.text
    return r.json()


def auth(client: TestClient, path: str, device: dict[str, str] | None = PHONE) -> dict[str, Any]:
    body = {"email": EMAIL, "password": PASSWORD}
    session: dict[str, Any] = ok(client.post(f"{API}/auth/{path}", json=body, headers=device))
    return session


def signed_in(session: dict[str, Any], device: dict[str, str] = PHONE) -> dict[str, str]:
    return {**device, "Authorization": f"Bearer {session['access_token']}"}


def follow(client: TestClient, headers: dict[str, str], *symbols: str) -> None:
    for symbol in symbols:
        ok(client.post(f"{API}/watchlist", json={"symbol": symbol}, headers=headers))


def hold(
    client: TestClient, headers: dict[str, str], symbol: str, quantity: float, cost: float
) -> None:
    body = {"quantity": quantity, "average_cost": cost}
    ok(client.put(f"{API}/portfolio/{symbol}", json=body, headers=headers))


def buy(
    client: TestClient, headers: dict[str, str], symbol: str, quantity: float, price: float
) -> None:
    body = {"symbol": symbol, "kind": "buy", "quantity": quantity, "price": price}
    ok(client.post(f"{API}/portfolio/transactions", json=body, headers=headers))


def alarm(client: TestClient, headers: dict[str, str], threshold: float) -> None:
    body = {"symbol": THYAO, "kind": "price_above", "threshold": threshold}
    ok(client.post(f"{API}/price-alerts", json=body, headers=headers))


def watched(client: TestClient, headers: dict[str, str]) -> list[str]:
    items = ok(client.get(f"{API}/watchlist", headers=headers))["items"]
    return sorted(i["symbol"] for i in items)


def held(client: TestClient, headers: dict[str, str]) -> dict[str, tuple[float, float]]:
    positions = ok(client.get(f"{API}/portfolio", headers=headers))["positions"]
    return {p["symbol"]: (p["quantity"], p["average_cost"]) for p in positions}


def logged(client: TestClient, headers: dict[str, str]) -> list[tuple[str, float]]:
    log = ok(client.get(f"{API}/portfolio/transactions", headers=headers))["transactions"]
    return sorted((t["symbol"], t["quantity"]) for t in log)


def alarms(client: TestClient, headers: dict[str, str]) -> list[float]:
    items = ok(client.get(f"{API}/price-alerts", headers=headers))["items"]
    return sorted(i["threshold"] for i in items)


def rows(client: TestClient, model: type[Any]) -> list[Any]:
    async def load() -> list[Any]:
        assert isinstance(client.app, FastAPI)
        async with client.app.state.auth_service._repo._sessionmaker() as session:
            return list((await session.scalars(select(model))).all())

    assert client.portal is not None
    return client.portal.call(load)


def add(client: TestClient, *new: Any) -> None:
    async def run() -> None:
        assert isinstance(client.app, FastAPI)
        sessionmaker = client.app.state.auth_service._repo._sessionmaker
        async with sessionmaker() as session, session.begin():
            session.add_all(new)

    assert client.portal is not None
    client.portal.call(run)


def digest(device_id: str, day: dt.date, clock: MutableClock) -> MorningDigestRow:
    return MorningDigestRow(
        device_id=device_id,
        date=day,
        bullets=["x"],
        closes=[],
        disclosures=[],
        created_at=clock.now,
    )


def fill(client: TestClient, headers: dict[str, str]) -> None:
    follow(client, headers, THYAO, AAPL)
    buy(client, headers, THYAO, 10, 80)
    hold(client, headers, AAPL, 5, 90)
    alarm(client, headers, 120)


def test_guests_need_no_account(client: TestClient) -> None:
    fill(client, PHONE)
    assert watched(client, PHONE) == [THYAO, AAPL]
    assert held(client, PHONE) == {THYAO: (10, 80), AAPL: (5, 90)}
    for path in ("/radar?mine=true", "/alerts", "/digest", "/backup"):
        ok(client.get(f"{API}{path}", headers=PHONE))
    for model in OWNED:
        assert all(r.user_id is None for r in rows(client, model))


def test_registering_moves_everything(client: TestClient, clock: MutableClock) -> None:
    fill(client, PHONE)
    add(client, digest(PHONE["X-Device-Id"], clock.now.date(), clock))
    ids = [r.id for r in rows(client, PriceAlertRow)]
    session = auth(client, "register")
    assert session["guest_claim"] == {
        "watchlist_added": 2,
        "watchlist_kept": 0,
        "positions_added": 2,
        "positions_kept": 0,
        "positions_conflicting": [],
        "transactions_added": 1,
        "transactions_kept": 0,
        "price_alerts_added": 1,
        "price_alerts_kept": 0,
    }
    me = signed_in(session)
    assert watched(client, me) == [THYAO, AAPL]
    assert held(client, me) == {THYAO: (10, 80), AAPL: (5, 90)}
    assert logged(client, me) == [(THYAO, 10)]
    assert alarms(client, me) == [120]
    assert ok(client.get(f"{API}/digest", headers=me))["digest"] is not None
    for model in OWNED:
        found = rows(client, model)
        assert found
        assert {r.user_id for r in found} == {session["user"]["id"]}
    assert [r.id for r in rows(client, PriceAlertRow)] == ids

    # The moved log still belongs to its position.
    log = ok(client.get(f"{API}/portfolio/transactions", headers=me))["transactions"]
    assert log[0]["removable"]
    ok(client.delete(f"{API}/portfolio/transactions/{log[0]['id']}", headers=me))
    assert held(client, me) == {AAPL: (5, 90)}

    # Signed out, the device starts empty and can follow the same asset again.
    assert watched(client, PHONE) == []
    assert held(client, PHONE) == {}
    follow(client, PHONE, THYAO)
    assert watched(client, PHONE) == [THYAO]


def test_account_is_the_same_on_every_device(client: TestClient) -> None:
    fill(client, PHONE)
    auth(client, "register")
    session = auth(client, "login", TABLET)
    tablet = signed_in(session, TABLET)
    assert watched(client, tablet) == [THYAO, AAPL]
    ok(client.delete(f"{API}/watchlist/{AAPL}", headers=tablet))
    phone = signed_in(auth(client, "login"))
    assert watched(client, phone) == [THYAO]
    assert {r.user_id for r in rows(client, WatchlistItemRow)} == {session["user"]["id"]}


def test_accounts_do_not_see_each_other(client: TestClient) -> None:
    fill(client, PHONE)
    auth(client, "register")
    other = ok(
        client.post(
            f"{API}/auth/register",
            json={"email": "b@example.com", "password": PASSWORD},
            headers=PHONE,  # the same phone, after the first account took its data
        )
    )
    me = signed_in(other)
    assert watched(client, me) == []
    assert held(client, me) == {}
    assert logged(client, me) == []
    entry = rows(client, PortfolioTransactionRow)[0]
    r = client.delete(f"{API}/portfolio/transactions/{entry.id}", headers=me)
    assert r.status_code == 404
    alert = rows(client, PriceAlertRow)[0]
    ok(client.delete(f"{API}/price-alerts/{alert.id}", headers=me))
    assert len(rows(client, PriceAlertRow)) == 1


def test_login_merges_without_duplicates(client: TestClient, clock: MutableClock) -> None:
    fill(client, PHONE)
    today = clock.now.date()
    add(client, digest(PHONE["X-Device-Id"], today, clock))
    started = clock.now
    auth(client, "register")

    clock.advance(days=1)
    fill(client, TABLET)  # the same things again ...
    follow_up = {"symbol": THYAO, "kind": "price_above", "threshold": 130}
    ok(client.post(f"{API}/price-alerts", json=follow_up, headers=TABLET))
    hold(client, TABLET, KCHOL, 1, 50)  # ... and something new
    add(client, digest(TABLET["X-Device-Id"], today, clock))
    session = auth(client, "login", TABLET)
    claim = session["guest_claim"]
    assert (claim["watchlist_added"], claim["watchlist_kept"]) == (0, 2)
    assert (claim["positions_added"], claim["positions_kept"]) == (1, 2)
    assert claim["positions_conflicting"] == []
    assert (claim["price_alerts_added"], claim["price_alerts_kept"]) == (1, 1)

    me = signed_in(session, TABLET)
    assert watched(client, me) == [THYAO, AAPL]
    assert held(client, me) == {THYAO: (10, 80), AAPL: (5, 90), KCHOL: (1, 50)}
    assert alarms(client, me) == [120, 130]
    for model in OWNED:
        assert {r.user_id for r in rows(client, model)} == {session["user"]["id"]}
    assert len(rows(client, MorningDigestRow)) == 1
    assert {r.added_at for r in rows(client, WatchlistItemRow)} == {started}  # the earlier date


def test_the_same_trade_is_logged_once(client: TestClient, clock: MutableClock) -> None:
    buy(client, PHONE, THYAO, 10, 80)
    buy(client, PHONE, THYAO, 10, 80)  # two equal trades of one device are two
    auth(client, "register")
    clock.advance(minutes=5)
    buy(client, TABLET, THYAO, 10, 80)
    buy(client, TABLET, THYAO, 10, 80)
    claim = auth(client, "login", TABLET)["guest_claim"]
    assert (claim["transactions_added"], claim["transactions_kept"]) == (0, 2)
    assert (claim["positions_added"], claim["positions_kept"]) == (0, 1)
    assert len(rows(client, PortfolioTransactionRow)) == 2


def test_conflicting_positions_stay_on_the_device(client: TestClient) -> None:
    buy(client, PHONE, THYAO, 10, 80)
    auth(client, "register")
    buy(client, TABLET, THYAO, 3, 95)
    hold(client, TABLET, AAPL, 1, 90)
    session = auth(client, "login", TABLET)
    claim = session["guest_claim"]
    assert claim["positions_conflicting"] == [THYAO]
    assert (claim["positions_added"], claim["transactions_added"]) == (1, 0)
    me = signed_in(session, TABLET)
    assert held(client, me) == {THYAO: (10, 80), AAPL: (1, 90)}
    assert logged(client, me) == [(THYAO, 10)]
    assert held(client, TABLET) == {THYAO: (3, 95)}  # nothing is lost
    assert logged(client, TABLET) == [(THYAO, 3)]


def test_claiming_again_changes_nothing(client: TestClient) -> None:
    fill(client, PHONE)
    session = auth(client, "register", None)  # without a device id nothing moves
    assert session["guest_claim"] is None
    me = signed_in(session)
    assert watched(client, me) == []
    assert watched(client, PHONE) == [THYAO, AAPL]
    first = ok(client.post(f"{API}/auth/claim-guest", headers=me))
    assert (first["watchlist_added"], first["positions_added"]) == (2, 2)
    again = ok(client.post(f"{API}/auth/claim-guest", headers=me))
    assert again.pop("positions_conflicting") == []
    assert set(again.values()) == {0}
    assert watched(client, me) == [THYAO, AAPL]
    assert (
        client.post(
            f"{API}/auth/claim-guest", headers={"Authorization": me["Authorization"]}
        ).status_code
        == 422
    )


def test_a_full_list_is_not_cut(client: TestClient) -> None:
    follow(client, PHONE, THYAO, AAPL)  # the limit of this app is two
    auth(client, "register")
    follow(client, TABLET, KCHOL)
    session = auth(client, "login", TABLET)
    me = signed_in(session, TABLET)
    assert watched(client, me) == [KCHOL, THYAO, AAPL]
    r = client.post(f"{API}/watchlist", json={"symbol": "BIST:GARAN"}, headers=me)
    assert r.status_code == 422  # but nothing can be added


def test_seen_badges_survive_the_merge(client: TestClient, clock: MutableClock) -> None:
    follow(client, PHONE, THYAO)
    auth(client, "register")
    clock.advance(days=1)
    follow(client, TABLET, THYAO)
    seen = {"scored_until": clock.now.isoformat()}
    r = client.post(f"{API}/watchlist/{THYAO}/kap-seen", json=seen, headers=TABLET)
    assert r.status_code == 204
    auth(client, "login", TABLET)
    assert [r.kap_seen_at for r in rows(client, WatchlistItemRow)] == [clock.now]


def test_a_failed_merge_does_not_fail_the_sign_in(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    fill(client, PHONE)
    assert isinstance(client.app, FastAPI)
    service = client.app.state.auth_service._claims
    with monkeypatch.context() as patch:

        async def broken(*_: object) -> None:
            raise OperationalError("UPDATE", {}, Exception("database is locked"))

        patch.setattr(service, "claim", broken)
        session = auth(client, "register")
        assert session["guest_claim"] is None
    me = signed_in(session)
    assert watched(client, PHONE) == [THYAO, AAPL]  # still there
    ok(client.post(f"{API}/auth/claim-guest", headers=me))
    assert watched(client, me) == [THYAO, AAPL]


def test_backup_of_an_account(client: TestClient) -> None:
    fill(client, PHONE)
    me = signed_in(auth(client, "register"))
    backup = ok(client.get(f"{API}/backup", headers=me))
    assert sorted(backup["watchlist"]) == [THYAO, AAPL]
    ok(client.post(f"{API}/backup/restore", json=backup, headers=TABLET))
    result = ok(client.post(f"{API}/backup/restore", json=backup, headers=me))
    assert (result["watchlist_added"], result["transactions_added"]) == (0, 0)
    assert {r.user_id is None for r in rows(client, WatchlistItemRow)} == {True, False}


def test_background_jobs_see_accounts(client: TestClient) -> None:
    fill(client, PHONE)
    auth(client, "register")
    assert isinstance(client.app, FastAPI)
    assert client.portal is not None
    repo = client.app.state.digest_service._repo
    owners = client.portal.call(repo.assets_by_device)
    assert len(owners) == 1
    assert next(iter(owners)).startswith("user:")
