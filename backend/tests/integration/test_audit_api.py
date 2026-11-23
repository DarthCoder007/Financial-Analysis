"""The audit job and GET /radar/performance."""

import asyncio
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pandas as pd
import pytest
import respx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.disclaimer import get_disclaimer
from app.core.errors import ProviderUnavailableError, RateLimitedError
from app.db.models import AnalysisReportRow, RadarSignalRow, SignalOutcomeRow
from app.domain.symbols import Symbol
from app.main import create_app
from app.news.scheduler import build_scheduler
from app.providers.base import PriceFrame
from app.providers.registry import ProviderRegistry
from app.schemas.common import Interval
from tests.conftest import FakePriceProvider, test_settings
from tests.integration.conftest import MutableClock

URL = "/api/v1/radar/performance"
THYAO, GARAN, AAPL = "BIST:THYAO", "BIST:GARAN", "NASDAQ:AAPL"
DETECTED = datetime(2026, 11, 2, 10, 0, tzinfo=UTC)  # Monday, BIST trading
NOW = datetime(2026, 11, 20, 22, 0, tzinfo=UTC)  # both horizons are over


class RisingProvider(FakePriceProvider):
    """+1% a day in every series (with noise up to September); `errors` per canonical symbol."""

    def __init__(self) -> None:
        index = pd.bdate_range(end="2026-11-20", periods=700, tz="UTC", name="t")
        close = pd.Series([100 * 1.01**i for i in range(700)], index=index)
        noise = [1 + 0.004 * (-1) ** i for i in range(700)]  # reports need a volatility
        close = close.where(close.index >= pd.Timestamp("2026-10-01", tz="UTC"), close * noise)
        super().__init__(
            pd.DataFrame(
                {"open": close, "high": close, "low": close, "close": close, "volume": 1e6}
            )
        )
        self.errors: dict[str, Exception] = {}

    async def get_bars(
        self, symbol: Symbol, interval: Interval, start: date, end: date
    ) -> PriceFrame:
        frame = await super().get_bars(symbol, interval, start, end)
        if error := self.errors.get(symbol.canonical):
            raise error
        return frame


@pytest.fixture
def provider() -> RisingProvider:
    return RisingProvider()


@pytest.fixture
def clock() -> MutableClock:
    return MutableClock(NOW)


@pytest.fixture
def client(
    mocked: respx.MockRouter, provider: RisingProvider, clock: MutableClock
) -> Iterator[TestClient]:
    app = create_app(test_settings(), registry=ProviderRegistry([provider]), llm=None, clock=clock)
    with TestClient(app) as c:
        yield c


def _app(client: TestClient) -> FastAPI:
    assert isinstance(client.app, FastAPI)
    return client.app


def store(client: TestClient, *rows: Any) -> None:
    sessionmaker = _app(client).state.audit_service._repo._sessionmaker

    async def add() -> None:
        async with sessionmaker() as session, session.begin():
            session.add_all(rows)

    assert client.portal is not None
    client.portal.call(add)


def run(client: TestClient) -> int:
    assert client.portal is not None
    stored: int = client.portal.call(_app(client).state.audit_service.run)
    return stored


def signal(
    symbol: str = THYAO,
    direction: str = "bullish",
    *,
    at: datetime = DETECTED,
    setups: list[str] | None = None,
    detected: list[str] | None = None,
    ended: bool = False,
) -> RadarSignalRow:
    flags = setups or ["technical"]
    return RadarSignalRow(
        symbol=symbol,
        market=symbol.split(":")[0],
        direction=direction,
        priority=1,
        technical_news="technical_news" in flags,
        technical="technical" in flags,
        catalyst="catalyst" in flags,
        detected_setups=detected,
        triggers=[],
        catalysts=[],
        fingerprint="x",
        summary="s",
        summary_context="c",
        summary_attempts=0,
        rules_version="radar.v2",
        detected_at=at,
        alert_at=at,
        last_seen_at=at,
        ended_at=at + timedelta(hours=1) if ended else None,
    )


def report(
    scenario: str = "bullish",
    *,
    horizon: str = "short",
    at: datetime = DETECTED,
    regime: str | None = "bull",
    priced: bool = True,
) -> AnalysisReportRow:
    return AnalysisReportRow(
        symbol=THYAO,
        horizon=horizon,
        generated_at=at,
        expires_at=at,
        data_as_of=at if priced else None,
        last_price=100 if priced else None,
        dominant_scenario=scenario,
        confidence="low",
        mode="rules",
        scoring_version="composite.v3",
        disclaimer_version="v1",
        payload={"market_regime": {"kind": regime, "name": "x"} if regime else None},
    )


def get(client: TestClient) -> Any:
    r = client.get(URL)
    assert r.status_code == 200, r.text
    return r.json()


def group(rows: list[dict[str, Any]], key: str, value: str) -> dict[str, Any]:
    found: dict[str, Any] = next(r["stats"] for r in rows if r[key] == value)
    return found


def test_empty(client: TestClient) -> None:
    body = get(client)
    assert [h["sessions"] for h in body["horizons"]] == [5, 10]
    empty = {"samples": 0, "hits": 0, "hit_rate": None, "average_return": None}
    assert body["horizons"][0]["overall"] == {**empty, "sufficient": False}
    assert [s["setup"] for s in body["horizons"][0]["by_setup"]] == [
        "technical_news",
        "technical",
        "catalyst",
    ]
    assert [r["regime"] for r in body["horizons"][0]["by_regime"]] == [
        "bull",
        "sideways",
        "bear_volatile",
        "unknown",
    ]
    assert (body["pending_signals"], body["next_result_on"], body["evaluated_at"]) == (
        0,
        None,
        None,
    )
    assert (body["min_samples"], body["disclaimer"]) == (20, get_disclaimer())


def test_outcomes_by_setup_and_regime(client: TestClient) -> None:
    store(
        client,
        signal(THYAO, "bullish", setups=["technical_news", "technical"], ended=True),
        signal(GARAN, "bearish", setups=["catalyst"]),
        signal(AAPL, "neutral", setups=["catalyst"]),  # claims nothing
    )
    assert run(client) == 4  # two signals, two horizons
    five, ten = get(client)["horizons"]
    assert five["overall"]["samples"] == 2
    assert five["overall"]["hits"] == 1
    assert five["overall"]["hit_rate"] == 0.5
    assert five["overall"]["average_return"] == 0  # +5.1% and -5.1% in their directions

    technical = group(five["by_setup"], "setup", "technical")
    assert (technical["samples"], technical["hit_rate"]) == (1, 1.0)
    assert technical["average_return"] == pytest.approx(1.01**5 - 1, abs=1e-6)
    assert technical["sufficient"] is False
    # A signal with two setups counts in both.
    assert group(five["by_setup"], "setup", "technical_news")["samples"] == 1
    wrong = group(five["by_setup"], "setup", "catalyst")
    assert (wrong["samples"], wrong["hit_rate"]) == (1, 0.0)
    assert wrong["average_return"] == pytest.approx(1 - 1.01**5, abs=1e-6)
    assert group(five["by_regime"], "regime", "bull")["samples"] == 2  # a rising benchmark
    assert group(ten["by_setup"], "setup", "technical")["average_return"] == pytest.approx(
        1.01**10 - 1, abs=1e-6
    )


def test_the_job_is_idempotent_and_cheap(client: TestClient, provider: RisingProvider) -> None:
    store(client, signal())
    assert run(client) == 2
    calls = len(provider.calls)
    assert run(client) == 0
    assert len(provider.calls) == calls


def test_nothing_is_loaded_before_the_first_result_can_exist(
    client: TestClient, provider: RisingProvider, clock: MutableClock
) -> None:
    clock.now = datetime(2026, 11, 8, 12, 0, tzinfo=UTC)  # Sunday: four sessions later
    store(client, signal(), report())
    assert run(client) == 0
    assert provider.calls == []
    body = get(client)
    assert (body["pending_signals"], body["pending_reports"]) == (1, 1)
    assert body["next_result_on"] == "2026-11-09"
    assert body["evaluated_at"] == "2026-11-08T12:00:00Z"

    clock.now = datetime(2026, 11, 9, 20, 0, tzinfo=UTC)
    assert run(client) == 2  # five sessions of both; ten are still open
    body = get(client)
    assert (body["pending_signals"], body["pending_reports"]) == (0, 0)
    assert [h["overall"]["samples"] for h in body["horizons"]] == [1, 0]
    assert body["since"] == "2026-11-02T10:00:00Z"


def test_setups_are_those_of_the_first_detection(client: TestClient) -> None:
    """News that arrives days later must not turn an old breakout into a confirmed setup."""
    store(client, signal(setups=["technical_news", "technical"], detected=["technical"]))
    run(client)
    five = get(client)["horizons"][0]
    assert group(five["by_setup"], "setup", "technical")["samples"] == 1
    assert group(five["by_setup"], "setup", "technical_news")["samples"] == 0


def test_reports(client: TestClient) -> None:
    store(
        client,
        report("bullish"),
        report("bearish", at=DETECTED + timedelta(hours=1)),  # same session: not counted
        report("bearish", at=DETECTED + timedelta(days=1), regime="sideways"),
        report("bullish", horizon="medium"),
        report("base", at=DETECTED + timedelta(days=2), priced=False),
        report("base", at=DETECTED + timedelta(days=3), regime=None),
    )
    assert run(client) == 6
    five = get(client)["reports"][0]
    assert five["overall"]["samples"] == 3
    assert five["overall"]["hits"] == 1
    assert group(five["by_scenario"], "scenario", "bullish")["hit_rate"] == 1.0
    assert group(five["by_scenario"], "scenario", "bearish")["hit_rate"] == 0.0
    assert group(five["by_regime"], "regime", "bull")["samples"] == 1
    assert group(five["by_regime"], "regime", "sideways")["samples"] == 1
    assert group(five["by_regime"], "regime", "unknown")["samples"] == 1


def test_unavailable_prices_are_tried_again(client: TestClient, provider: RisingProvider) -> None:
    provider.errors[THYAO] = ProviderUnavailableError("down")
    store(client, signal(THYAO), signal(GARAN))
    assert run(client) == 2
    assert get(client)["pending_signals"] == 1
    provider.errors.clear()
    assert run(client) == 2
    assert get(client)["pending_signals"] == 0


def test_a_throttled_provider_is_left_alone(client: TestClient, provider: RisingProvider) -> None:
    symbols = [THYAO, GARAN, "BIST:AKBNK", "BIST:ISCTR", "BIST:SISE", "BIST:KCHOL", "BIST:ASELS"]
    provider.errors = {s: RateLimitedError("slow down") for s in symbols}
    store(client, *(signal(s) for s in symbols))
    assert run(client) == 0
    assert len(provider.calls) <= 3  # the ones already in flight


def test_outcomes_survive_the_signal(client: TestClient, clock: MutableClock) -> None:
    store(client, signal(ended=True))
    run(client)
    scanner = _app(client).state.radar_scanner
    assert client.portal is not None
    clock.advance(days=400)
    assert client.portal.call(scanner.prune) == 1
    assert get(client)["horizons"][0]["overall"]["samples"] == 1
    # SQLite gives the freed id to the next signal: it is audited all the same.
    store(client, signal(at=clock.now - timedelta(days=21)))
    assert get(client)["pending_signals"] == 1


def test_enough_samples(client: TestClient) -> None:
    store(client, *(signal(at=DETECTED - timedelta(days=i), ended=True) for i in range(20)))
    run(client)
    overall = get(client)["horizons"][0]["overall"]
    assert (overall["samples"], overall["sufficient"]) == (20, True)


def test_rows_keep_the_evidence(client: TestClient) -> None:
    store(client, signal())
    run(client)
    assert client.portal is not None
    rows: list[SignalOutcomeRow] = client.portal.call(
        _app(client).state.audit_service._repo.outcomes
    )
    row = min(rows, key=lambda r: r.horizon)
    assert (row.entry_date, row.exit_date) == (date(2026, 11, 2), date(2026, 11, 9))
    assert (row.audit_version, row.rules_version) == ("audit.v1", "radar.v2")


def test_job_is_scheduled_once_a_night(client: TestClient) -> None:
    state = _app(client).state
    settings: Settings = state.settings

    async def jobs() -> dict[str, Any]:
        scheduler = build_scheduler(state.news_service, settings, audit=state.audit_service)
        return {j.id: j.trigger for j in scheduler.get_jobs()}

    found = asyncio.run(jobs())
    assert "hour='1', minute='15'" in str(found["signal_audit"])
    assert "signal_audit_catch_up" in found
