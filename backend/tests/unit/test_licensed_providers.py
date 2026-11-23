"""EODHD and Twelve Data adapters against mocked responses (shapes taken from the live APIs)."""

import logging
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx
import pytest
import respx
import structlog
import structlog.testing

from app.core.errors import (
    AppError,
    MarketNotSupportedError,
    ProviderUnavailableError,
    RateLimitedError,
    SymbolNotFoundError,
)
from app.core.logging import configure_logging
from app.domain.symbols import parse_symbol
from app.news.collectors.eodhd import EodhdNewsCollector, parse_news
from app.providers.eodhd import BASE_URL as EODHD
from app.providers.eodhd import EodhdClient, EodhdPriceProvider
from app.providers.licensed import LONG_PAUSE, MINUTE_QUOTA_PAUSE, NETWORK_PAUSE
from app.providers.twelve_data import BASE_URL as TWELVE
from app.providers.twelve_data import TwelveDataPriceProvider
from app.schemas.common import Interval

AAPL, MU = parse_symbol("NASDAQ:AAPL"), parse_symbol("NASDAQ:MU")
BRK, THYAO = parse_symbol("NYSE:BRK.B"), parse_symbol("BIST:THYAO")
START, END = date(2026, 11, 18), date(2026, 11, 20)
KEY = "secret-key-123"


class Monotonic:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
async def http() -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient() as client:
        yield client


@pytest.fixture
def mono() -> Monotonic:
    return Monotonic()


def _twelve(http: httpx.AsyncClient, mono: Monotonic) -> TwelveDataPriceProvider:
    provider = TwelveDataPriceProvider(http, api_key=KEY, timeout_seconds=1, backoff_seconds=0)
    provider._http._monotonic = mono
    return provider


def _client(http: httpx.AsyncClient, mono: Monotonic, bist: str = "") -> EodhdClient:
    client = EodhdClient(
        http, api_key=KEY, timeout_seconds=1, backoff_seconds=0, bist_exchange=bist
    )
    client.http._monotonic = mono
    return client


def _eodhd(
    http: httpx.AsyncClient, mono: Monotonic, now: str = "2026-11-21T12:00:00+00:00"
) -> EodhdPriceProvider:
    return EodhdPriceProvider(_client(http, mono), clock=lambda: datetime.fromisoformat(now))


# ── Twelve Data ─────────────────────────────────────────


def _td(values: list[dict[str, Any]]) -> dict[str, Any]:
    meta = {"symbol": "AAPL", "currency": "USD", "exchange_timezone": "America/New_York"}
    return {"meta": meta, "values": values, "status": "ok"}


def _td_bar(when: str, close: str = "342.56000", **extra: Any) -> dict[str, Any]:
    bar = {"datetime": when, "open": "343", "high": "345.1", "low": "340.5", "close": close}
    return bar | {"volume": "80464200"} | extra


async def test_twelve_data_daily(http: httpx.AsyncClient, mono: Monotonic) -> None:
    with respx.mock as router:
        route = router.get(f"{TWELVE}/time_series").respond(
            json=_td(
                [
                    _td_bar("2026-11-19", "349.2"),
                    _td_bar("2026-11-18", "352.4"),
                    _td_bar("2026-11-20", volume=None),
                    _td_bar("2026-11-17"),  # before the window
                    _td_bar("2026-11-20", "not a number"),
                ]
            )
        )
        frame = await _twelve(http, mono).get_bars(AAPL, Interval.D1, START, END)

    request = route.calls.last.request
    params = request.url.params
    assert request.headers["authorization"] == f"apikey {KEY}"
    assert KEY not in str(request.url)
    assert (params["symbol"], params["exchange"], params["interval"]) == ("AAPL", "NASDAQ", "1day")
    assert (params["start_date"], params["end_date"]) == ("2026-11-18", "2026-11-21")
    assert (params["adjust"], params["order"]) == ("all", "ASC")
    assert [t.isoformat()[:10] for t in frame.bars.index] == [
        "2026-11-18",
        "2026-11-19",
        "2026-11-20",
    ]
    assert list(frame.bars.columns) == ["open", "high", "low", "close", "volume"]
    assert frame.bars["close"].tolist() == [352.4, 349.2, 342.56]
    assert frame.bars["volume"].isna().tolist() == [False, False, True]
    assert (frame.source, frame.realtime, frame.delayed_minutes) == ("twelve_data", True, 0)
    assert (frame.name, frame.currency, frame.adjusted) == ("Apple Inc.", "USD", True)


async def test_twelve_data_hourly_bars_are_utc_instants(
    http: httpx.AsyncClient, mono: Monotonic
) -> None:
    with respx.mock as router:
        route = router.get(f"{TWELVE}/time_series").respond(
            json=_td([_td_bar("2026-11-20 14:30:00"), _td_bar("2026-11-20 20:30:00")])
        )
        frame = await _twelve(http, mono).get_bars(AAPL, Interval.H1, START, END)
    assert route.calls.last.request.url.params["timezone"] == "UTC"
    assert [t.isoformat() for t in frame.bars.index] == [
        "2026-11-20T14:30:00+00:00",
        "2026-11-20T20:30:00+00:00",
    ]


@pytest.mark.parametrize(("interval", "name"), [(Interval.M5, "5min"), (Interval.M15, "15min")])
async def test_twelve_data_minute_bars(
    http: httpx.AsyncClient, mono: Monotonic, interval: Interval, name: str
) -> None:
    with respx.mock as router:
        route = router.get(f"{TWELVE}/time_series").respond(
            json=_td([_td_bar("2026-11-20 14:30:00"), _td_bar("2026-11-20 14:45:00")])
        )
        frame = await _twelve(http, mono).get_bars(AAPL, interval, START, END)
    assert route.calls.last.request.url.params["interval"] == name
    assert frame.bars.index[-1].isoformat() == "2026-11-20T14:45:00+00:00"


async def test_weekly_bars_are_aggregated_on_mondays(
    http: httpx.AsyncClient, mono: Monotonic
) -> None:
    with respx.mock as router:
        route = router.get(f"{TWELVE}/time_series").respond(
            json=_td(
                [
                    _td_bar("2026-11-09", "10", open="9", high="11", low="8"),
                    _td_bar("2026-11-13", "14", open="10", high="15", low="9"),
                    _td_bar("2026-11-17", "16", open="14", high="17", low="13"),
                ]
            )
        )
        frame = await _twelve(http, mono).get_bars(AAPL, Interval.W1, date(2026, 11, 9), END)
    assert route.calls.last.request.url.params["start_date"] == "2026-11-09"
    assert [t.date() for t in frame.bars.index] == [date(2026, 11, 9), date(2026, 11, 16)]
    assert frame.bars.iloc[0].tolist() == [9, 15, 8, 14, 2 * 80464200]


async def test_twelve_data_name_is_looked_up_once(http: httpx.AsyncClient, mono: Monotonic) -> None:
    provider = _twelve(http, mono)
    found = [
        {"symbol": "MU", "instrument_name": "Micron - CEDEAR", "exchange": "BCBA"},
        {"symbol": "MU", "instrument_name": "Micron Technology Inc.", "exchange": "NASDAQ"},
    ]
    with respx.mock as router:
        router.get(f"{TWELVE}/time_series").respond(json=_td([_td_bar("2026-11-20")]))
        search = router.get(f"{TWELVE}/symbol_search").respond(json={"data": found, "status": "ok"})
        first = await provider.get_bars(MU, Interval.D1, START, END)
        second = await provider.get_bars(MU, Interval.D1, START, END)
    assert first.name == second.name == "Micron Technology Inc."
    assert search.call_count == 1


def test_twelve_data_symbols(http: httpx.AsyncClient, mono: Monotonic) -> None:
    provider = _twelve(http, mono)
    assert provider.provider_symbol(BRK) == "BRK.B"
    assert not provider.supports(THYAO, Interval.D1)
    with pytest.raises(MarketNotSupportedError):
        provider.provider_symbol(THYAO)


@pytest.mark.parametrize(
    ("status", "code", "message", "error", "pause"),
    [
        (429, 429, "run out of API credits for the current minute", RateLimitedError, 60.0),
        (429, 429, "run out of API credits for the day", RateLimitedError, LONG_PAUSE),
        (200, 429, "errors may come with HTTP 200", RateLimitedError, MINUTE_QUOTA_PAUSE),
        (401, 401, "apikey parameter is incorrect", ProviderUnavailableError, LONG_PAUSE),
        (400, 400, "No data is available on the specified dates", SymbolNotFoundError, 0),
        (404, 404, "symbol not found", SymbolNotFoundError, 0),
    ],
)
async def test_twelve_data_errors(
    http: httpx.AsyncClient,
    mono: Monotonic,
    status: int,
    code: int,
    message: str,
    error: type[AppError],
    pause: float,
) -> None:
    provider = _twelve(http, mono)
    body = {"code": code, "message": message, "status": "error"}
    with respx.mock as router:
        route = router.get(f"{TWELVE}/time_series").respond(status, json=body)
        with pytest.raises(error):
            await provider.get_bars(AAPL, Interval.D1, START, END)
        assert route.call_count == 1  # throttling is never retried
        assert provider.available is (pause == 0)
        if pause:  # no request at all until the pause is over
            mono.now += pause - 1
            with pytest.raises(error):
                await provider.get_bars(MU, Interval.D1, START, END)
            assert route.call_count == 1
            mono.now += 2
            assert provider.available
            with pytest.raises(error):
                await provider.get_bars(AAPL, Interval.D1, START, END)
            assert route.call_count == 2


async def test_symbol_outside_the_plan_pauses_only_that_symbol(
    http: httpx.AsyncClient, mono: Monotonic
) -> None:
    provider = _twelve(http, mono)
    denied = {"code": 403, "message": "upgrade required", "status": "error"}
    with respx.mock as router:
        route = router.get(f"{TWELVE}/time_series")
        route.side_effect = [
            httpx.Response(403, json=denied),
            httpx.Response(200, json=_td([_td_bar("2026-11-20")])),
        ]
        for _ in range(2):
            with pytest.raises(ProviderUnavailableError):
                await provider.get_bars(MU, Interval.D1, START, END)
        frame = await provider.get_bars(AAPL, Interval.D1, START, END)
    assert (route.call_count, len(frame.bars), provider.available) == (2, 1, True)


@pytest.mark.parametrize("failure", [httpx.ConnectTimeout("slow"), httpx.Response(502)])
async def test_network_errors_pause_briefly(
    http: httpx.AsyncClient, mono: Monotonic, failure: Exception | httpx.Response
) -> None:
    provider = _twelve(http, mono)
    with respx.mock as router:
        route = router.get(f"{TWELVE}/time_series").mock(side_effect=lambda _: _raise(failure))
        with pytest.raises(ProviderUnavailableError):
            await provider.get_bars(AAPL, Interval.D1, START, END)
    assert route.call_count == 2
    assert not provider.available
    mono.now += NETWORK_PAUSE + 1
    assert provider.available


def _raise(failure: Exception | httpx.Response) -> httpx.Response:
    if isinstance(failure, Exception):
        raise failure
    return failure


@pytest.mark.parametrize("body", ["<html>maintenance</html>", "[1, 2]", '{"status": "ok"}'])
async def test_unusable_payloads_are_app_errors(
    http: httpx.AsyncClient, mono: Monotonic, body: str
) -> None:
    with respx.mock as router:
        router.get(f"{TWELVE}/time_series").respond(text=body)
        with pytest.raises((ProviderUnavailableError, SymbolNotFoundError)):
            await _twelve(http, mono).get_bars(AAPL, Interval.D1, START, END)


# ── EODHD ───────────────────────────────────────────────


def _eod(day: str, close: float, adjusted: float | None, volume: int = 1000) -> dict[str, Any]:
    return {
        "date": day,
        "open": close,
        "high": close + 2,
        "low": close - 2,
        "close": close,
        "adjusted_close": adjusted,
        "volume": volume,
    }


def _quote(**changes: Any) -> dict[str, Any]:
    return {
        "code": "AAPL.US",
        "timestamp": 1795201200,  # 2026-11-20 19:00 UTC
        "gmtoffset": 0,
        "open": 101.0,
        "high": 104.0,
        "low": 100.0,
        "close": 103.0,
        "volume": 5000,
        "previousClose": 100.0,
    } | changes


async def test_eodhd_daily_bars_are_adjusted(http: httpx.AsyncClient, mono: Monotonic) -> None:
    with respx.mock as router:
        route = router.get(f"{EODHD}/eod/AAPL.US").respond(
            json=[
                _eod("2026-11-18", 200.0, 100.0),  # 2:1 split on the 19th
                _eod("2026-11-19", 100.0, 100.0),
                _eod("2026-11-20", 101.0, 101.0),
                _eod("2026-11-21", 101.0, 101.0, volume=0),  # flat filler day
                {"warning": "Data is limited by one year as you have free subscription"},
            ]
        )
        frame = await _eodhd(http, mono).get_bars(AAPL, Interval.D1, START, END)
    params = route.calls.last.request.url.params
    assert (params["from"], params["to"], params["fmt"]) == ("2026-11-18", "2026-11-20", "json")
    assert frame.bars["close"].tolist() == [100.0, 100.0, 101.0]
    assert frame.bars.iloc[0][["open", "high", "low"]].tolist() == [100.0, 101.0, 99.0]
    assert (frame.source, frame.realtime, frame.delayed_minutes) == ("eodhd", False, 20)
    assert frame.adjusted


@pytest.mark.parametrize(
    ("quote", "appended"),
    [
        (_quote(), True),
        (_quote(timestamp=1795114800), False),  # yesterday's quote
        (_quote(close="NA", timestamp="NA"), False),
        (_quote(previousClose=25.0), False),  # 4:1 split today, history not adjusted yet
        ([], False),
    ],
)
async def test_eodhd_adds_the_session_in_progress(
    http: httpx.AsyncClient, mono: Monotonic, quote: Any, appended: bool
) -> None:
    with respx.mock as router:
        router.get(f"{EODHD}/eod/AAPL.US").respond(
            json=[_eod("2026-11-18", 99.0, 99.0), _eod("2026-11-19", 100.0, 100.0)]
        )
        router.get(f"{EODHD}/real-time/AAPL.US").respond(json=quote)
        provider = _eodhd(http, mono, "2026-11-20T19:20:00+00:00")
        frame = await provider.get_bars(AAPL, Interval.D1, START, END)
    assert frame.bars["close"].tolist() == [99.0, 100.0] + [103.0] * appended
    if appended:
        assert frame.bars.index[-1].isoformat() == "2026-11-20T00:00:00+00:00"


async def test_eodhd_quote_failure_keeps_the_history(
    http: httpx.AsyncClient, mono: Monotonic
) -> None:
    with respx.mock as router:
        router.get(f"{EODHD}/eod/AAPL.US").respond(json=[_eod("2026-11-19", 100.0, 100.0)])
        router.get(f"{EODHD}/real-time/AAPL.US").respond(403, text="Forbidden")
        provider = _eodhd(http, mono, "2026-11-20T19:20:00+00:00")
        frame = await provider.get_bars(AAPL, Interval.D1, START, END)
    assert len(frame.bars) == 1
    assert provider.available  # only this endpoint is paused


async def test_eodhd_hourly_keeps_regular_hours_and_adjusts(
    http: httpx.AsyncClient, mono: Monotonic
) -> None:
    def bar(when: str, volume: int | None = 10) -> dict[str, Any]:
        stamp = int(datetime.fromisoformat(when).replace(tzinfo=UTC).timestamp())
        price = {"open": 200.0, "high": 202.0, "low": 198.0, "close": 200.0}
        return {"timestamp": stamp, "gmtoffset": 0, "datetime": when, "volume": volume} | price

    with respx.mock as router:
        route = router.get(f"{EODHD}/intraday/AAPL.US").respond(
            json=[
                bar("2026-11-18 13:30:00"),  # 08:30 New York: pre-market
                bar("2026-11-18 14:30:00"),
                bar("2026-11-18 20:30:00"),
                bar("2026-11-18 21:00:00", None),  # after the close
                bar("2026-11-20 14:30:00"),
            ]
        )
        router.get(f"{EODHD}/eod/AAPL.US").respond(json=[_eod("2026-11-18", 200.0, 100.0)])
        frame = await _eodhd(http, mono).get_bars(AAPL, Interval.H1, START, END)
    assert route.calls.last.request.url.params["interval"] == "1h"
    assert [t.isoformat()[:16] for t in frame.bars.index] == [
        "2026-11-18T14:30",
        "2026-11-18T20:30",
        "2026-11-20T14:30",
    ]
    assert frame.bars["close"].tolist() == [100.0, 100.0, 200.0]
    assert frame.delayed_minutes is None


async def test_eodhd_name_lookup(http: httpx.AsyncClient, mono: Monotonic) -> None:
    found = [
        {"Code": "MU", "Exchange": "XETRA", "Name": "Other"},
        {"Code": "MU", "Exchange": "US", "Name": "Micron Technology Inc"},
    ]
    with respx.mock as router:
        router.get(f"{EODHD}/eod/MU.US").respond(json=[_eod("2026-11-20", 100.0, 100.0)])
        router.get(f"{EODHD}/search/MU").respond(json=found)
        frame = await _eodhd(http, mono).get_bars(MU, Interval.D1, START, END)
    assert frame.name == "Micron Technology Inc"


def test_eodhd_has_no_intraday_chart(http: httpx.AsyncClient, mono: Monotonic) -> None:
    provider = _eodhd(http, mono)
    supported = [i for i in Interval if provider.supports(AAPL, i)]
    assert supported == [Interval.H1, Interval.D1, Interval.W1]


def test_eodhd_tickers(http: httpx.AsyncClient, mono: Monotonic) -> None:
    client = _client(http, mono)
    assert client.ticker(BRK) == "BRK-B.US"
    with pytest.raises(MarketNotSupportedError):  # not in EODHD's exchange list
        client.ticker(THYAO)
    assert _client(http, mono, bist="IS").ticker(THYAO) == "THYAO.IS"


@pytest.mark.parametrize(
    ("status", "error", "pause"),
    [
        (402, RateLimitedError, LONG_PAUSE),
        (429, RateLimitedError, MINUTE_QUOTA_PAUSE),
        (401, ProviderUnavailableError, LONG_PAUSE),
        (404, SymbolNotFoundError, 0),
    ],
)
async def test_eodhd_errors(
    http: httpx.AsyncClient, mono: Monotonic, status: int, error: type[AppError], pause: float
) -> None:
    provider = _eodhd(http, mono)
    with respx.mock as router:
        route = router.get(f"{EODHD}/eod/AAPL.US").respond(status, text="plain text error")
        with pytest.raises(error):
            await provider.get_bars(AAPL, Interval.D1, START, END)
    assert (route.call_count, provider.available) == (1, pause == 0)
    if pause:
        mono.now += pause - 1
        assert not provider.available
        mono.now += 2
        assert provider.available


async def test_api_keys_are_never_logged(
    http: httpx.AsyncClient,
    mono: Monotonic,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    capture = structlog.testing.LogCapture()
    recorder = structlog.wrap_logger(structlog.PrintLogger(), processors=[capture])
    for module in ("http", "licensed", "eodhd"):
        monkeypatch.setattr(f"app.providers.{module}.log", recorder)
    configure_logging("DEBUG")
    caplog.set_level(logging.DEBUG)
    with respx.mock as router:
        router.get(f"{EODHD}/eod/AAPL.US").mock(side_effect=httpx.ConnectError("boom"))
        with pytest.raises(ProviderUnavailableError) as caught:
            await _eodhd(http, mono).get_bars(AAPL, Interval.D1, START, END)
        router.get(f"{EODHD}/eod/MU.US").respond(json=[_eod("2026-11-20", 100.0, 100.0)])
        router.get(f"{EODHD}/search/MU").respond(429)
        mono.now += NETWORK_PAUSE + 1
        await _eodhd(http, mono).get_bars(MU, Interval.D1, START, END)
    assert capture.entries
    assert KEY not in f"{capture.entries} {caplog.text} {caught.value!r} {caught.value.details}"
    for name in ("httpx", "httpcore"):  # they would log the URL with its query string
        assert logging.getLogger(name).level == logging.WARNING


# ── EODHD news ──────────────────────────────────────────

NOW = datetime(2026, 11, 22, 12, 0, tzinfo=UTC)


def _article(**changes: Any) -> dict[str, Any]:
    return {
        "date": "2026-11-22T08:00:00+00:00",
        "title": "Apple &amp; partners announce a plan",
        "content": "<p>" + "Long text. " * 200 + "</p>",
        "link": "https://www.example.com/apple?utm_source=x",
        "symbols": ["AAPL.US", "AAPL.MX", "1AAPL.MI", "APC.F"],
        "tags": ["TECH"],
        "sentiment": {"polarity": 0.4},
    } | changes


def test_news_parsing() -> None:
    items = parse_news(
        [
            _article(),
            _article(symbols=[f"T{i}.US" for i in range(6)] + ["AAPL.US"]),  # market round-up
            _article(symbols=["MSFT.US"]),
            _article(link="javascript:alert(1)"),
            _article(title=""),
            _article(symbols=None),
        ],
        symbol=AAPL,
        ticker="AAPL.US",
        fetched_at=NOW,
    )
    assert len(items) == 1
    item = items[0]
    assert (item.source, item.source_name) == ("eodhd", "example.com")
    assert item.title == "Apple & partners announce a plan"
    assert item.summary is not None
    assert len(item.summary) <= 601
    assert item.published_at == datetime(2026, 11, 22, 8, 0, tzinfo=UTC)
    assert item.symbols == {"NASDAQ:AAPL": "source"}
    assert (item.region, item.language, item.category) == ("US", "en", "TECH")


async def test_news_collector_is_polite(http: httpx.AsyncClient, mono: Monotonic) -> None:
    now = [NOW]
    collector = EodhdNewsCollector(
        _client(http, mono),
        min_interval=timedelta(minutes=60),
        lookback=timedelta(days=30),
        clock=lambda: now[0],
    )
    assert not collector.due(THYAO)
    assert collector.due(AAPL)
    with respx.mock as router:
        route = router.get(f"{EODHD}/news").respond(json=[_article()])
        result = await collector.collect(AAPL)
        assert (result.source, len(result.items), result.error) == ("eodhd:NASDAQ:AAPL", 1, None)
        params = route.calls.last.request.url.params
        assert (params["s"], params["from"]) == ("AAPL.US", "2026-10-23")
        assert not collector.due(AAPL)
        now[0] += timedelta(minutes=61)
        assert collector.due(AAPL)
        route.respond(402)
        failed = await collector.collect(AAPL)
        assert failed.error == "eodhd daily quota used up"
        assert failed.items == []
        assert not collector.due(MU)  # the quota is shared
