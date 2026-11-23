"""Provider selection, automatic fallback to yfinance and the freshness metadata."""

from collections.abc import Iterator
from datetime import date, datetime, timedelta
from typing import Any

import httpx
import pandas as pd
import pytest
import respx
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.errors import (
    ProviderUnavailableError,
    RateLimitedError,
    SymbolNotFoundError,
    ValidationAppError,
)
from app.domain.symbols import Symbol, parse_symbol
from app.main import create_app
from app.providers.base import PriceFrame
from app.providers.registry import (
    ProviderChain,
    ProviderRegistry,
    build_eodhd_client,
    build_registry,
)
from app.schemas.analysis import AnalysisReport
from app.schemas.common import Interval
from tests.conftest import FakePriceProvider, test_settings
from tests.fakes import FakeLLM
from tests.integration.conftest import MutableClock

AAPL, THYAO, AFT = (parse_symbol(s) for s in ("NASDAQ:AAPL", "BIST:THYAO", "TEFAS:AFT"))
OPEN = datetime.fromisoformat("2026-11-20T18:00:00+00:00")  # Friday 13:00 New York
CLOSED = datetime.fromisoformat("2026-11-21T12:00:00+00:00")
PRICES = "/api/v1/assets/NASDAQ:AAPL/prices?range=3mo"


class Feed(FakePriceProvider):
    """A price provider whose failures, coverage and real-time flag are set by the test."""

    def __init__(self, name: str, data: pd.DataFrame, *, realtime: bool = False) -> None:
        super().__init__(data)
        self.name = name
        self.realtime = realtime
        self.available = True
        self.error: Exception | None = None
        self.first: str | None = None
        self.last: str | None = None

    async def get_bars(
        self, symbol: Symbol, interval: Interval, start: date, end: date
    ) -> PriceFrame:
        frame = await super().get_bars(symbol, interval, start, end)
        if self.error is not None:
            raise self.error
        return PriceFrame(
            symbol=symbol,
            provider_symbol=symbol.code,
            bars=frame.bars.loc[self.first : self.last],
            currency="USD",
            exchange_timezone="America/New_York",
            source=self.name,
            delayed_minutes=0 if self.realtime else 15,
            adjusted=True,
            realtime=self.realtime,
        )


@pytest.fixture
def clock() -> MutableClock:
    return MutableClock(OPEN)


@pytest.fixture
def primary(ohlcv: pd.DataFrame) -> Feed:
    return Feed("twelve_data", ohlcv, realtime=True)


@pytest.fixture
def backup(ohlcv: pd.DataFrame) -> Feed:
    return Feed("yfinance", ohlcv)


@pytest.fixture
def client(
    mocked: respx.MockRouter, primary: Feed, backup: Feed, clock: MutableClock
) -> Iterator[TestClient]:
    registry = ProviderRegistry([primary, backup], clock=clock)
    app = create_app(
        test_settings(price_cache_ttl_seconds=900), registry=registry, llm=FakeLLM(), clock=clock
    )
    with TestClient(app) as c:
        yield c


def _provenance(client: TestClient, url: str = PRICES) -> dict[str, Any]:
    response = client.get(url)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()["provenance"]
    return body


# ── selection ───────────────────────────────────────────


@pytest.mark.parametrize(
    ("overrides", "us", "bist"),
    [
        ({}, "yfinance", "yfinance"),
        ({"primary_market_provider": ""}, "yfinance", "yfinance"),
        ({"primary_market_provider": "eodhd"}, "yfinance", "yfinance"),  # no key
        ({"primary_market_provider": "twelve_data", "eodhd_api_key": "k"}, "yfinance", "yfinance"),
        ({"twelve_data_api_key": "k"}, "twelve_data>yfinance", "yfinance"),
        ({"eodhd_api_key": "k"}, "eodhd>yfinance", "yfinance"),
        ({"eodhd_api_key": "k", "twelve_data_api_key": "k"}, "twelve_data>yfinance", "yfinance"),
        (
            {
                "primary_market_provider": "EODHD ",
                "eodhd_api_key": "k",
                "twelve_data_api_key": "k",
            },
            "eodhd>yfinance",
            "yfinance",
        ),
        (
            {"eodhd_api_key": "k", "eodhd_bist_exchange": "is"},
            "eodhd>yfinance",
            "eodhd>yfinance",
        ),
        (
            {"primary_market_provider": "yfinance", "twelve_data_api_key": "k"},
            "yfinance",
            "yfinance",
        ),
        ({"eodhd_api_key": "", "twelve_data_api_key": ""}, "yfinance", "yfinance"),
    ],
)
async def test_provider_selection(overrides: dict[str, object], us: str, bist: str) -> None:
    settings = test_settings(**overrides)
    async with httpx.AsyncClient() as http:
        eodhd = build_eodhd_client(settings, http)
        registry = build_registry(settings, http, eodhd=eodhd)
    assert registry.price_provider_for(AAPL, Interval.D1).name == us
    assert registry.price_provider_for(THYAO, Interval.D1).name == bist
    assert registry.price_provider_for(AFT, Interval.D1).name == "tefas"


def test_unknown_primary_provider_is_rejected() -> None:
    with pytest.raises(ValueError, match="primary_market_provider"):
        test_settings(primary_market_provider="bloomberg")


# ── fallback ────────────────────────────────────────────


@pytest.mark.parametrize(
    "error",
    [
        RateLimitedError("quota"),
        ProviderUnavailableError("network"),
        SymbolNotFoundError("not covered"),
        KeyError("malformed payload"),
    ],
)
def test_user_never_sees_a_primary_failure(
    client: TestClient, primary: Feed, backup: Feed, error: Exception
) -> None:
    primary.error = error
    body = _provenance(client)
    assert (body["source"], body["provider_source"]) == ("yfinance", "Yahoo Finance")
    assert (body["is_realtime"], body["delayed_minutes"]) == (False, 15)
    assert (len(primary.calls), len(backup.calls)) == (1, 1)


def test_backup_is_not_asked_when_the_primary_answers(client: TestClient, backup: Feed) -> None:
    body = _provenance(client)
    assert (body["source"], body["provider_source"]) == ("twelve_data", "Twelve Data")
    assert body["is_realtime"] is True
    assert backup.calls == []


def test_error_is_reported_when_everything_fails(
    client: TestClient, primary: Feed, backup: Feed
) -> None:
    primary.error = RateLimitedError("quota")
    backup.error = ProviderUnavailableError("down")
    response = client.get(PRICES)
    assert (response.status_code, response.json()["error"]["code"]) == (503, "PROVIDER_UNAVAILABLE")


def test_unknown_symbol_is_still_404(client: TestClient) -> None:
    assert client.get("/api/v1/assets/NASDAQ:NOPE/prices").status_code == 404


async def test_request_problems_do_not_fall_back(primary: Feed, backup: Feed) -> None:
    primary.error = ValidationAppError("interval not meaningful")
    chain = ProviderChain([primary, backup])
    with pytest.raises(ValidationAppError):
        await chain.get_bars(AAPL, Interval.D1, date(2026, 10, 1), date(2026, 11, 20))
    assert backup.calls == []


async def _chain(primary: Feed, backup: Feed, now: datetime, start: date) -> PriceFrame:
    chain = ProviderChain([primary, backup], clock=lambda: now)
    return await chain.get_bars(AAPL, Interval.D1, start, date(2026, 11, 20))


async def test_plan_history_limit_falls_back(primary: Feed, backup: Feed) -> None:
    primary.first = "2025-11-21"  # a free plan returns one year
    frame = await _chain(primary, backup, CLOSED, date(2021, 11, 20))
    assert frame.source == "yfinance"


async def test_missing_session_falls_back_only_while_it_runs(primary: Feed, backup: Feed) -> None:
    primary.last = "2026-11-19"
    start = date(2026, 8, 20)
    assert (await _chain(primary, backup, OPEN, start)).source == "yfinance"
    assert (await _chain(primary, backup, CLOSED, start)).source == "twelve_data"
    opening = datetime.fromisoformat("2026-11-20T14:40:00+00:00")  # 10 minutes into the session
    assert (await _chain(primary, backup, opening, start)).source == "twelve_data"


@pytest.mark.parametrize("range_", ["1mo", "3mo", "6mo", "1y"])
@pytest.mark.parametrize(
    "now",
    [
        "2026-11-20T12:00:00+00:00",  # Friday 07:00 New York: before the opening bell
        "2026-11-20T14:40:00+00:00",  # 10 minutes into the session
        "2026-11-20T22:00:00+00:00",  # after the close
        "2026-11-22T12:00:00+00:00",  # Sunday
    ],
)
def test_a_bar_that_cannot_exist_yet_is_no_reason_to_fall_back(
    client: TestClient, primary: Feed, backup: Feed, clock: MutableClock, now: str, range_: str
) -> None:
    clock.now = datetime.fromisoformat(now)
    primary.last = "2026-11-19"
    body = _provenance(client, f"/api/v1/assets/NASDAQ:AAPL/prices?interval=1d&range={range_}")
    assert body["source"] == "twelve_data"
    assert backup.calls == []


async def test_young_listing_or_holiday_keeps_the_primary(primary: Feed, backup: Feed) -> None:
    for feed in (primary, backup):  # both lack the same data: nothing better exists
        feed.first, feed.last = "2026-06-01", "2026-11-19"
    frame = await _chain(primary, backup, OPEN, date(2021, 11, 20))
    assert (frame.source, len(primary.calls), len(backup.calls)) == ("twelve_data", 1, 1)


async def test_incomplete_primary_is_better_than_nothing(primary: Feed, backup: Feed) -> None:
    primary.last = "2026-11-19"
    backup.error = ProviderUnavailableError("down")
    assert (await _chain(primary, backup, OPEN, date(2026, 8, 20))).source == "twelve_data"


# ── freshness ───────────────────────────────────────────


def test_real_time_prices_are_reloaded_during_the_session(
    client: TestClient, primary: Feed, clock: MutableClock
) -> None:
    _provenance(client)
    clock.advance(seconds=50)
    _provenance(client)
    assert len(primary.calls) == 1
    clock.advance(seconds=20)
    assert _provenance(client)["fetched_at"].startswith("2026-11-20T18:01:10")
    assert len(primary.calls) == 2


def test_failed_reload_keeps_the_last_prices(
    client: TestClient, primary: Feed, backup: Feed, clock: MutableClock
) -> None:
    first = _provenance(client)
    clock.advance(seconds=90)
    primary.error = backup.error = ProviderUnavailableError("down")
    assert _provenance(client) == first


@pytest.mark.parametrize("now", [OPEN, CLOSED])
def test_primary_takes_over_again_after_a_pause(
    client: TestClient, primary: Feed, backup: Feed, clock: MutableClock, now: datetime
) -> None:
    clock.now = now
    primary.error, primary.available = RateLimitedError("quota"), False
    assert _provenance(client)["source"] == "yfinance"
    clock.advance(seconds=90)
    assert _provenance(client)["source"] == "yfinance"
    assert (len(primary.calls), len(backup.calls)) == (1, 1)  # still paused: cached

    primary.error, primary.available = None, True
    assert _provenance(client)["source"] == "twelve_data"


def test_primary_takes_over_again_when_the_session_bar_arrives(
    client: TestClient, primary: Feed, clock: MutableClock
) -> None:
    primary.last = "2026-11-19"
    assert _provenance(client)["source"] == "yfinance"
    primary.last = None
    clock.advance(seconds=50)
    assert _provenance(client)["source"] == "yfinance"
    clock.advance(seconds=20)
    assert _provenance(client)["source"] == "twelve_data"


@pytest.mark.parametrize("gap", ["symbol", "history"])
def test_lasting_fallback_is_not_retried_every_minute(
    client: TestClient, primary: Feed, clock: MutableClock, gap: str
) -> None:
    if gap == "symbol":  # not in the plan: only this symbol is refused
        primary.error = ProviderUnavailableError("plan does not include this symbol")
    else:
        primary.first = "2026-10-20"
    url = "/api/v1/assets/NASDAQ:AAPL/prices?range=1y"
    assert _provenance(client, url)["source"] == "yfinance"
    clock.advance(minutes=5)
    assert _provenance(client, url)["source"] == "yfinance"
    assert len(primary.calls) == 1


def test_closed_market_is_not_real_time_and_stays_cached(
    client: TestClient, primary: Feed, clock: MutableClock
) -> None:
    clock.now = CLOSED
    assert _provenance(client)["is_realtime"] is False
    clock.advance(minutes=10)
    _provenance(client)
    assert len(primary.calls) == 1


def test_watchlist_does_not_spend_quota_on_live_reloads(
    client: TestClient, primary: Feed, clock: MutableClock
) -> None:
    headers = {"X-Device-Id": "device-fallback-01"}
    client.post("/api/v1/watchlist", json={"symbol": "NASDAQ:AAPL"}, headers=headers)
    before = len(primary.calls)
    clock.advance(minutes=3)
    client.get("/api/v1/watchlist", headers=headers)
    assert len(primary.calls) == before


def test_analysis_carries_the_metadata(client: TestClient) -> None:
    body = client.get("/api/v1/assets/NASDAQ:AAPL/analysis").json()
    assert body["provenance"]["provider_source"] == "Twelve Data"
    assert body["provenance"]["is_realtime"] is True
    # Reports stored before the fields existed must stay readable.
    for key in ("provider_source", "is_realtime"):
        del body["provenance"][key]
    old = AnalysisReport.model_validate(body).provenance
    assert (old.provider_source, old.is_realtime) == (None, False)


# ── whole stack with mocked HTTP ────────────────────────


def _bars(n: int = 120) -> list[dict[str, str]]:
    days = pd.bdate_range(end="2026-11-20", periods=n)
    bar = {"open": "10", "high": "11", "low": "9", "close": "10.5", "volume": "100"}
    return [{"datetime": d.date().isoformat()} | bar for d in days]


class NoYahoo:
    """Stands in for the yfinance download."""

    def __init__(self, data: pd.DataFrame) -> None:
        self.data = data.rename(columns=str.capitalize)
        self.calls = 0

    def __call__(self, *_: object) -> tuple[pd.DataFrame, dict[str, Any]]:
        self.calls += 1
        return self.data, {"currency": "USD"}


@pytest.fixture
def yahoo(monkeypatch: pytest.MonkeyPatch, ohlcv: pd.DataFrame) -> NoYahoo:
    fake = NoYahoo(ohlcv)
    monkeypatch.setattr("app.providers.yfinance_provider.YFinancePriceProvider._download", fake)
    return fake


def _stack(settings: Settings, clock: MutableClock) -> TestClient:
    return TestClient(create_app(settings, llm=None, clock=clock))


def test_twelve_data_quota_falls_back_to_yahoo(
    mocked: respx.MockRouter, clock: MutableClock, yahoo: NoYahoo
) -> None:
    route = mocked.get("https://api.twelvedata.com/time_series")
    route.side_effect = [
        httpx.Response(200, json={"values": _bars(), "meta": {}, "status": "ok"}),
        httpx.Response(429, json={"code": 429, "message": "for the minute", "status": "error"}),
    ]
    with _stack(test_settings(twelve_data_api_key="k", price_cache_ttl_seconds=0), clock) as c:
        assert _provenance(c)["provider_source"] == "Twelve Data"
        assert _provenance(c)["provider_source"] == "Yahoo Finance"
        assert _provenance(c)["provider_source"] == "Yahoo Finance"
        assert (route.call_count, yahoo.calls) == (2, 2)  # paused: the third asked only Yahoo
        status = {p["name"]: p["status"] for p in c.get("/api/v1/health").json()["providers"]}
        assert (status["twelve_data"], status["yfinance"]) == ("degraded", "configured")


def test_without_keys_only_yahoo_is_used(
    mocked: respx.MockRouter, clock: MutableClock, yahoo: NoYahoo
) -> None:
    with _stack(test_settings(), clock) as c:
        body = _provenance(c)
    assert (body["source"], body["provider_source"]) == ("yfinance", "Yahoo Finance")
    assert (body["is_realtime"], yahoo.calls) == (False, 1)


def test_eodhd_news_joins_the_public_sources(
    mocked: respx.MockRouter, clock: MutableClock, yahoo: NoYahoo
) -> None:
    route = mocked.get("https://eodhd.com/api/news").respond(
        json=[
            {
                "date": (clock.now - timedelta(hours=1)).isoformat(),
                "title": "Apple unveils a licensed headline",
                "content": "Details.",
                "link": "https://www.example.com/licensed",
                "symbols": ["AAPL.US"],
            }
        ]
    )
    with _stack(test_settings(eodhd_api_key="k"), clock) as c:
        for _ in range(2):
            items = c.get("/api/v1/assets/NASDAQ:AAPL/news").json()["items"]
        assert "Apple unveils a licensed headline" in [i["title"] for i in items]
        assert len({i["source"] for i in items}) > 1
        assert route.call_count == 1


def test_eodhd_news_failure_leaves_the_other_sources(
    mocked: respx.MockRouter, clock: MutableClock, yahoo: NoYahoo
) -> None:
    mocked.get("https://eodhd.com/api/news").respond(402)
    with _stack(test_settings(eodhd_api_key="k"), clock) as c:
        response = c.get("/api/v1/assets/NASDAQ:AAPL/news")
    assert response.status_code == 200
    assert response.json()["items"]
