"""composite.v3 in the API: regime, layers, KAP catalysts and invalidation, and what happens without
their data."""

from collections.abc import Callable, Iterator
from datetime import date, datetime, timedelta
from typing import Any

import httpx
import numpy as np
import pandas as pd
import pytest
import respx
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.analysis.narrative import NarrativeOut
from app.core.errors import ProviderUnavailableError
from app.domain.symbols import Symbol
from app.llm.client import LLMError
from app.main import create_app
from app.news.kap_detail import CatalystJudgement, CatalystsOut
from app.providers.base import PriceFrame
from app.providers.isyatirim import PAGE_URL
from app.providers.registry import ProviderRegistry
from app.schemas.common import Interval, Market
from tests.conftest import FakePriceProvider, make_ohlcv, test_settings
from tests.fakes import IMPACT, FakeLLM, default_narrative
from tests.integration.conftest import KAP_PAGE_REGEX, MutableClock

XU100, SPY = "BIST:XU100", "NYSE:SPY"
THYAO_URL = "/api/v1/assets/BIST:THYAO/analysis"
DISCLOSURE = "kap-1695191"  # Özel Durum Açıklaması of THYAO, 9 November


def trend(rate: float, n: int = 400) -> pd.DataFrame:
    idx = pd.bdate_range(end="2026-11-20", periods=n, tz="UTC", name="t")
    close = 100 * np.exp(rate * np.arange(n))
    return pd.DataFrame(
        {
            "open": close,
            "high": close * 1.01,
            "low": close * 0.99,
            "close": close,
            "volume": np.full(n, 1e6),
        },
        index=idx,
    )


class IndexProvider(FakePriceProvider):
    """Serves the benchmark indices separately from everything else."""

    def __init__(self, data: pd.DataFrame, index: pd.DataFrame) -> None:
        super().__init__(data)
        self.stocks, self.index = data, index
        self.failing: set[str] = set()

    async def get_bars(
        self, symbol: Symbol, interval: Interval, start: date, end: date
    ) -> PriceFrame:
        if symbol.canonical in self.failing:
            raise ProviderUnavailableError("down")
        self.data = self.index if symbol.canonical in (XU100, SPY) else self.stocks
        return await super().get_bars(symbol, interval, start, end)


@pytest.fixture
def clock() -> MutableClock:
    return MutableClock()


@pytest.fixture
def provider() -> IndexProvider:
    bars = make_ohlcv(seed=11)
    bars.loc[bars.index[-1], "volume"] = 80_000_000
    return IndexProvider(bars, trend(-0.002))


@pytest.fixture
def make(
    mocked: respx.MockRouter, provider: IndexProvider, clock: MutableClock
) -> Iterator[Callable[..., TestClient]]:
    clients: list[TestClient] = []

    def build(llm: FakeLLM | None = None, **settings: Any) -> TestClient:
        app = create_app(
            test_settings(**settings),
            registry=ProviderRegistry([provider]),
            llm=llm,
            clock=clock,
        )
        c = TestClient(app)
        c.__enter__()
        clients.append(c)
        return c

    yield build
    for c in clients:
        c.__exit__(None, None, None)


def report(client: TestClient, url: str = THYAO_URL) -> dict[str, Any]:
    r = client.get(url)
    assert r.status_code == 200, r.text
    body: dict[str, Any] = r.json()
    return body


def state(client: TestClient) -> Any:
    assert isinstance(client.app, FastAPI)
    return client.app.state


def run(client: TestClient, fn: Callable[[], Any]) -> Any:
    assert client.portal is not None
    return client.portal.call(fn)


# ── layers ───────────────────────────────────────────────
def test_report_carries_the_market_context(make: Callable[..., TestClient]) -> None:
    body = report(make())
    regime = body["market_regime"]
    assert (regime["kind"], regime["benchmark"]) == ("bear_volatile", XU100)
    assert regime["benchmark_name"] == "BIST 100"
    assert regime["as_of"].startswith("2026-11-20")

    factors = body["factors"]
    rs, volume, valuation = (factors[k] for k in ("relative_strength", "volume", "valuation"))
    assert rs["alpha_20d"] == pytest.approx(rs["return_20d"] - rs["benchmark_20d"], abs=2e-6)
    assert rs["benchmark_20d"] == pytest.approx(np.exp(-0.04) - 1, abs=1e-5)
    assert volume["ratio"] > 1.5
    assert (valuation["pe"], valuation["pb"], valuation["source"]) == (3.1, 0.4, "İş Yatırım")
    assert 0 < valuation["effect"] <= 0.02

    total = factors["technical_base"] + factors["regime_effect"] + rs["effect"] + volume["effect"]
    assert body["scores"]["technical"] == pytest.approx(total)
    assert body["risks"][0].startswith("Genel piyasa baskısı: BIST 100")
    assert len(body["risks"]) <= 5

    level = body["invalidation_level"]
    assert level == round(level, 2)
    assert body["invalidation_condition"].endswith("senaryosunu geçersiz kılar")
    below = "altında" in body["invalidation_condition"]
    assert (level < body["last_price"]) is below
    probs = {s["kind"]: s["probability"] for s in body["scenarios"]}
    assert below is (probs["bullish"] >= probs["bearish"])


def test_us_stocks_use_the_sp500_and_have_no_key_figures(
    make: Callable[..., TestClient],
) -> None:
    body = report(make(), "/api/v1/assets/NASDAQ:AAPL/analysis?horizon=medium")
    assert body["market_regime"]["benchmark"] == SPY
    assert body["factors"]["relative_strength"]["benchmark_name"] == "S&P 500"
    assert body["factors"]["volume"] is not None  # daily bars, although the report is weekly
    assert body["factors"]["valuation"] is None
    assert body["catalysts"] == []
    assert "$" in body["invalidation_condition"]
    assert "haftalık kapanış" in body["invalidation_condition"]


def test_funds_skip_every_layer(mocked: respx.MockRouter, clock: MutableClock) -> None:
    app = create_app(test_settings(macro_enabled=False), llm=None, clock=clock)
    with TestClient(app) as c:
        body = report(c, "/api/v1/assets/TEFAS:AFT/analysis")
    assert body["market_regime"] is None
    assert body["factors"] == {
        "technical_base": body["scores"]["technical"],
        "regime_effect": 0.0,
        "relative_strength": None,
        "sector_relative_strength": None,
        "volume": None,
        "valuation": None,
    }
    level = body["invalidation_level"]
    assert level == round(level, 6)
    assert "açıklanan günlük fiyat" in body["invalidation_condition"]


def test_missing_context_changes_nothing_else(
    make: Callable[..., TestClient], provider: IndexProvider, mocked: respx.MockRouter
) -> None:
    provider.failing = {XU100}
    mocked.get(PAGE_URL).mock(return_value=httpx.Response(503))
    client = make()

    async def no_figures(_: Symbol) -> Any:
        raise ProviderUnavailableError("down")

    state(client).fundamentals_service._fallback.company = no_figures
    body = report(client)
    assert body["market_regime"] is None
    assert body["factors"]["relative_strength"] is None
    assert body["factors"]["valuation"] is None
    assert body["factors"]["volume"] is not None
    assert not any("Genel piyasa" in r for r in body["risks"])
    assert body["invalidation_level"] is not None


def test_the_benchmark_itself_has_no_relative_strength(make: Callable[..., TestClient]) -> None:
    body = report(make(), "/api/v1/assets/NYSE:SPY/analysis")
    assert body["market_regime"]["benchmark"] == SPY
    assert body["factors"]["relative_strength"] is None


def test_regime_is_loaded_once_per_session(
    make: Callable[..., TestClient], provider: IndexProvider, clock: MutableClock
) -> None:
    client = make(price_cache_ttl_seconds=0)
    regimes = state(client).regime_service

    def loads() -> int:
        return sum(1 for name, *_ in provider.calls if name == XU100)

    async def get() -> Any:
        return await regimes.get(Market.BIST)

    first = run(client, get)
    assert first.regime.kind == "bear_volatile"
    clock.advance(hours=14)  # Monday 05:00 Istanbul: Friday's is still the last session
    run(client, get)
    assert loads() == 1
    clock.now = datetime.fromisoformat("2026-11-23T17:00:00+00:00")  # Monday after the close
    provider.failing = {XU100}
    assert run(client, get) is not None  # the last one keeps being served
    provider.failing = set()
    run(client, get)
    assert loads() == 2
    clock.advance(days=14)
    provider.failing = {XU100}
    assert run(client, get) is None  # too old

    async def fund() -> Any:
        return await regimes.get(Market.TEFAS)

    assert run(client, fund) is None


# ── narrative ────────────────────────────────────────────
def test_narrative_may_quote_the_new_numbers(make: Callable[..., TestClient]) -> None:
    def quoting(user: str) -> BaseModel:
        def fact(marker: str) -> str:
            line = next(x for x in user.splitlines() if marker in x)
            return line.split(". ", 1)[1]

        condition = fact("Geçersiz kılma").split("seviyesi: ")[1]
        volume, regime, alpha = fact("hacim 20"), fact("Genel piyasa"), fact("Endekse göre")
        out = default_narrative(user)
        assert isinstance(out, NarrativeOut)
        return out.model_copy(
            update={"bullish_thesis": condition, "rationale": [volume, regime, alpha, IMPACT]}
        )

    llm = FakeLLM(narrative=quoting)
    body = report(make(llm), f"{THYAO_URL}?horizon=medium")
    assert body["mode"] == "llm", body["fallback_reason"]
    context = next(u for n, _, u in llm.calls if n == "NarrativeOut")
    assert f'type="yeni iş ilişkisi">{IMPACT}</catalyst>' in context
    assert '"market_regime": "bear_volatile"' in context
    assert "F/K 3,10" in context
    assert body["risks"][0].startswith("Genel piyasa baskısı")  # added to the LLM's risks too


def test_an_invented_invalidation_level_is_rejected(make: Callable[..., TestClient]) -> None:
    def inventing(user: str) -> BaseModel:
        out = default_narrative(user)
        assert isinstance(out, NarrativeOut)
        return out.model_copy(update={"bullish_thesis": "Senaryo 4321,98 ₺ altında geçersizdir."})

    body = report(make(FakeLLM(narrative=inventing)))
    assert body["fallback_reason"] == "guard_rejected"
    assert "4321,98" not in str(body)


# ── KAP catalysts ────────────────────────────────────────
def test_disclosure_text_is_read_once_and_reported(
    make: Callable[..., TestClient], mocked: respx.MockRouter
) -> None:
    llm = FakeLLM()
    client = make(llm, analysis_cache_ttl_seconds=0)
    body = report(client, f"{THYAO_URL}?horizon=medium")
    first = body["catalysts"][0]
    assert first["id"] == DISCLOSURE
    assert first["importance"] == "high"
    assert (first["catalyst_type"], first["impact_summary"]) == ("yeni_is_iliskisi", IMPACT)
    assert first["url"].endswith("/tr/Bildirim/1695191")
    page = mocked.get(url__regex=KAP_PAGE_REGEX)
    pages = [str(c.request.url) for c in mocked.calls if "/Bildirim/" in str(c.request.url)]
    assert len(pages) == len(set(pages))
    assert not any("1700461" in u for u in pages)  # SPK notice: nothing to read
    prompt = next(u for n, _, u in llm.calls if n == "CatalystsOut")
    assert "1.600.000 USD" in prompt

    report(client, f"{THYAO_URL}?horizon=medium")
    assert len([c for c in mocked.calls if "/Bildirim/" in str(c.request.url)]) == len(pages)
    assert llm.count(CatalystsOut) == 1
    assert page is not None


def test_unreadable_pages_fall_back_to_the_title(
    make: Callable[..., TestClient], mocked: respx.MockRouter
) -> None:
    mocked.get(url__regex=KAP_PAGE_REGEX).mock(return_value=httpx.Response(503))
    llm = FakeLLM()
    client = make(llm)
    body = report(client, f"{THYAO_URL}?horizon=medium")
    assert body["mode"] == "llm"
    first = body["catalysts"][0]
    assert first["title"].endswith("Özel Durum Açıklaması (Genel)")
    assert (first["catalyst_type"], first["impact_summary"]) == ("diger", None)
    assert llm.count(CatalystsOut) == 0

    async def attempts() -> Any:
        return await state(client).news_repository.details([DISCLOSURE])

    assert run(client, attempts) == {}


@pytest.mark.parametrize(
    "answer",
    [
        LLMError("down"),
        LLMError("bad", reason="invalid_output"),
        CatalystsOut(results=[]),
        CatalystsOut(
            results=[CatalystJudgement(id="kap-x", catalyst_type="temettu", impact_summary="x.")]
        ),
        CatalystsOut(
            results=[
                CatalystJudgement(
                    id=DISCLOSURE,
                    catalyst_type="diger",
                    impact_summary="Ciro 99 milyon USD arttı.",
                )
            ]
        ),
    ],
)
def test_bad_extractions_never_reach_the_report(
    make: Callable[..., TestClient], answer: BaseModel | Exception
) -> None:
    llm = FakeLLM(catalysts=lambda _u: answer)
    body = report(make(llm), f"{THYAO_URL}?horizon=medium")
    assert body["mode"] == "llm"
    assert all(c["impact_summary"] is None for c in body["catalysts"])
    assert body["catalysts"]


def test_pages_are_not_requested_without_an_llm(
    make: Callable[..., TestClient], mocked: respx.MockRouter
) -> None:
    body = report(make(None), f"{THYAO_URL}?horizon=medium")
    assert not [c for c in mocked.calls if "/Bildirim/" in str(c.request.url)]
    assert body["catalysts"][0]["impact_summary"] is None


def test_scheduler_reads_followed_stocks_and_gives_up_on_broken_pages(
    make: Callable[..., TestClient], mocked: respx.MockRouter, clock: MutableClock
) -> None:
    client = make(FakeLLM())
    details = state(client).kap_detail_service
    run(client, state(client).news_service.refresh_directory)
    assert run(client, details.run) == 0  # nobody follows anything

    headers = {"X-Device-Id": "device-kap-0001"}
    added = client.post("/api/v1/watchlist", json={"symbol": "BIST:THYAO"}, headers=headers)
    assert added.status_code == 200
    run(client, state(client).news_service.refresh_tracked)
    mocked.get(url__regex=KAP_PAGE_REGEX).mock(return_value=httpx.Response(200, text="<p>hata</p>"))
    for _ in range(4):
        assert run(client, details.run) == 0
    pages = [str(c.request.url) for c in mocked.calls if "/Bildirim/1695191" in str(c.request.url)]
    assert len(pages) == 3  # then the title is all there is


def test_details_are_removed_with_their_disclosure(
    make: Callable[..., TestClient], clock: MutableClock
) -> None:
    client = make(FakeLLM())
    report(client, f"{THYAO_URL}?horizon=medium")
    repo = state(client).news_repository

    async def count() -> int:
        return len(await repo.details([DISCLOSURE]))

    async def prune() -> int:
        removed: int = await repo.prune(clock() + timedelta(days=1))
        return removed

    assert run(client, count) == 1
    assert run(client, prune) > 0
    assert run(client, count) == 0
