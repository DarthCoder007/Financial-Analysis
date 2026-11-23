"""Price and RSI alerts: endpoints, the background check and their way into /alerts."""

from collections.abc import Iterator
from datetime import date, datetime
from typing import Any

import pandas as pd
import pytest
import respx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.disclaimer import get_disclaimer
from app.core.errors import ProviderUnavailableError, RateLimitedError
from app.domain.symbols import Symbol
from app.main import create_app
from app.price_alerts import Reading, is_met, read_frame
from app.providers.base import PriceFrame
from app.providers.registry import ProviderRegistry
from app.schemas.common import Interval
from tests.conftest import FakePriceProvider, test_settings
from tests.integration.conftest import MutableClock

DEV = {"X-Device-Id": "device-alarm-0001"}
OTHER = {"X-Device-Id": "device-alarm-0002"}
URL = "/api/v1/price-alerts"
TRADING = datetime.fromisoformat("2026-11-20T10:00:00+00:00")  # Friday, BIST open


class TickProvider(FakePriceProvider):
    """80 flat daily bars at 100; `prices` sets the last one per symbol."""

    def __init__(self) -> None:
        idx = pd.bdate_range(end="2026-11-20", periods=80, tz="UTC", name="t")
        columns = ["open", "high", "low", "close", "volume"]
        super().__init__(pd.DataFrame(100.0, index=idx, columns=columns))
        self.prices: dict[str, float] = {}
        self.drop_last: set[str] = set()
        self.short: set[str] = set()
        self.errors: dict[str, Exception] = {}

    async def get_bars(
        self, symbol: Symbol, interval: Interval, start: date, end: date
    ) -> PriceFrame:
        frame = await super().get_bars(symbol, interval, start, end)
        if error := self.errors.get(symbol.canonical):
            raise error
        bars = frame.bars.copy()
        if symbol.canonical in self.prices:
            bars.loc[bars.index[-1], "close"] = self.prices[symbol.canonical]
        if symbol.canonical in self.drop_last:
            bars = bars.iloc[:-1]
        if symbol.canonical in self.short:
            bars = bars.iloc[-5:]
        return PriceFrame(
            symbol=symbol,
            provider_symbol=frame.provider_symbol,
            bars=bars,
            currency=frame.currency,
            exchange_timezone=frame.exchange_timezone,
            source=frame.source,
            delayed_minutes=15,
            adjusted=True,
        )


@pytest.fixture
def clock() -> MutableClock:
    return MutableClock(TRADING)


@pytest.fixture
def provider() -> TickProvider:
    return TickProvider()


@pytest.fixture
def client(
    mocked: respx.MockRouter, provider: TickProvider, clock: MutableClock
) -> Iterator[TestClient]:
    app = create_app(
        test_settings(price_alerts_max_items=3),
        registry=ProviderRegistry([provider]),
        llm=None,
        clock=clock,
    )
    with TestClient(app) as c:
        yield c


def add(
    client: TestClient,
    kind: str = "price_above",
    threshold: float = 110,
    *,
    symbol: str = "BIST:THYAO",
    headers: dict[str, str] = DEV,
) -> Any:
    return client.post(
        URL, json={"symbol": symbol, "kind": kind, "threshold": threshold}, headers=headers
    )


def items(client: TestClient, headers: dict[str, str] = DEV) -> Any:
    r = client.get(URL, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["items"]


def run(client: TestClient) -> int:
    """What the scheduler does: refresh prices, then check."""
    assert isinstance(client.app, FastAPI)
    assert client.portal is not None
    client.portal.call(client.app.state.watchlist_refresher.run)
    fired: int = client.portal.call(client.app.state.price_alert_service.check)
    return fired


def alerts(client: TestClient, headers: dict[str, str] = DEV) -> Any:
    return client.get("/api/v1/alerts", headers=headers).json()["items"]


def test_alert_lifecycle(client: TestClient, provider: TickProvider, clock: MutableClock) -> None:
    r = add(client)
    assert r.status_code == 200, r.text
    assert r.json()["max_items"] == 3
    assert r.json()["disclaimer"] == get_disclaimer()
    (alert,) = r.json()["items"]
    assert (alert["symbol"], alert["kind"]) == ("BIST:THYAO", "price_above")
    assert alert["threshold"] == 110
    assert (alert["currency"], alert["triggered_at"]) == ("TRY", None)

    provider.prices["BIST:THYAO"] = 109.99
    clock.advance(minutes=10)
    assert run(client) == 0
    assert alerts(client) == []

    provider.prices["BIST:THYAO"] = 110.0  # the symbol is on nobody's list, still refreshed
    clock.advance(minutes=10)
    assert run(client) == 1
    (found,) = alerts(client)
    assert (found["id"], found["kind"]) == (f"price-alert-{alert['id']}", "price_alert")
    assert (found["symbol"], found["direction"], found["triggers"]) == ("BIST:THYAO", "neutral", [])
    assert (found["in_watchlist"], found["in_portfolio"]) == (False, False)
    assert found["price_alert"]["triggered_value"] == 110.0
    assert found["price_alert"]["data_as_of"] == "2026-11-20T00:00:00Z"
    assert found["at"] == found["price_alert"]["triggered_at"] == "2026-11-20T10:20:00Z"

    clock.advance(minutes=10)
    assert run(client) == 0  # reported once
    assert [a["id"] for a in alerts(client)] == [found["id"]]
    assert items(client)[0]["triggered_value"] == 110.0
    clock.advance(hours=24)
    assert alerts(client) == []
    assert len(items(client)) == 1  # the list still shows it
    r = client.delete(f"{URL}/{alert['id']}", headers=DEV)
    assert r.json()["items"] == []
    assert client.delete(f"{URL}/{alert['id']}", headers=DEV).status_code == 200


def test_ids_are_never_reused(client: TestClient) -> None:
    first = add(client).json()["items"][0]["id"]
    client.delete(f"{URL}/{first}", headers=DEV)
    assert add(client).json()["items"][0]["id"] > first


def test_rsi_alerts(client: TestClient, provider: TickProvider, clock: MutableClock) -> None:
    assert add(client, "rsi_above", 70).status_code == 200  # flat prices: RSI 50
    assert add(client, "rsi_below", 30).status_code == 200
    provider.prices["BIST:THYAO"] = 101.0  # the only change is a gain
    clock.advance(minutes=10)
    assert run(client) == 1
    (found,) = alerts(client)
    assert found["price_alert"]["kind"] == "rsi_above"
    assert found["price_alert"]["triggered_value"] == 100.0
    waiting, triggered = items(client)
    assert (waiting["kind"], triggered["kind"]) == ("rsi_below", "rsi_above")


@pytest.mark.parametrize(
    ("kind", "threshold"),
    [("price_above", 100), ("price_above", 99), ("price_below", 100.0), ("rsi_below", 50)],
)
def test_condition_met_already(client: TestClient, kind: str, threshold: float) -> None:
    r = add(client, kind, threshold)
    assert r.status_code == 422
    details = r.json()["error"]["details"]
    assert details["reason"] == "already_met"
    assert details["current_value"] == (50 if kind == "rsi_below" else 100)
    assert items(client) == []


@pytest.mark.parametrize(
    ("kind", "threshold"),
    [
        ("price_above", 0),
        ("price_above", -5),
        ("price_above", 1e10),
        ("price_above", "NaN"),
        ("price_above", "Infinity"),
        ("rsi_below", 0.5),
        ("rsi_above", 99.5),
        ("rsi_above", 100),
        ("macd_cross", 5),
    ],
)
def test_invalid_input(client: TestClient, kind: str, threshold: Any) -> None:
    assert add(client, kind, threshold).status_code == 422


def test_unknown_assets(client: TestClient, provider: TickProvider) -> None:
    assert add(client, symbol="BIST:NOPE").json()["error"]["code"] == "SYMBOL_NOT_FOUND"
    assert add(client, symbol="THYAO").json()["error"]["code"] == "INVALID_SYMBOL"
    provider.errors["BIST:THYAO"] = ProviderUnavailableError("down")
    assert add(client).status_code == 503
    provider.short.add("BIST:GARAN")
    r = add(client, "rsi_below", 30, symbol="BIST:GARAN")
    assert r.json()["error"]["details"] == {"reason": "no_data"}
    assert add(client, "price_below", 90, symbol="BIST:GARAN").status_code == 200
    assert client.get(URL).status_code == 422  # no device id
    assert client.delete(f"{URL}/0", headers=DEV).status_code == 422
    assert client.delete(f"{URL}/99999999999999999999", headers=DEV).status_code == 422


def test_duplicates_and_limit(client: TestClient, provider: TickProvider) -> None:
    for _ in range(2):
        assert len(add(client).json()["items"]) == 1
    add(client, "price_below", 90)
    assert len(add(client, "rsi_below", 30).json()["items"]) == 3
    assert add(client).status_code == 200  # exists: not affected by the limit
    r = add(client, "rsi_above", 70)
    assert r.status_code == 422
    assert r.json()["error"]["details"] == {"max_items": 3, "list": "price_alerts"}
    provider.prices["BIST:THYAO"] = 111
    assert isinstance(client.app, FastAPI)
    client.app.state.price_service._cache.clear()
    assert run(client) == 1  # a triggered alert no longer counts
    assert add(client, "rsi_below", 20).status_code == 200


def test_devices_are_separate(
    client: TestClient, provider: TickProvider, clock: MutableClock
) -> None:
    alert_id = add(client).json()["items"][0]["id"]
    add(client, "price_below", 90, headers=OTHER)
    client.delete(f"{URL}/{alert_id}", headers=OTHER)
    assert [a["id"] for a in items(client)] == [alert_id]
    provider.prices["BIST:THYAO"] = 120
    clock.advance(minutes=10)
    assert run(client) == 1
    assert len(alerts(client)) == 1
    assert alerts(client, OTHER) == []


def test_older_bars_are_ignored(
    client: TestClient, provider: TickProvider, clock: MutableClock
) -> None:
    provider.prices["BIST:THYAO"] = 105
    add(client, "price_below", 102)
    provider.drop_last.add("BIST:THYAO")  # a fallback provider still at yesterday's 100
    clock.advance(minutes=10)
    assert run(client) == 0
    provider.drop_last.clear()
    provider.prices["BIST:THYAO"] = 101
    clock.advance(minutes=10)
    assert run(client) == 1


def test_failing_assets_do_not_block_others(
    client: TestClient, provider: TickProvider, clock: MutableClock
) -> None:
    for symbol in ("BIST:THYAO", "BIST:GARAN", "BIST:ASELS"):
        add(client, symbol=symbol)
        provider.prices[symbol] = 120
    provider.errors = {
        "BIST:ASELS": ProviderUnavailableError("down"),
        "BIST:GARAN": ValueError("broken series"),
    }
    clock.advance(minutes=20)
    assert isinstance(client.app, FastAPI)
    client.app.state.price_service._cache.clear()
    assert client.portal is not None
    check = client.app.state.price_alert_service.check
    assert client.portal.call(check) == 1
    provider.errors = {"BIST:GARAN": RateLimitedError("slow down")}
    client.portal.call(check)
    waiting = {a["symbol"] for a in items(client) if a["triggered_at"] is None}
    assert "BIST:GARAN" in waiting
    provider.errors = {}
    client.portal.call(check)
    assert all(a["triggered_at"] for a in items(client))


def test_triggered_alerts_are_pruned(
    client: TestClient, provider: TickProvider, clock: MutableClock
) -> None:
    add(client)
    add(client, "price_below", 50)
    provider.prices["BIST:THYAO"] = 120
    clock.advance(minutes=10)
    run(client)
    clock.advance(days=31)
    assert isinstance(client.app, FastAPI)
    assert client.portal is not None
    client.portal.call(client.app.state.price_alert_service.prune)
    assert [a["kind"] for a in items(client)] == ["price_below"]


def test_condition_rules() -> None:
    assert is_met("price_above", 10, 10)
    assert not is_met("price_above", 10, 9.99)
    assert is_met("rsi_below", 30, 30)
    assert not is_met("rsi_below", 30, 30.01)
    reading = Reading(at=TRADING, price=5, rsi=None)
    assert (reading.value("price_below"), reading.value("rsi_below")) == (5, None)


def test_empty_frame() -> None:
    frame = PriceFrame(
        symbol=Symbol.__new__(Symbol),
        provider_symbol="x",
        bars=pd.DataFrame({"close": [float("nan")]}, index=pd.DatetimeIndex([TRADING])),
        currency="TRY",
        exchange_timezone=None,
        source="fake",
        delayed_minutes=None,
        adjusted=True,
    )
    assert read_frame(frame) is None
