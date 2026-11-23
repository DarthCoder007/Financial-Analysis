"""GET /assets/{symbol}/prices?range=1d: bars and reference figures of the last trading day."""

from collections.abc import Iterator
from datetime import date, datetime
from typing import Any

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.core.disclaimer import get_disclaimer
from app.core.errors import ProviderUnavailableError, SymbolNotFoundError
from app.domain.symbols import Symbol
from app.main import create_app
from app.providers.base import PriceFrame
from app.providers.registry import ProviderRegistry
from app.schemas.common import Interval
from tests.conftest import FakePriceProvider, make_ohlcv, test_settings
from tests.integration.conftest import MutableClock

URL = "/api/v1/assets/BIST:THYAO/prices"
TRADING = datetime.fromisoformat("2026-11-20T10:00:00+00:00")  # Friday 13:00 in Istanbul


class IntradayProvider(FakePriceProvider):
    def __init__(self) -> None:
        super().__init__(make_ohlcv())
        self.errors: dict[Interval, Exception] = {}
        base = float(self.data["close"].iloc[-2])
        self.minutes = {
            Interval.M5: self._session(base, "5min", 36),
            Interval.M15: self._session(base, "15min", 12),
        }

    def _session(self, base: float, freq: str, n: int) -> pd.DataFrame:
        days = []
        for day, start in (("2026-11-19", base - 1), ("2026-11-20", base)):
            index = pd.date_range(f"{day} 07:00", periods=n, freq=freq, tz="UTC", name="t")
            close = pd.Series([start + i * 0.01 for i in range(n)], index=index)
            days.append(
                pd.DataFrame(
                    {
                        "open": close,
                        "high": close + 0.05,
                        "low": close - 0.05,
                        "close": close,
                        "volume": 1000.0,
                    }
                )
            )
        return pd.concat(days)

    async def get_bars(
        self, symbol: Symbol, interval: Interval, start: date, end: date
    ) -> PriceFrame:
        if interval not in self.minutes:
            frame = await super().get_bars(symbol, interval, start, end)
            if error := self.errors.get(interval):
                raise error
            return frame
        self.calls.append((symbol.canonical, interval, start, end))
        if error := self.errors.get(interval):
            raise error
        return PriceFrame(
            symbol=symbol,
            provider_symbol=f"{symbol.code}.IS",
            bars=self.minutes[interval],
            currency="TRY",
            exchange_timezone="Europe/Istanbul",
            source=self.name,
            delayed_minutes=15,
            adjusted=True,
        )

    def requests(self, interval: Interval) -> int:
        return sum(1 for c in self.calls if c[1] is interval)


@pytest.fixture
def provider() -> IntradayProvider:
    return IntradayProvider()


@pytest.fixture
def clock() -> MutableClock:
    return MutableClock(TRADING)


@pytest.fixture
def client(provider: IntradayProvider, clock: MutableClock) -> Iterator[TestClient]:
    app = create_app(
        test_settings(price_cache_ttl_seconds=900, price_realtime_ttl_seconds=60),
        registry=ProviderRegistry([provider]),
        clock=clock,
    )
    with TestClient(app) as c:
        yield c


def session(client: TestClient, **params: str) -> Any:
    r = client.get(URL, params={"range": "1d", **params})
    assert r.status_code == 200, r.text
    return r.json()


def test_last_trading_day(client: TestClient, provider: IntradayProvider) -> None:
    body = session(client)
    assert (body["range"], body["interval"], len(body["bars"])) == ("1d", "5m", 36)
    assert body["bars"][0]["t"] == "2026-11-20T07:00:00Z"
    assert body["disclaimer"] == get_disclaimer()

    frame, daily = provider.minutes[Interval.M5], provider.data
    last, previous = float(frame["close"].iloc[-1]), float(daily["close"].iloc[-2])
    context = body["intraday"]
    assert (context["session_date"], context["session_open"]) == ("2026-11-20", True)
    assert context["last_price"] == pytest.approx(last, abs=1e-4)
    assert context["previous_close"] == pytest.approx(previous, abs=1e-4)
    assert context["change"] == pytest.approx(last / previous - 1, abs=1e-5)
    # Equal volumes: the mean of the typical prices.
    assert context["intraday_vwap"] == pytest.approx(previous + 0.175, abs=1e-3)
    assert context["day_low"] <= previous < last <= context["day_high"]
    assert context["support"]["distance"] < 0 < context["resistance"]["distance"]
    assert context["support"]["price"] < last < context["resistance"]["price"]

    # No indicator warm-up: 12 days of minute bars, and the daily window lists already use.
    starts = {c[1]: c[2] for c in provider.calls}
    assert starts[Interval.M5] == date(2026, 11, 8)
    assert starts[Interval.D1] > date(2026, 1, 1)


def test_minute_bars_are_cached_for_a_minute(
    client: TestClient, provider: IntradayProvider, clock: MutableClock
) -> None:
    session(client)
    clock.advance(seconds=59)
    session(client)
    assert provider.requests(Interval.M5) == 1
    clock.advance(seconds=2)
    session(client)
    assert provider.requests(Interval.M5) == 2
    assert provider.requests(Interval.D1) == 1  # the reference levels move once a day


def test_a_closed_session_is_not_reloaded_every_minute(
    client: TestClient, provider: IntradayProvider, clock: MutableClock
) -> None:
    clock.advance(hours=10)
    body = session(client)
    clock.advance(minutes=5)
    session(client)
    assert provider.requests(Interval.M5) == 1
    # After the close the official price (closing auction included) is the last one.
    assert body["intraday"]["session_open"] is False
    assert body["intraday"]["last_price"] == pytest.approx(
        float(provider.data["close"].iloc[-1]), abs=1e-4
    )


def test_quarter_hours_when_there_are_no_five_minute_bars(
    client: TestClient, provider: IntradayProvider
) -> None:
    provider.errors[Interval.M5] = SymbolNotFoundError("no 5m bars")
    body = session(client)
    assert (body["interval"], len(body["bars"])) == ("15m", 12)


def test_an_outage_is_not_hidden(client: TestClient, provider: IntradayProvider) -> None:
    provider.errors[Interval.M5] = ProviderUnavailableError("down")
    r = client.get(URL, params={"range": "1d"})
    assert (r.status_code, r.json()["error"]["code"]) == (503, "PROVIDER_UNAVAILABLE")
    assert provider.requests(Interval.M15) == 0


def test_the_chart_survives_without_daily_bars(
    client: TestClient, provider: IntradayProvider
) -> None:
    provider.errors[Interval.D1] = ProviderUnavailableError("down")
    context = session(client)["intraday"]
    assert context["support"] is None
    assert context["resistance"] is None
    previous = float(provider.minutes[Interval.M5]["close"].iloc[35])
    assert context["previous_close"] == pytest.approx(previous, abs=1e-4)


def test_an_index_has_no_vwap(client: TestClient, provider: IntradayProvider) -> None:
    provider.minutes[Interval.M5]["volume"] = 0.0
    assert session(client)["intraday"]["intraday_vwap"] is None


def test_funds_have_no_intraday_chart(client: TestClient, provider: IntradayProvider) -> None:
    r = client.get("/api/v1/assets/TEFAS:AFT/prices", params={"range": "1d"})
    assert (r.status_code, r.json()["error"]["code"]) == (422, "MARKET_NOT_SUPPORTED")
    assert provider.calls == []


@pytest.mark.parametrize(
    "query",
    ["range=1d&interval=1h", "range=1d&interval=1wk", "range=1mo&interval=5m"],
)
def test_impossible_combinations(client: TestClient, query: str) -> None:
    r = client.get(f"{URL}?{query}")
    assert (r.status_code, r.json()["error"]["code"]) == (422, "VALIDATION_ERROR")


def test_indicators_have_no_intraday_range(client: TestClient) -> None:
    r = client.get("/api/v1/assets/BIST:THYAO/indicators", params={"range": "1d"})
    assert (r.status_code, r.json()["error"]["code"]) == (422, "VALIDATION_ERROR")


def test_other_ranges_are_unchanged(client: TestClient) -> None:
    body = client.get(URL, params={"range": "1mo"}).json()
    assert body["intraday"] is None
    week = client.get(URL, params={"range": "1wk"}).json()
    assert [b["t"][:10] for b in week["bars"]] == [f"2026-11-{d}" for d in (16, 17, 18, 19, 20)]
