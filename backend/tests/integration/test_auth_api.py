"""Sign-up, sign-in, token rotation, limits and security headers."""

from collections.abc import Iterator
from typing import Any

import pytest
import respx
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from app.core.config import AppEnv
from app.core.security_headers import SECURITY_HEADERS
from app.db.models import AuthSessionRow, RefreshTokenRow, UserRow
from app.main import create_app
from app.providers.registry import ProviderRegistry
from tests.conftest import FakePriceProvider, test_settings
from tests.integration.conftest import MutableClock

AUTH = "/api/v1/auth"
EMAIL = "ayse@example.com"
PASSWORD = "Papatya.2026"
WRONG = "Papatya.2027"
DEV = {"X-Device-Id": "device-auth-0001"}


@pytest.fixture
def clock() -> MutableClock:
    return MutableClock()


@pytest.fixture
def client(
    mocked: respx.MockRouter, fake_provider: FakePriceProvider, clock: MutableClock
) -> Iterator[TestClient]:
    with build(fake_provider, clock) as c:
        yield c


def build(provider: FakePriceProvider, clock: MutableClock, **overrides: object) -> TestClient:
    settings = test_settings(auth_rate_limit_ip_per_minute=1000, **overrides)
    app = create_app(settings, registry=ProviderRegistry([provider]), llm=None, clock=clock)
    return TestClient(app, raise_server_exceptions=False)


def register(client: TestClient, email: str = EMAIL, password: str = PASSWORD, **body: Any) -> Any:
    return client.post(f"{AUTH}/register", json={"email": email, "password": password, **body})


def login(client: TestClient, email: str = EMAIL, password: str = PASSWORD) -> Any:
    return client.post(f"{AUTH}/login", json={"email": email, "password": password})


def refresh(client: TestClient, token: str) -> Any:
    return client.post(f"{AUTH}/refresh", json={"refresh_token": token})


def bearer(session: dict[str, Any]) -> dict[str, str]:
    return {"Authorization": f"Bearer {session['access_token']}"}


def error(r: Any) -> tuple[int, str]:
    return r.status_code, r.json()["error"]["code"]


def rows(client: TestClient, model: type[Any]) -> list[Any]:
    async def load() -> list[Any]:
        assert isinstance(client.app, FastAPI)
        async with client.app.state.auth_service._repo._sessionmaker() as session:
            return list((await session.scalars(select(model))).all())

    assert client.portal is not None
    return client.portal.call(load)


def close_account(client: TestClient) -> None:
    async def run() -> None:
        assert isinstance(client.app, FastAPI)
        sessionmaker = client.app.state.auth_service._repo._sessionmaker
        async with sessionmaker() as session, session.begin():
            await session.execute(update(UserRow).values(is_active=False))

    assert client.portal is not None
    client.portal.call(run)


def test_register_and_me(client: TestClient) -> None:
    r = register(client, email=" Ayse@Example.com", full_name="Ayşe Yılmaz")
    assert r.status_code == 201, r.text
    session = r.json()
    assert session["user"]["email"] == EMAIL
    assert session["user"]["full_name"] == "Ayşe Yılmaz"
    assert (session["token_type"], session["expires_in"]) == ("bearer", 900)
    assert session["guest_claim"] is None  # no device id was sent
    assert "password" not in r.text

    me = client.get(f"{AUTH}/me", headers=bearer(session))
    assert me.json() == session["user"]
    assert me.headers["Cache-Control"] == "no-store"

    user = rows(client, UserRow)[0]
    assert user.password_hash.startswith("$argon2id$")
    assert PASSWORD not in user.password_hash
    stored = rows(client, RefreshTokenRow)[0]
    assert session["refresh_token"] not in stored.token_hash


def test_email_is_unique_in_any_case(client: TestClient) -> None:
    assert register(client).status_code == 201
    taken = register(client, email="AYSE@EXAMPLE.COM", password="Baska.Parola1")
    assert error(taken) == (409, "EMAIL_TAKEN")
    assert login(client).status_code == 200  # the first password still counts
    assert len(rows(client, UserRow)) == 1


@pytest.mark.parametrize(
    ("password", "missing"),
    [
        ("Ab1!", ["min_length"]),
        ("papatya.2026", ["uppercase"]),
        ("PAPATYA.2026", ["lowercase"]),
        ("Papatya.bir", ["digit"]),
        ("Papatya2026", ["special"]),
        ("a", ["min_length", "uppercase", "digit", "special"]),
    ],
)
def test_weak_passwords_are_refused(client: TestClient, password: str, missing: list[str]) -> None:
    r = register(client, password=password)
    assert error(r) == (422, "VALIDATION_ERROR")
    assert r.json()["error"]["details"] == {"reason": "weak_password", "missing": missing}
    assert rows(client, UserRow) == []


def test_bodies_are_strict_and_never_echoed(client: TestClient) -> None:
    for body in (
        {"email": "x", "password": "Gizli.Parola1"},
        {"email": EMAIL, "password": "Gizli.Parola1", "is_active": True},
        {"email": EMAIL, "password": "Gizli.Parola1" * 20},
        {"password": "Gizli.Parola1"},
    ):
        for path in ("register", "login"):
            r = client.post(f"{AUTH}/{path}", json=body)
            assert error(r) == (422, "VALIDATION_ERROR")
            assert "Gizli" not in r.text


def test_passwords_and_emails_are_not_logged(
    client: TestClient, capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture
) -> None:
    register(client)
    register(client)  # taken
    login(client, password=WRONG)
    register(client, email="b@example.com", password="weak-secret")
    out = capsys.readouterr()
    text = out.out + out.err + caplog.text
    for secret in (PASSWORD, WRONG, "weak-secret", EMAIL):
        assert secret not in text


def test_database_errors_hide_their_parameters(client: TestClient) -> None:
    assert isinstance(client.app, FastAPI)
    sessionmaker = client.app.state.auth_service._repo._sessionmaker
    assert sessionmaker.kw["bind"].sync_engine.hide_parameters


def test_login_does_not_tell_who_has_an_account(client: TestClient) -> None:
    register(client)
    wrong, unknown = login(client, password=WRONG), login(client, email="b@example.com")
    assert error(wrong) == error(unknown) == (401, "INVALID_CREDENTIALS")
    assert wrong.json()["error"]["message"] == unknown.json()["error"]["message"]
    assert wrong.json()["error"]["details"] == unknown.json()["error"]["details"]
    close_account(client)
    assert error(login(client)) == (401, "INVALID_CREDENTIALS")


def test_access_token_expires_and_refresh_continues(
    client: TestClient, clock: MutableClock
) -> None:
    session = register(client).json()
    clock.advance(minutes=16)
    expired = client.get(f"{AUTH}/me", headers=bearer(session))
    assert error(expired) == (401, "UNAUTHORIZED")
    assert expired.json()["error"]["details"]["reason"] == "token_expired"
    assert expired.headers["WWW-Authenticate"] == "Bearer"
    renewed = refresh(client, session["refresh_token"])
    assert renewed.status_code == 200
    assert renewed.json()["refresh_token"] != session["refresh_token"]
    assert renewed.json()["user"] == session["user"]
    assert client.get(f"{AUTH}/me", headers=bearer(renewed.json())).status_code == 200


def test_reusing_a_refresh_token_ends_the_session(client: TestClient, clock: MutableClock) -> None:
    first = register(client).json()
    second = refresh(client, first["refresh_token"]).json()
    other = login(client).json()  # another sign-in of the same account
    clock.advance(seconds=31)
    assert error(refresh(client, first["refresh_token"])) == (401, "UNAUTHORIZED")
    # The thief's and the owner's tokens are both dead, also the access token.
    assert error(refresh(client, second["refresh_token"])) == (401, "UNAUTHORIZED")
    assert error(client.get(f"{AUTH}/me", headers=bearer(second))) == (401, "UNAUTHORIZED")
    assert client.get(f"{AUTH}/me", headers=bearer(other)).status_code == 200


def test_a_lost_answer_can_be_repeated(client: TestClient, clock: MutableClock) -> None:
    first = register(client).json()
    refresh(client, first["refresh_token"])  # the answer never arrived
    clock.advance(seconds=20)
    again = refresh(client, first["refresh_token"])
    assert again.status_code == 200
    assert refresh(client, again.json()["refresh_token"]).status_code == 200


def test_session_ends_when_unused(client: TestClient, clock: MutableClock) -> None:
    session = register(client).json()
    clock.advance(days=29)
    session = refresh(client, session["refresh_token"]).json()
    clock.advance(days=29)  # every use extends it
    session = refresh(client, session["refresh_token"]).json()
    clock.advance(days=31)
    assert error(refresh(client, session["refresh_token"])) == (401, "UNAUTHORIZED")


def test_logout_takes_effect_at_once(client: TestClient) -> None:
    session = register(client).json()
    body = {"refresh_token": session["refresh_token"]}
    assert client.post(f"{AUTH}/logout", json=body).status_code == 204
    assert client.post(f"{AUTH}/logout", json=body).status_code == 204
    assert client.post(f"{AUTH}/logout", json={"refresh_token": "unknown"}).status_code == 204
    r = client.get(f"{AUTH}/me", headers=bearer(session))
    assert r.json()["error"]["details"]["reason"] == "session_ended"
    assert error(refresh(client, session["refresh_token"])) == (401, "UNAUTHORIZED")


def test_closed_account_loses_access(client: TestClient) -> None:
    session = register(client).json()
    close_account(client)
    assert error(client.get(f"{AUTH}/me", headers=bearer(session))) == (401, "UNAUTHORIZED")
    assert error(refresh(client, session["refresh_token"])) == (401, "UNAUTHORIZED")


def test_old_sessions_are_pruned(client: TestClient, clock: MutableClock) -> None:
    register(client)
    clock.advance(days=20)
    kept = login(client).json()
    ended = login(client).json()
    client.post(f"{AUTH}/logout", json={"refresh_token": ended["refresh_token"]})
    clock.advance(days=11)
    assert isinstance(client.app, FastAPI)
    assert client.portal is not None
    client.portal.call(client.app.state.auth_service.prune)
    assert len(rows(client, AuthSessionRow)) == len(rows(client, RefreshTokenRow)) == 1
    assert refresh(client, kept["refresh_token"]).status_code == 200


@pytest.mark.parametrize("header", ["Bearer broken", "Basic YTpi", "Bearer", "broken"])
def test_invalid_tokens_never_become_guests(client: TestClient, header: str) -> None:
    for path in ("/watchlist", "/portfolio", "/price-alerts", "/radar?mine=true", "/auth/me"):
        r = client.get(f"/api/v1{path}", headers={**DEV, "Authorization": header})
        assert error(r) == (401, "UNAUTHORIZED"), path
    assert error(client.get(f"{AUTH}/me")) == (401, "UNAUTHORIZED")
    assert error(client.post(f"{AUTH}/claim-guest", headers=DEV)) == (401, "UNAUTHORIZED")


def test_device_header_cannot_name_an_account(client: TestClient) -> None:
    user = register(client).json()["user"]
    r = client.get("/api/v1/watchlist", headers={"X-Device-Id": f"user:{user['id']}"})
    assert error(r) == (422, "VALIDATION_ERROR")


def test_failed_logins_are_limited(
    mocked: respx.MockRouter, fake_provider: FakePriceProvider, clock: MutableClock
) -> None:
    with build(fake_provider, clock, auth_rate_limit_email_attempts=3) as client:
        register(client)
        for _ in range(10):  # successful ones do not count
            assert login(client).status_code == 200
        codes = [login(client, password=WRONG).status_code for _ in range(4)]
        assert codes == [401, 401, 401, 429]
        blocked = login(client)  # the right password does not help a guesser
        assert error(blocked) == (429, "TOO_MANY_REQUESTS")
        assert int(blocked.headers["Retry-After"]) >= 1
        assert login(client, email="b@example.com").status_code == 401


def test_attempts_per_address_are_limited(
    mocked: respx.MockRouter, fake_provider: FakePriceProvider
) -> None:
    app = create_app(
        test_settings(auth_rate_limit_ip_per_minute=3),
        registry=ProviderRegistry([fake_provider]),
        llm=None,
    )
    with TestClient(app) as client:
        codes = [login(client, email=f"u{i}@example.com").status_code for i in range(3)]
        assert codes == [401, 401, 401]
        assert login(client, email="u9@example.com").status_code == 429
        assert register(client).status_code == 429
        assert client.get("/api/v1/watchlist", headers=DEV).status_code == 200  # guests go on


def test_sign_ups_per_address_are_limited(
    mocked: respx.MockRouter, fake_provider: FakePriceProvider, clock: MutableClock
) -> None:
    with build(fake_provider, clock, auth_rate_limit_register_per_hour=2) as client:
        codes = [register(client, email=f"u{i}@example.com").status_code for i in range(3)]
        assert codes == [201, 201, 429]
        assert login(client, email="u0@example.com").status_code == 200


def test_security_headers(client: TestClient) -> None:
    for r in (
        client.get("/api/v1/meta/disclaimer"),
        client.get("/api/v1/unknown"),
        client.get("/api/v1/watchlist"),
    ):
        assert {k: r.headers[k] for k in SECURITY_HEADERS} == SECURITY_HEADERS
        assert "Strict-Transport-Security" not in r.headers  # plain HTTP in development
    docs = client.get("/docs")
    assert docs.headers["X-Frame-Options"] == "DENY"
    assert "Content-Security-Policy" not in docs.headers


def test_unexpected_errors_carry_the_headers(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert isinstance(client.app, FastAPI)

    async def broken(*_: object) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr(client.app.state.watchlist_service, "get", broken)
    r = client.get("/api/v1/watchlist", headers=DEV)
    assert error(r) == (500, "INTERNAL")
    assert {k: r.headers[k] for k in SECURITY_HEADERS} == SECURITY_HEADERS


def test_https_is_required_in_production(
    mocked: respx.MockRouter, fake_provider: FakePriceProvider, clock: MutableClock
) -> None:
    with build(fake_provider, clock, app_env=AppEnv.PRODUCTION) as client:
        r = client.get("/api/v1/meta/disclaimer")
        assert r.headers["Strict-Transport-Security"] == "max-age=31536000"
