"""Fund profile and benchmark of TEFAS funds: values, missing parts and outages."""

import json
from collections.abc import Iterator
from datetime import date
from typing import Any

import httpx
import pandas as pd
import pytest
import respx
from fastapi.testclient import TestClient

from app.core.disclaimer import FORBIDDEN_PHRASES_TR, get_disclaimer
from app.core.errors import ProviderUnavailableError
from app.domain.symbols import Symbol
from app.main import create_app
from app.providers.base import PriceFrame
from app.providers.registry import ProviderRegistry
from app.providers.tcmb import ARCHIVE_URL
from app.providers.tefas_provider import FUND_PAGE_URL
from app.schemas.common import Interval, Market
from tests.conftest import test_settings
from tests.integration.conftest import ARCHIVE_REGEX, MutableClock, fund_page, tcmb_archive
from tests.integration.test_radar_api import RadarProvider

PAGE = FUND_PAGE_URL + "AFT"
XU100 = "BIST:XU100"


class Prices(RadarProvider):
    """A fund that gains 1 a day; an index that gains 10 a day."""

    markets = frozenset(Market)

    def __init__(self) -> None:
        super().__init__()
        self.first = "2025-10-01"

    async def get_bars(
        self, symbol: Symbol, interval: Interval, start: date, end: date
    ) -> PriceFrame:
        index = pd.bdate_range(self.first, "2026-11-20", tz="UTC", name="t")
        base, step = (10_000.0, 10.0) if symbol.canonical == XU100 else (100.0, 1.0)
        values = [base + step * i for i in range(len(index))]
        columns = ["open", "high", "low", "close", "volume"]
        self.data = pd.DataFrame({c: values for c in columns}, index=index)
        return await super().get_bars(symbol, interval, start, end)


@pytest.fixture
def clock() -> MutableClock:
    return MutableClock()


@pytest.fixture
def prices() -> Prices:
    return Prices()


@pytest.fixture
def client(mocked: respx.MockRouter, prices: Prices, clock: MutableClock) -> Iterator[TestClient]:
    app = create_app(test_settings(), registry=ProviderRegistry([prices]), llm=None, clock=clock)
    with TestClient(app) as c:
        yield c


def get(client: TestClient, what: str, symbol: str = "TEFAS:AFT") -> Any:
    return client.get(f"/api/v1/assets/{symbol}/{what}")


def test_profile_of_a_fund(client: TestClient, mocked: respx.MockRouter) -> None:
    assert get(client, "fund-profile", "tefas:aft").json() == {
        "symbol": "TEFAS:AFT",
        "name": "AK PORTFÖY YENİ TEKNOLOJİLER YABANCI HİSSE SENEDİ FONU",
        "founder": "AK PORTFÖY",
        "category": "Hisse Senedi Fonu",
        "risk": 6,
        "investors": 124177,
        "size": 12846037994.86,
        "currency": "TRY",
        "allocation": [
            {"kind": "foreign_equity", "label": "Yabancı hisse", "weight": 0.9972},
            {"kind": "fund", "label": "Yatırım fonu payları", "weight": 0.0025},
            {"kind": "money_market", "label": "Repo ve para piyasası", "weight": 0.0003},
        ],
        "source": "TEFAS",
        "fetched_at": "2026-11-22T12:00:00Z",
        "disclaimer": get_disclaimer(),
    }
    get(client, "fund-profile")
    assert mocked.get(PAGE).call_count == 1


def test_missing_values_are_null(client: TestClient, mocked: respx.MockRouter) -> None:
    html = fund_page().replace("riskDegeri", "x").replace("varlikData", "y")
    mocked.get(PAGE).mock(return_value=httpx.Response(200, text=html))
    body = get(client, "fund-profile").json()
    assert (body["risk"], body["allocation"]) == (None, None)
    assert (body["founder"], body["investors"]) == ("AK PORTFÖY", 124177)


@pytest.mark.parametrize("what", ["fund-profile", "fund-benchmark"])
def test_only_tefas(client: TestClient, what: str) -> None:
    for symbol in ("BIST:THYAO", "NASDAQ:AAPL"):
        r = get(client, what, symbol)
        assert (r.status_code, r.json()["error"]["code"]) == (422, "MARKET_NOT_SUPPORTED")
    assert get(client, what, "AFT").json()["error"]["code"] == "INVALID_SYMBOL"


@pytest.mark.parametrize(
    "answer",
    [
        httpx.Response(503),
        httpx.Response(403),
        httpx.Response(200, text="<html>Bakım çalışması</html>"),
        httpx.ConnectError("no route"),
    ],
)
def test_prices_and_indicators_do_not_depend_on_the_page(
    client: TestClient, mocked: respx.MockRouter, answer: httpx.Response | Exception
) -> None:
    if isinstance(answer, Exception):
        mocked.get(PAGE).mock(side_effect=answer)
    else:
        mocked.get(PAGE).mock(return_value=answer)
    r = get(client, "fund-profile")
    assert (r.status_code, r.json()["error"]["code"]) == (503, "PROVIDER_UNAVAILABLE")
    for what in ("prices", "indicators", "fund-benchmark"):
        assert get(client, what).status_code == 200


def test_unknown_fund(client: TestClient, mocked: respx.MockRouter) -> None:
    mocked.get(FUND_PAGE_URL + "ZZZ").mock(return_value=httpx.Response(404))
    r = get(client, "fund-profile", "TEFAS:ZZZ")
    assert (r.status_code, r.json()["error"]["code"]) == (404, "SYMBOL_NOT_FOUND")


def test_last_page_is_kept_during_an_outage(
    client: TestClient, mocked: respx.MockRouter, clock: MutableClock
) -> None:
    get(client, "fund-profile")
    mocked.get(PAGE).mock(return_value=httpx.Response(503))
    clock.advance(hours=7)
    assert get(client, "fund-profile").json()["fetched_at"] == "2026-11-22T12:00:00Z"
    clock.advance(days=3)
    assert get(client, "fund-profile").status_code == 503
    mocked.get(PAGE).mock(return_value=httpx.Response(200, text=fund_page()))
    assert get(client, "fund-profile").json()["fetched_at"] == "2026-11-25T19:00:00Z"


def test_benchmark(client: TestClient, mocked: respx.MockRouter) -> None:
    body = get(client, "fund-benchmark").json()
    assert body["symbol"] == "TEFAS:AFT"
    assert body["disclaimer"] == get_disclaimer()
    assert body["sources"][:2] == ["TEFAS", "TCMB"]
    assert [p["range"] for p in body["periods"]] == ["1mo", "3mo", "6mo", "1y"]
    month = body["periods"][0]
    days = pd.bdate_range("2025-10-01", "2026-11-20")
    at = {d.date().isoformat(): i for i, d in enumerate(days)}
    # 22 October 2026 is the first price in the range; it values the fund on the 21st.
    assert month == {
        "range": "1mo",
        "price_from": "2026-10-22",
        "price_to": "2026-11-20",
        "valued_from": "2026-10-21",
        "valued_to": "2026-11-19",
        "fund": round((100 + at["2026-11-20"]) / (100 + at["2026-10-22"]) - 1, 6),
        "usd_try": round(51.0 / 50.0 - 1, 6),
        "bist100": round(
            (10_000 + 10 * at["2026-11-19"]) / (10_000 + 10 * at["2026-10-21"]) - 1, 6
        ),
    }
    # Past rates are not downloaded again.
    calls = mocked.calls.call_count
    assert get(client, "fund-benchmark").json() == body
    assert mocked.calls.call_count == calls
    text = json.dumps(body | {"disclaimer": ""}, ensure_ascii=False).lower()
    assert not any(p in text for p in FORBIDDEN_PHRASES_TR)


def test_benchmark_matches_the_chart(client: TestClient) -> None:
    month = get(client, "fund-benchmark").json()["periods"][0]
    bars = get(client, "prices?range=1mo").json()["bars"]
    assert month["fund"] == pytest.approx(bars[-1]["c"] / bars[0]["c"] - 1, abs=1e-6)


def test_outages_only_remove_their_own_column(
    client: TestClient, mocked: respx.MockRouter, prices: Prices
) -> None:
    prices.errors[XU100] = ProviderUnavailableError("down")
    mocked.get(url__regex=ARCHIVE_REGEX).mock(return_value=httpx.Response(503))
    body = get(client, "fund-benchmark").json()
    assert body["sources"] == ["TEFAS"]
    assert len(body["periods"]) == 4
    for p in body["periods"]:
        assert (p["usd_try"], p["bist100"]) == (None, None)
        assert p["fund"] > 0
    # Both come back on their own.
    prices.errors.clear()
    mocked.get(url__regex=ARCHIVE_REGEX).mock(side_effect=tcmb_archive)
    month = get(client, "fund-benchmark").json()["periods"][0]
    assert (month["usd_try"], month["bist100"] is not None) == (0.02, True)


def test_one_missing_rate(client: TestClient, mocked: respx.MockRouter) -> None:
    down = ARCHIVE_URL.format(day=date(2026, 10, 21))
    mocked.get(url__regex=ARCHIVE_REGEX).mock(
        side_effect=lambda r: httpx.Response(503) if str(r.url) == down else tcmb_archive(r)
    )
    month, *others = get(client, "fund-benchmark").json()["periods"]
    assert month["usd_try"] is None
    assert month["bist100"] is not None
    assert all(p["usd_try"] is not None for p in others)


def test_young_fund(client: TestClient, prices: Prices) -> None:
    prices.first = "2026-07-01"
    assert [p["range"] for p in get(client, "fund-benchmark").json()["periods"]] == ["1mo", "3mo"]


def test_fund_without_prices_is_an_error(client: TestClient, prices: Prices) -> None:
    prices.errors["TEFAS:AFT"] = ProviderUnavailableError("down")
    assert get(client, "fund-benchmark").status_code == 503
    assert get(client, "fund-profile").status_code == 200
