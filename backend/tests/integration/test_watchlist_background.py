"""Background refresh of watched symbols and the "new KAP disclosure" badge."""

import asyncio
import time
from collections.abc import Iterator
from datetime import date, datetime, timedelta
from typing import Any

import pytest
import respx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.errors import ProviderUnavailableError, RateLimitedError
from app.domain.symbols import Symbol
from app.main import create_app
from app.news.repository import SentimentUpdate
from app.news.types import RawNewsItem
from app.providers.base import PriceFrame
from app.providers.registry import ProviderRegistry
from app.schemas.common import Interval
from app.watchlist_refresh import REFRESH_CONCURRENCY, WatchlistRefresher
from tests.conftest import FakePriceProvider, test_settings
from tests.integration.conftest import MutableClock

DEV = {"X-Device-Id": "device-badge-0001"}
OTHER = {"X-Device-Id": "device-badge-0002"}
URL = "/api/v1/watchlist"
TRADING = datetime.fromisoformat("2026-11-20T10:00:00+00:00")  # Friday, BIST open, US closed


class FlakyProvider(FakePriceProvider):
    error: Exception | None = None
    slow: str | None = None

    async def get_bars(
        self, symbol: Symbol, interval: Interval, start: date, end: date
    ) -> PriceFrame:
        frame = await super().get_bars(symbol, interval, start, end)
        if symbol.canonical == self.slow:
            await asyncio.sleep(0.6)
        if self.error is not None:
            raise self.error
        return frame


@pytest.fixture
def clock() -> MutableClock:
    return MutableClock(TRADING)


@pytest.fixture
def provider(fake_provider: FakePriceProvider) -> FlakyProvider:
    return FlakyProvider(fake_provider.data)


@pytest.fixture
def client(
    mocked: respx.MockRouter, provider: FlakyProvider, clock: MutableClock
) -> Iterator[TestClient]:
    app = create_app(test_settings(), registry=ProviderRegistry([provider]), llm=None, clock=clock)
    with TestClient(app) as c:
        yield c


def _app(client: TestClient) -> FastAPI:
    assert isinstance(client.app, FastAPI)
    return client.app


def _run_refresh(client: TestClient) -> int:
    refresher: WatchlistRefresher = _app(client).state.watchlist_refresher
    assert client.portal is not None
    return client.portal.call(refresher.run)


def _store_disclosure(
    client: TestClient,
    number: int,
    *,
    at: datetime,
    scored_at: datetime,
    importance: str = "high",
    material: bool = True,
    symbol: str = "BIST:THYAO",
) -> None:
    repo = _app(client).state.news_repository
    item = RawNewsItem(
        kind="kap_disclosure",
        source="kap",
        source_name="KAP",
        region="TR",
        language="tr",
        title=f"Bildirim {number}",
        url=f"https://www.kap.org.tr/tr/Bildirim/{number}",
        published_at=at,
        fetched_at=at,
        external_id=str(number),
        importance=importance,  # type: ignore[arg-type]
        symbols={symbol: "source"},
    )
    score = SentimentUpdate(
        news_id=f"kap-{number}",
        label="bullish",
        score=0.4,
        confidence=0.8,
        material=material,
        reason=None,
        model="test",
        prompt_version="test",
        scored_at=scored_at,
    )
    assert client.portal is not None
    client.portal.call(repo.save, [item])
    client.portal.call(repo.save_sentiment, [score])


def _mark_seen(client: TestClient, symbol: str, until: object) -> Any:
    return client.post(f"{URL}/{symbol}/kap-seen", json={"scored_until": until}, headers=DEV)


def _alerts(client: TestClient, headers: dict[str, str] = DEV) -> dict[str, dict[str, object]]:
    items = client.get(URL, headers=headers).json()["items"]
    return {i["symbol"]: i["new_kap"] for i in items if i["new_kap"]}


def test_refresh_follows_market_hours(
    client: TestClient, provider: FlakyProvider, clock: MutableClock
) -> None:
    for symbol in ("BIST:THYAO", "NASDAQ:AAPL"):
        client.post(URL, json={"symbol": symbol}, headers=DEV)
    provider.calls.clear()
    assert _run_refresh(client) == 2  # nothing refreshed yet: warm everything once
    clock.advance(minutes=10)
    assert _run_refresh(client) == 1  # only BIST is open
    assert [c[0] for c in provider.calls[2:]] == ["BIST:THYAO"]
    provider.calls.clear()
    client.get(URL, headers=DEV)  # served from the refreshed cache
    for range_ in ("1mo", "3mo", "6mo"):  # sparkline and the default charts too
        client.get(f"/api/v1/assets/BIST:THYAO/prices?interval=1d&range={range_}")
    assert provider.calls == []


def test_refresh_survives_provider_errors(client: TestClient, provider: FlakyProvider) -> None:
    for symbol in ("BIST:THYAO", "BIST:GARAN", "NASDAQ:AAPL"):
        client.post(URL, json={"symbol": symbol}, headers=DEV)
    for error in (ProviderUnavailableError("down"), RateLimitedError("slow down")):
        provider.error = error
        assert _run_refresh(client) == 0
        quotes = [i["quote_error"] for i in client.get(URL, headers=DEV).json()["items"]]
        assert quotes == [None, None, None]  # the last good prices stay cached
    provider.error = None
    assert _run_refresh(client) == 3


def test_a_throttled_provider_is_left_alone(client: TestClient, provider: FlakyProvider) -> None:
    for symbol in ("BIST:THYAO", "BIST:GARAN", "BIST:ASELS", "NASDAQ:AAPL", "NYSE:KO", "NYSE:BA"):
        client.post(URL, json={"symbol": symbol}, headers=DEV)
    provider.error = RateLimitedError("slow down")
    provider.calls.clear()
    _run_refresh(client)
    assert len(provider.calls) <= REFRESH_CONCURRENCY  # all markets share this provider


def test_a_slow_provider_costs_only_its_rows(
    client: TestClient, provider: FlakyProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    for symbol in ("BIST:THYAO", "NASDAQ:AAPL"):
        client.post(URL, json={"symbol": symbol}, headers=DEV)
    monkeypatch.setattr("app.services.quotes.QUOTE_BUDGET_SECONDS", 0.2)
    monkeypatch.setattr("app.watchlist.ADD_BUDGET_SECONDS", 0.2)
    provider.slow = "BIST:THYAO"
    _app(client).state.price_service._cache.clear()
    items = {i["symbol"]: i for i in client.get(URL, headers=DEV).json()["items"]}
    assert items["BIST:THYAO"]["quote_error"] == "PROVIDER_UNAVAILABLE"
    assert items["NASDAQ:AAPL"]["quote"] is not None
    time.sleep(0.6)  # the download outlives the request that gave up on it
    provider.calls.clear()
    items = {i["symbol"]: i for i in client.get(URL, headers=DEV).json()["items"]}
    assert items["BIST:THYAO"]["quote"] is not None
    assert provider.calls == []
    provider.slow = "BIST:GARAN"
    assert client.post(URL, json={"symbol": "BIST:GARAN"}, headers=DEV).status_code == 503


def test_halted_asset_has_a_price_but_no_trend(client: TestClient, provider: FlakyProvider) -> None:
    provider.data = provider.data.loc[:"2026-11-02"]
    client.post(URL, json={"symbol": "BIST:THYAO"}, headers=DEV)
    item = client.get(URL, headers=DEV).json()["items"][0]
    assert item["quote"]["data_as_of"].startswith("2026-11-02")
    assert item["technical_status"] is None


def test_watched_symbols_keep_their_news_refresh(client: TestClient) -> None:
    assert _run_refresh(client) == 0  # nothing watched
    client.post(URL, json={"symbol": "BIST:THYAO"}, headers=DEV)
    service = _app(client).state.news_service
    service._tracked.clear()  # e.g. evicted by many one-off views
    assert client.portal is not None
    assert list(client.portal.call(service.tracked)) == ["BIST:THYAO"]
    client.portal.call(service.refresh_tracked)
    assert list(service._tracked) == []  # the job itself does not count as a view
    client.delete(f"{URL}/BIST:THYAO", headers=DEV)
    assert client.portal.call(service.tracked) == {}


def test_kap_badge_lifecycle(client: TestClient, clock: MutableClock) -> None:
    client.post(URL, json={"symbol": "BIST:THYAO"}, headers=DEV)
    assert _alerts(client) == {}
    clock.advance(hours=1)
    _store_disclosure(client, 1, at=clock.now, scored_at=clock.now)
    clock.advance(minutes=5)
    _store_disclosure(client, 2, at=clock.now, scored_at=clock.now)
    alert = _alerts(client)["BIST:THYAO"]
    assert (alert["id"], alert["title"], alert["count"]) == ("kap-2", "Bildirim 2", 2)

    # Scored after the device fetched the list it is looking at: must survive "seen".
    clock.advance(minutes=1)
    _store_disclosure(client, 3, at=clock.now, scored_at=clock.now)
    clock.advance(minutes=1)
    assert _mark_seen(client, "bist:thyao", alert["scored_until"]).status_code == 204
    left = _alerts(client)["BIST:THYAO"]
    assert (left["id"], left["count"]) == ("kap-3", 1)
    _mark_seen(client, "BIST:THYAO", "2026-11-01T00:00:00Z")  # a late, stale request
    assert _alerts(client)["BIST:THYAO"]["count"] == 1
    clock.advance(days=8)
    assert _alerts(client) == {}  # old news is not "new"


def test_kap_badge_is_limited_to_important_material_news_after_adding(
    client: TestClient, clock: MutableClock
) -> None:
    _store_disclosure(client, 1, at=clock.now - timedelta(hours=1), scored_at=clock.now)
    client.post(URL, json={"symbol": "BIST:THYAO"}, headers=DEV)
    clock.advance(hours=1)
    _store_disclosure(client, 2, at=clock.now, scored_at=clock.now, importance="medium")
    _store_disclosure(client, 3, at=clock.now, scored_at=clock.now, material=False)
    _store_disclosure(client, 4, at=clock.now, scored_at=clock.now, symbol="BIST:GARAN")
    assert _alerts(client) == {}


def test_kap_seen_is_per_device_and_idempotent(client: TestClient, clock: MutableClock) -> None:
    for headers in (DEV, OTHER):
        client.post(URL, json={"symbol": "BIST:THYAO"}, headers=headers)
    clock.advance(hours=1)
    _store_disclosure(client, 1, at=clock.now, scored_at=clock.now)
    until = _alerts(client)["BIST:THYAO"]["scored_until"]
    for _ in range(2):
        assert _mark_seen(client, "BIST:THYAO", until).status_code == 204
    assert _alerts(client) == {}
    assert "BIST:THYAO" in _alerts(client, OTHER)
    assert _mark_seen(client, "BIST:GARAN", until).status_code == 204  # not watched: no effect
    naive = _mark_seen(client, "BIST:THYAO", "2026-11-20T10:00:00")
    assert naive.status_code == 422
    body = {"scored_until": until}
    assert client.post(f"{URL}/BIST:THYAO/kap-seen", json=body).status_code == 422  # no header
    future = _mark_seen(client, "BIST:THYAO", "2030-01-01T00:00:00Z")  # cannot mute the future
    assert future.status_code == 204
    clock.advance(hours=1)
    _store_disclosure(client, 2, at=clock.now, scored_at=clock.now)
    assert "BIST:THYAO" in _alerts(client)
