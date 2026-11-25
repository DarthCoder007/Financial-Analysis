"""/assets/directory and /fx/rates: paging, filters, caching, outages; never a language model."""

import asyncio
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from app.core.disclaimer import get_disclaimer
from app.core.errors import AppError, ProviderUnavailableError, RateLimitedError
from app.domain.symbols import Symbol
from app.main import create_app
from app.news.collectors.kap import COMPANIES_URL
from app.providers.bulk import BulkSeries
from app.providers.tcmb import RATES_URL
from app.providers.tefas_provider import FUND_LIST_URL, FUND_PAGE_URL, MIN_FUNDS
from app.schemas.common import Market
from app.services.rates_service import GRAMS_PER_OUNCE
from tests.conftest import test_settings
from tests.integration.conftest import ARCHIVE_REGEX, MutableClock, load_json
from tests.unit.test_directory import filler, fund_list_page, fund_row

NOW = datetime(2026, 11, 20, 12, 0, tzinfo=UTC)  # Friday, BIST is open
URL = "/api/v1/assets/directory"
# In the KAP fixture, but without a traded share.
UNTRADED = {"AKM", "ALK", "TGB", "AVHOL", "DGRVK", "DOGVY", "FMIZP", "GLCVY"}


def closes(step: float, n: int = 90) -> tuple[tuple[date, float], ...]:
    return tuple((NOW.date() - timedelta(days=n - 1 - i), 100 * step**i) for i in range(n))


class FakeBulk:
    """Rising, flat or falling by the first letter of the code."""

    batch_size = 20

    def __init__(self) -> None:
        self.requests: list[list[str]] = []
        self.rate_calls = 0
        self.error: AppError | None = None
        self.rate_error: AppError | None = None
        self.delay = 0.0
        self.rate_codes: tuple[str, ...] = ("USD", "EUR", "GBP", "CHF", "XAU", "XAG")

    async def stocks(self, symbols: Sequence[Symbol]) -> dict[Symbol, BulkSeries]:
        self.requests.append([s.canonical for s in symbols])
        assert len(symbols) <= self.batch_size
        await asyncio.sleep(self.delay)
        if self.error:
            raise self.error
        return {s: self._series(s) for s in symbols if s.code not in UNTRADED}

    def _series(self, symbol: Symbol) -> BulkSeries:
        step = {"A": 1.004, "T": 0.996}.get(symbol.code[0], 1.0)
        currency = "TRY" if symbol.market is Market.BIST else "USD"
        return BulkSeries(closes(step), NOW, currency, 5000, "yfinance")

    async def rates(self) -> dict[str, BulkSeries]:
        self.rate_calls += 1
        if self.rate_error:
            raise self.rate_error
        base = {"USD": 50.0, "EUR": 58.0, "GBP": 66.0, "CHF": 60.0, "XAU": 4000.0, "XAG": 50.0}
        return {
            code: BulkSeries(
                tuple((d, base[code] * p / 100) for d, p in closes(1.001)),
                NOW,
                None,
                None,
                "yfinance",
            )
            for code in self.rate_codes
        }


class CountingLLM:
    """Would answer; nothing may ask it."""

    def __init__(self) -> None:
        self.calls = 0

    async def available(self) -> bool:
        self.calls += 1
        return True

    async def parse(self, **_: Any) -> Any:
        self.calls += 1
        raise AssertionError("the directory must not call a language model")

    async def aclose(self) -> None:
        return None


class Env:
    def __init__(self, router: respx.MockRouter, **settings: Any) -> None:
        self.router = router
        self.bulk = FakeBulk()
        self.clock = MutableClock(NOW)
        self.llm = CountingLLM()
        self.fund_list = router.get(FUND_LIST_URL).mock(
            return_value=httpx.Response(
                200,
                text=fund_list_page(
                    [
                        fund_row("AFT", getiri1a=-4.0, getiri3a=-8.0),
                        fund_row("ATA", getiri1a=0.2, getiri3a=3.0),
                        *filler(),
                        fund_row("OFF", tefasDurum=False),
                    ]
                ),
            )
        )
        self.fund_pages = router.get(url__regex=f"{FUND_PAGE_URL}(?!AFT$).*").mock(
            return_value=httpx.Response(404)
        )
        app = create_app(
            test_settings(rate_limit_per_minute=10_000, **settings),
            llm=self.llm,
            clock=self.clock,
            bulk=self.bulk,
        )
        self.client = TestClient(app)

    def get(self, **params: Any) -> dict[str, Any]:
        r = self.client.get(URL, params=params)
        assert r.status_code == 200, r.text
        body: dict[str, Any] = r.json()
        return body


@pytest.fixture
def env(mocked: respx.MockRouter) -> Any:
    found = Env(mocked)
    with found.client:
        yield found


def symbols(body: dict[str, Any]) -> list[str]:
    return [i["symbol"] for i in body["items"]]


class TestStocks:
    def test_first_page(self, env: Env) -> None:
        body = env.get(category="stocks", market="bist")
        assert (body["page"], body["page_size"], body["has_next"]) == (1, 25, True)
        assert len(body["items"]) == 25
        assert body["disclaimer"] == get_disclaimer()
        assert body["notices"] == []
        first = body["items"][0]
        assert first["symbol"] == "BIST:AKBNK"  # BIST 30 first
        assert first["price"] == pytest.approx(round(100 * 1.004**89, 2))
        assert first["change_1d"] == pytest.approx(0.004)
        assert (first["currency"], first["trend"], first["state"]) == ("TRY", "bullish", "ready")
        assert (first["market"], first["code"], first["asset_type"]) == ("BIST", "AKBNK", "stock")
        assert first["summary"].startswith("Yükseliş ağır basıyor")
        assert first["leverage"] is None
        assert first["detail_available"] is True

    def test_pages_cover_every_traded_stock_once(self, env: Env) -> None:
        seen: list[str] = []
        page = 1
        while True:
            body = env.get(category="stocks", market="bist", page=page, page_size=7)
            seen += symbols(body)
            if not body["has_next"]:
                break
            page += 1
        assert len(seen) == len(set(seen)) == body["total_items"]
        assert not {s.partition(":")[2] for s in seen} & UNTRADED
        assert {"BIST:AKMEN", "BIST:THYAO", "BIST:VAKKO"} <= set(seen)
        assert body["coverage"] == {"known": len(seen), "total": len(seen)}

    def test_only_the_rows_of_the_page_are_loaded(self, env: Env) -> None:
        env.get(category="stocks", market="us", page_size=20)
        assert [len(r) for r in env.bulk.requests] == [20]
        env.get(category="stocks", market="us", page_size=20)
        assert len(env.bulk.requests) == 1  # cached
        env.get(category="stocks", market="us", page=2, page_size=20)
        assert [len(r) for r in env.bulk.requests] == [20, 20]

    def test_both_markets_bist_first(self, env: Env) -> None:
        both = env.get(category="stocks")
        bist = env.get(category="stocks", market="bist")
        us = env.get(category="stocks", market="us")
        assert symbols(both)[:5] == symbols(bist)[:5]
        assert us["items"][0]["symbol"] == "NASDAQ:AAPL"
        assert us["items"][0]["currency"] == "USD"
        assert both["total_items"] > us["total_items"] > 1000

    def test_a_page_after_the_last_one_is_empty(self, env: Env) -> None:
        body = env.get(category="stocks", market="bist", page=1000)
        assert (body["items"], body["has_next"], body["page"]) == ([], False, 1000)

    @pytest.mark.parametrize(
        ("trend", "letters"), [("bullish", "A"), ("bearish", "T")], ids=["bullish", "bearish"]
    )
    def test_trend_filter(self, env: Env, trend: str, letters: str) -> None:
        body = env.get(category="stocks", market="bist", trend=trend, page_size=50)
        assert body["items"]
        assert {i["code"][0] for i in body["items"]} == set(letters)
        assert {i["trend"] for i in body["items"]} == {trend}
        assert body["total_items"] == len(body["items"])
        assert body["coverage"]["known"] == body["coverage"]["total"]

    def test_trends_add_up_to_everything(self, env: Env) -> None:
        total = env.get(category="stocks", market="bist", trend="all", page_size=50)["total_items"]
        parts = [
            env.get(category="stocks", market="bist", trend=t)["total_items"]
            for t in ("bullish", "sideways", "bearish")
        ]
        assert sum(parts) == total

    def test_search(self, env: Env) -> None:
        assert symbols(env.get(category="stocks", q="thyao"))[0] == "BIST:THYAO"
        assert symbols(env.get(category="stocks", q="turk hava"))[0] == "BIST:THYAO"
        assert symbols(env.get(category="stocks", q="THY"))[0] == "BIST:THYAO"
        assert symbols(env.get(category="stocks", q="apple", market="us"))[0] == "NASDAQ:AAPL"
        assert symbols(env.get(category="stocks", q="apple", market="bist")) == []
        both = env.get(category="stocks", q="turk hava", trend="bullish")
        assert "BIST:THYAO" not in symbols(both)

    def test_kap_outage_leaves_the_us_list(self, env: Env) -> None:
        env.router.get(COMPANIES_URL).mock(return_value=httpx.Response(503))
        body = env.get(category="stocks")
        assert body["items"][0]["symbol"] == "NASDAQ:AAPL"

    async def test_requests_during_the_first_company_download_wait_for_it(
        self, mocked: respx.MockRouter
    ) -> None:
        env = Env(mocked)
        rows = load_json("kap_companies.json")

        async def slow(_: httpx.Request) -> httpx.Response:
            await asyncio.sleep(0.2)
            return httpx.Response(200, json=rows)

        route = env.router.get(COMPANIES_URL).mock(side_effect=slow)
        with env.client:
            service = env.client.app.state.directory_service  # type: ignore[attr-defined]
            pages = await asyncio.gather(*(service.page("stocks") for _ in range(3)))
        assert {p.items[0].symbol for p in pages} == {"BIST:AKBNK"}
        assert route.call_count == 1

    def test_prices_are_renewed_in_the_background(self, env: Env) -> None:
        env.get(category="stocks", market="bist", page_size=10)
        calls = len(env.bulk.requests)
        env.clock.advance(minutes=20)
        env.get(category="stocks", market="bist", page_size=10)  # answers at once
        env.get(category="stocks", market="bist", page_size=10)
        assert len(env.bulk.requests) > calls


class TestOutages:
    def test_rows_without_a_price(self, env: Env) -> None:
        env.bulk.error = ProviderUnavailableError("down")
        body = env.get(category="stocks", market="us", page_size=5)
        assert [i["state"] for i in body["items"]] == ["unavailable"] * 5
        assert body["items"][0]["price"] is None
        assert body["items"][0]["trend"] is None
        calls = len(env.bulk.requests)
        env.get(category="stocks", market="us", page_size=5)
        assert len(env.bulk.requests) == calls  # the source is left alone for a while
        env.bulk.error = None
        env.clock.advance(minutes=1)
        assert env.get(category="stocks", market="us", page_size=5)["items"][0]["state"] == "ready"

    def test_a_throttled_source_rests_longer(self, env: Env) -> None:
        env.bulk.error = RateLimitedError("slow down")
        env.get(category="stocks", market="us", page_size=5)
        calls = len(env.bulk.requests)
        env.clock.advance(minutes=5)
        env.get(category="stocks", market="us", trend="bullish")
        assert len(env.bulk.requests) == calls
        env.clock.advance(minutes=6)
        env.bulk.error = None
        assert env.get(category="stocks", market="us", page_size=5)["items"][0]["state"] == "ready"

    def test_old_prices_stay_during_an_outage(self, env: Env) -> None:
        before = env.get(category="stocks", market="bist", page_size=5)["items"]
        env.bulk.error = ProviderUnavailableError("down")
        env.clock.advance(hours=1)
        after = env.get(category="stocks", market="bist", page_size=5)["items"]
        assert after == before

    def test_an_empty_answer_is_not_a_delisting(self, env: Env) -> None:
        env.bulk.stocks = lambda symbols: _empty()  # type: ignore[method-assign]
        body = env.get(category="stocks", market="us", page_size=20)
        assert body["total_items"] > 1000
        assert len(body["items"]) == 20

    def test_slow_source_answers_pending(self, env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr("app.directory.service.PAGE_BUDGET_SECONDS", 0.05)
        env.bulk.delay = 0.4
        body = env.get(category="stocks", market="us", page_size=5)
        assert {i["state"] for i in body["items"]} == {"pending"}
        assert body["items"][0]["summary"] == "Fiyat yükleniyor."


async def _empty() -> dict[Symbol, BulkSeries]:
    return {}


class TestLeveraged:
    def test_risk_label_and_notices(self, env: Env) -> None:
        body = env.get(category="leveraged", page_size=50)
        by_code = {i["code"]: i for i in body["items"]}
        assert by_code["TQQQ"]["leverage"]["label"] == "3x Long"
        assert by_code["SQQQ"]["leverage"]["label"] == "3x Short"
        assert by_code["UVXY"]["leverage"]["factor"] == 1.5
        assert by_code["SOXL"]["symbol"] == "NYSE:SOXL"
        assert by_code["TQQQ"]["asset_type"] == "etf"
        assert by_code["TQQQ"]["volume"] == 5000
        assert [n["kind"] for n in body["notices"]] == ["risk", "info"]
        assert "VİOP" in body["notices"][1]["text"]

    def test_bist_has_information_instead_of_products(self, env: Env) -> None:
        body = env.get(category="leveraged", market="bist")
        assert (body["items"], body["total_items"], body["has_next"]) == ([], 0, False)
        assert [n["kind"] for n in body["notices"]] == ["risk", "info"]
        us = env.get(category="leveraged", market="us")
        assert [n["kind"] for n in us["notices"]] == ["risk"]


class TestFunds:
    def test_price_and_returns(self, env: Env) -> None:
        body = env.get(category="funds", q="AFT")
        item = body["items"][0]
        assert (item["symbol"], item["currency"], item["trend"]) == ("TEFAS:AFT", "TRY", "bearish")
        assert item["price"] == pytest.approx(0.784879)
        assert item["change_1d"] == pytest.approx(-0.086434)
        assert item["summary"].startswith("Değeri son aylarda azalmış: son 1 ayda %4,0 azaldı")
        assert item["data_as_of"] is None

    def test_paging_and_caching(self, env: Env) -> None:
        first = env.get(category="funds", page_size=50)
        assert first["total_items"] == MIN_FUNDS + 2
        assert env.fund_pages.call_count == 50
        assert {i["state"] for i in first["items"]} == {"unavailable"}  # unknown funds: 404
        env.get(category="funds", page_size=50)
        assert env.fund_pages.call_count == 50  # not asked for again at once
        assert env.fund_list.call_count == 1
        last = env.get(category="funds", page=7, page_size=50)
        assert (len(last["items"]), last["has_next"]) == (2, False)

    def test_trend_filter(self, env: Env) -> None:
        assert symbols(env.get(category="funds", trend="bearish")) == ["TEFAS:AFT"]
        assert symbols(env.get(category="funds", trend="sideways")) == ["TEFAS:ATA"]
        assert env.get(category="funds", trend="bullish")["total_items"] == MIN_FUNDS

    def test_unavailable_list(self, env: Env) -> None:
        env.fund_list.mock(return_value=httpx.Response(503))
        r = env.client.get(URL, params={"category": "funds"})
        assert (r.status_code, r.json()["error"]["code"]) == (503, "PROVIDER_UNAVAILABLE")


class TestRates:
    def test_rates_and_metals(self, env: Env) -> None:
        body = env.client.get("/api/v1/fx/rates").json()
        by_code = {i["code"]: i for i in body["items"]}
        assert [i["label"] for i in body["items"]] == [
            *("USD/TRY", "EUR/TRY", "GBP/TRY", "CHF/TRY", "ONS ALTIN", "GRAM ALTIN", "GÜMÜŞ"),
        ]
        usd, ounce = by_code["USDTRY"], by_code["XAUUSD"]
        assert usd["change_1d"] == pytest.approx(0.001)
        assert (usd["currency"], ounce["currency"]) == ("TRY", "USD")
        assert by_code["GRAMTRY"]["value"] == pytest.approx(
            ounce["value"] * usd["value"] / GRAMS_PER_OUNCE, rel=1e-4
        )
        assert by_code["GRAMTRY"]["change_1d"] == pytest.approx(1.001**2 - 1, abs=1e-6)
        assert usd["source"] == "Yahoo Finance"
        assert body["unavailable"] == []
        assert "COMEX" in body["note"]
        assert body["disclaimer"] == get_disclaimer()

    def test_rates_are_cached_for_a_minute(self, env: Env) -> None:
        for _ in range(3):
            env.client.get("/api/v1/fx/rates")
        assert env.bulk.rate_calls == 1
        env.clock.advance(seconds=61)
        env.client.get("/api/v1/fx/rates")
        assert env.bulk.rate_calls == 2

    def test_central_bank_fallback(self, env: Env) -> None:
        env.bulk.rate_error = ProviderUnavailableError("down")
        env.router.get(RATES_URL).mock(return_value=_sheet("20.11.2026", 50.0))
        env.router.get(url__regex=ARCHIVE_REGEX).mock(return_value=_sheet("19.11.2026", 49.5))
        body = env.client.get("/api/v1/fx/rates").json()
        assert [i["code"] for i in body["items"]] == ["USDTRY", "EURTRY", "GBPTRY", "CHFTRY"]
        assert body["unavailable"] == ["XAUUSD", "GRAMTRY", "SILVERTRY"]
        usd = body["items"][0]
        assert (usd["value"], usd["source"], usd["trend"]) == (50.0, "TCMB", None)
        assert usd["change_1d"] == pytest.approx(50 / 49.5 - 1, abs=1e-6)

    def test_missing_currencies_come_from_the_central_bank(self, env: Env) -> None:
        env.bulk.rate_codes = ("USD", "XAU", "XAG")
        env.router.get(RATES_URL).mock(return_value=_sheet("20.11.2026", 50.0))
        env.router.get(url__regex=ARCHIVE_REGEX).mock(return_value=httpx.Response(500))
        body = env.client.get("/api/v1/fx/rates").json()
        by_code = {i["code"]: i for i in body["items"]}
        assert by_code["USDTRY"]["source"] == "Yahoo Finance"
        assert by_code["EURTRY"]["source"] == "TCMB"
        assert by_code["EURTRY"]["change_1d"] is None
        assert body["unavailable"] == []

    def test_both_sources_down(self, env: Env) -> None:
        env.client.get("/api/v1/fx/rates")
        env.bulk.rate_error = RateLimitedError("slow down")
        env.router.get(RATES_URL).mock(return_value=httpx.Response(503))
        env.clock.advance(hours=1)
        assert env.client.get("/api/v1/fx/rates").status_code == 200  # the last ones
        env.clock.advance(hours=24)
        r = env.client.get("/api/v1/fx/rates")
        assert (r.status_code, r.json()["error"]["code"]) == (503, "PROVIDER_UNAVAILABLE")

    def test_directory_of_rates(self, env: Env) -> None:
        body = env.get(category="fx")
        assert symbols(body)[0] == "FX:USDTRY"
        assert all(i["detail_available"] is False for i in body["items"])
        assert symbols(env.get(category="fx", q="altın")) == ["FX:XAUUSD", "FX:GRAMTRY"]
        assert env.get(category="fx", trend="bearish")["total_items"] == 0
        paged = env.get(category="fx", page=2, page_size=5)
        assert (len(paged["items"]), paged["has_next"]) == (2, False)


def _sheet(day: str, usd: float) -> httpx.Response:
    rows = "".join(
        f'<Currency Kod="{c}"><Unit>1</Unit><ForexBuying>{usd * k}</ForexBuying></Currency>'
        for c, k in (("USD", 1), ("EUR", 1.1), ("GBP", 1.3), ("CHF", 1.2))
    )
    xml = f'<?xml version="1.0"?><Tarih_Date Tarih="{day}">{rows}</Tarih_Date>'
    return httpx.Response(200, content=xml.encode())


class TestContract:
    @pytest.mark.parametrize(
        "params",
        [
            {},
            {"category": "bonds"},
            {"category": "stocks", "page": 0},
            {"category": "stocks", "page": 1001},
            {"category": "stocks", "page_size": 51},
            {"category": "stocks", "page_size": 0},
            {"category": "stocks", "trend": "up"},
            {"category": "stocks", "market": "lse"},
            {"category": "funds", "market": "bist"},
            {"category": "fx", "market": "us"},
            {"category": "stocks", "q": "x" * 65},
        ],
    )
    def test_invalid_queries(self, env: Env, params: dict[str, Any]) -> None:
        r = env.client.get(URL, params=params)
        assert (r.status_code, r.json()["error"]["code"]) == (422, "VALIDATION_ERROR")

    @pytest.mark.parametrize("q", ["\x00", "%", "'; DROP TABLE", "ıİ🙂", " ", "a" * 64])
    def test_hostile_searches(self, env: Env, q: str) -> None:
        for category in ("leveraged", "funds", "fx"):
            env.get(category=category, q=q)

    def test_no_language_model_and_no_detail_prices(self, env: Env) -> None:
        """Scrolling asks the bulk source only: no per-symbol price or analysis requests."""
        for category in ("stocks", "leveraged", "fx"):
            for page in (1, 2):
                env.get(category=category, page=page)
        hosts = {c.request.url.host for c in env.router.calls}
        assert hosts <= {"www.kap.org.tr"}
        env.get(category="funds", page=2)
        assert env.llm.calls == 0

    async def test_background_refresh(self, mocked: respx.MockRouter) -> None:
        env = Env(mocked)
        with env.client:
            service = env.client.app.state.directory_service  # type: ignore[attr-defined]
            await service.warm()
            calls = len(env.bulk.requests)
            assert calls > 60
            body = env.get(category="stocks", trend="bullish")
            assert body["coverage"]["known"] == body["coverage"]["total"]
            assert len(env.bulk.requests) == calls
