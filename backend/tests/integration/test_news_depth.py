"""KAP attachments, 72-hour stories and the macro agenda, end to end."""

from collections.abc import Callable, Iterator
from dataclasses import dataclass, replace
from datetime import date, timedelta
from typing import Any

import httpx
import pytest
import respx
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.core.errors import ProviderUnavailableError
from app.domain.symbols import Symbol
from app.llm.client import LLMError
from app.macro.text import MacroOut
from app.main import create_app
from app.news.collectors.kap import DISCLOSURES_URL
from app.news.kap_detail import CatalystJudgement, CatalystsOut
from app.news.repository import NewsQuery, SentimentUpdate
from app.news.types import RawNewsItem
from app.providers.base import PriceFrame
from app.providers.registry import ProviderRegistry
from app.schemas.common import Interval
from tests.conftest import FakePriceProvider, make_ohlcv, test_settings
from tests.fakes import FakeLLM, default_catalysts
from tests.integration.conftest import KAP_PAGE_REGEX, MutableClock
from tests.pdf import java_wrapped, make_pdf

THYAO, GARAN, AAPL = "BIST:THYAO", "BIST:GARAN", "NASDAQ:AAPL"
SMALL = "BIST:ACSEL"  # not in BIST 30
FILE_URL = "https://www.kap.org.tr/tr/api/file/download/" + "a" * 32
LINES = [f"Satir {i}: sozlesme bedeli 1.600.000 USD, musteri Konya Selcuklu" for i in range(8)]
PDF = java_wrapped(make_pdf([LINES]))
PAGE = (
    "<html><body><button>YAZDIR</button><p>{body}</p>"
    "<p>Yukarıdaki açıklamalarımızın doğru olduğunu beyan ederiz.</p>"
    f'<a href="{FILE_URL}"><span>Ek.pdf</span></a></body></html>'
)
GENERAL = "Özel Durum Açıklaması (Genel)"
SHORT = "Açıklama ekte sunulmuştur."
MACRO_TR = "Borsa İstanbul ana endeksi ve TCMB faiz kararı günün gündeminde."
MACRO_US = "ABD piyasalarında Fed faiz kararı izleniyor."


class Provider(FakePriceProvider):
    down = False
    late = False  # single stocks arrive one session after the index

    async def get_bars(
        self, symbol: Symbol, interval: Interval, start: Any, end: Any
    ) -> PriceFrame:
        if self.down and symbol.code in ("XU100", "SPY"):
            raise ProviderUnavailableError("down")
        frame = await super().get_bars(symbol, interval, start, end)
        if self.late and symbol.code not in ("XU100", "SPY"):
            return replace(frame, bars=frame.bars.iloc[:-1])
        return frame


@dataclass
class Env:
    client: TestClient
    provider: Provider
    clock: MutableClock
    llm: FakeLLM

    @property
    def state(self) -> Any:
        assert isinstance(self.client.app, FastAPI)
        return self.client.app.state

    def call(self, fn: Callable[..., Any], *args: Any) -> Any:
        assert self.client.portal is not None
        return self.client.portal.call(fn, *args)

    def read_disclosures(self) -> int:
        done: int = self.call(self.state.kap_detail_service.run)
        return done

    def details(self, *ids: str) -> dict[str, Any]:
        found: dict[str, Any] = self.call(self.state.news_repository.details, list(ids))
        return found

    def report(self, symbol: str = THYAO) -> dict[str, Any]:
        r = self.client.get(f"/api/v1/assets/{symbol}/analysis")
        assert r.status_code == 200, r.text
        body: dict[str, Any] = r.json()
        return body

    def store(
        self,
        number: int,
        *symbols: str,
        title: str | None = None,
        category: str = GENERAL,
        hours: float = 1,
        kap: bool = True,
        importance: str = "high",
        material: bool | None = True,
        score: float = 0.5,
        source: str = "aa_ekonomi",
    ) -> str:
        at = self.clock() - timedelta(hours=hours)
        item = RawNewsItem(
            kind="kap_disclosure" if kap else "news",
            source="kap" if kap else source,
            source_name="KAP" if kap else "AA Ekonomi",
            region="TR",
            language="tr",
            title=title or f"ŞİRKET A.Ş. — {category}",
            url=f"https://example.com/{number}",
            published_at=at,
            fetched_at=at,
            external_id=str(number) if kap else None,
            category=category if kap else None,
            importance=importance,  # type: ignore[arg-type]
            symbols=dict.fromkeys(symbols, "source"),
        )
        repo = self.state.news_repository
        self.call(repo.save, [item])
        rows, _ = self.call(repo.query, NewsQuery(limit=100))
        news_id: str = next(r.id for r in rows if r.url == item.url)
        if material is not None:
            label = "bullish" if score > 0 else "bearish"
            update = SentimentUpdate(
                news_id=news_id,
                label=label,
                score=score,
                confidence=0.8,
                material=material,
                reason=None,
                model="test",
                prompt_version="test",
                scored_at=at,
            )
            self.call(repo.save_sentiment, [update])
        return news_id


@pytest.fixture
def make(mocked: respx.MockRouter) -> Iterator[Callable[..., Env]]:
    mocked.post(DISCLOSURES_URL).mock(return_value=httpx.Response(200, json=[]))
    clients: list[TestClient] = []

    def build(**settings: Any) -> Env:
        provider, clock, llm = Provider(make_ohlcv(400)), MutableClock(), FakeLLM()
        llm.handlers[MacroOut] = lambda _: MacroOut(turkey=MACRO_TR, usa=MACRO_US)
        app = create_app(
            test_settings(**settings), registry=ProviderRegistry([provider]), llm=llm, clock=clock
        )
        client = TestClient(app)
        client.__enter__()
        clients.append(client)
        return Env(client, provider, clock, llm)

    yield build
    for c in clients:
        c.__exit__(None, None, None)


def page(mocked: respx.MockRouter, body: str = SHORT) -> respx.Route:
    route = mocked.get(url__regex=KAP_PAGE_REGEX)
    return route.mock(return_value=httpx.Response(200, text=PAGE.format(body=body)))


def attachment(mocked: respx.MockRouter, response: httpx.Response | Exception) -> respx.Route:
    route = mocked.get(FILE_URL)
    if isinstance(response, Exception):
        return route.mock(side_effect=response)
    return route.mock(return_value=response)


# ── attachments ──────────────────────────────────────────
def test_an_attachment_is_downloaded_and_extracted_once(
    make: Callable[..., Env], mocked: respx.MockRouter
) -> None:
    page(mocked)
    file = attachment(mocked, httpx.Response(200, content=PDF))
    env = make(analysis_cache_ttl_seconds=0)
    news_id = env.store(1, THYAO)
    assert env.read_disclosures() == 1
    row = env.details(news_id)[news_id]
    assert (row.attachment_status, row.attachment_url) == ("read", FILE_URL)
    assert "1.600.000 USD" in row.attachment_text
    prompt = next(u for name, _, u in env.llm.calls if name == "CatalystsOut")
    assert "<attachment>" in prompt
    assert "1.600.000 USD" in prompt

    assert env.read_disclosures() == 0
    catalyst = env.report()["catalysts"][0]
    assert catalyst["catalyst_type"] == "yeni_is_iliskisi"
    assert "1.600.000 USD" in catalyst["impact_summary"]
    assert file.call_count == 1
    assert env.llm.count(CatalystsOut) == 1


@pytest.mark.parametrize(
    ("response", "status"),
    [
        (httpx.Response(503), "failed"),
        (httpx.Response(404), "failed"),
        (httpx.ReadTimeout("slow"), "failed"),
        (httpx.Response(200, content=b"<html>Request Rejected</html>"), "no_text"),
        (httpx.Response(200, content=java_wrapped(make_pdf([[]]))), "no_text"),
        (httpx.Response(200, content=b"%PDF-1.7 " + b"x" * 10_000), "too_large"),
    ],
)
def test_without_a_readable_attachment_the_page_is_used(
    make: Callable[..., Env],
    mocked: respx.MockRouter,
    response: httpx.Response | Exception,
    status: str,
) -> None:
    page(mocked)
    attachment(mocked, response)
    env = make(kap_attachment_max_bytes=10_000)
    news_id = env.store(1, THYAO)
    assert env.read_disclosures() == 1  # from the text of the page
    row = env.details(news_id)[news_id]
    assert (row.attachment_status, row.attachment_text, row.body) == (status, None, SHORT)
    prompt = next(u for name, _, u in env.llm.calls if name == "CatalystsOut")
    assert "<attachment>" not in prompt


def test_numbers_that_are_not_in_the_attachment_are_rejected(
    make: Callable[..., Env], mocked: respx.MockRouter
) -> None:
    page(mocked)
    attachment(mocked, httpx.Response(200, content=PDF))
    env = make()
    news_id = env.store(1, THYAO)
    env.llm.handlers[CatalystsOut] = lambda _: CatalystsOut(
        results=[
            CatalystJudgement(
                id=news_id,
                catalyst_type="yeni_is_iliskisi",
                impact_summary="Sözleşmenin bedeli 2.600.000 USD olarak açıklandı.",
            )
        ]
    )
    env.read_disclosures()
    row = env.details(news_id)[news_id]
    assert (row.catalyst_type, row.impact_summary) == ("yeni_is_iliskisi", None)


def test_attachments_can_be_switched_off(
    make: Callable[..., Env], mocked: respx.MockRouter
) -> None:
    page(mocked)
    file = attachment(mocked, httpx.Response(200, content=PDF))
    env = make(kap_attachment_enabled=False)
    env.store(1, THYAO)
    assert env.read_disclosures() == 1
    assert not file.called


def test_a_failed_extraction_downloads_nothing_again(
    make: Callable[..., Env], mocked: respx.MockRouter
) -> None:
    pages = page(mocked)
    file = attachment(mocked, httpx.Response(200, content=PDF))
    env = make()
    env.llm.handlers[CatalystsOut] = lambda _: LLMError("down", reason="unavailable")
    env.store(1, THYAO)
    assert env.read_disclosures() == 0
    env.llm.handlers[CatalystsOut] = default_catalysts
    assert env.read_disclosures() == 1
    assert (pages.call_count, file.call_count) == (1, 1)
    assert "1.600.000 USD" in env.llm.calls[-1][2]


# ── scope and quotas ─────────────────────────────────────
def test_the_radar_universe_is_read_although_nobody_follows_it(
    make: Callable[..., Env], mocked: respx.MockRouter
) -> None:
    page(mocked, body="x" * 500)
    env = make()
    ours = env.store(1, GARAN)
    unscored = env.store(2, GARAN, material=None)
    routine = env.store(3, GARAN, material=False)
    minor = env.store(4, GARAN, material=None, importance="medium")
    outside = env.store(5, SMALL)
    assert env.read_disclosures() == 2
    found = env.details(ours, unscored, routine, minor, outside)
    assert set(found) == {ours, unscored}

    assert make(kap_detail_radar_universe=False).read_disclosures() == 0


def test_followed_stocks_come_first(make: Callable[..., Env], mocked: respx.MockRouter) -> None:
    page(mocked, body="x" * 500)
    env = make(kap_detail_max_per_run=1)
    followed = env.store(1, SMALL, hours=20)
    env.store(2, GARAN, hours=1)
    env.call(env.state.news_service.refresh_directory)
    r = env.client.post(
        "/api/v1/watchlist", json={"symbol": SMALL}, headers={"X-Device-Id": "device-depth-001"}
    )
    assert r.status_code == 200, r.text
    assert env.read_disclosures() == 1
    assert followed in env.details(followed)


def test_page_quota_per_hour_and_day(make: Callable[..., Env], mocked: respx.MockRouter) -> None:
    pages = page(mocked, body="x" * 500)
    env = make(kap_detail_max_per_hour=2, kap_detail_max_per_day=3)
    for i in range(6):
        env.store(i, GARAN, hours=i + 1)
    assert env.read_disclosures() == 2
    assert env.read_disclosures() == 0
    env.clock.advance(hours=1.1)
    assert env.read_disclosures() == 1  # the third of the day
    env.clock.advance(hours=1.1)
    assert env.read_disclosures() == 0
    assert pages.call_count == 3
    env.clock.advance(hours=24)
    assert env.read_disclosures() == 2


def test_attachment_quota(make: Callable[..., Env], mocked: respx.MockRouter) -> None:
    page(mocked)
    file = attachment(mocked, httpx.Response(200, content=PDF))
    env = make(kap_attachment_max_per_hour=1)
    ids = [env.store(i, GARAN, hours=i + 1) for i in range(3)]
    assert env.read_disclosures() == 3  # the others from their page
    assert file.call_count == 1
    found = env.details(*ids)
    assert sorted(found[i].attachment_status for i in ids) == ["quota", "quota", "read"]


# ── stories ──────────────────────────────────────────────
COPIES = (
    "Türk Hava Yolları Airbus ile yeni uçak siparişi sözleşmesi imzaladı",
    "THY, Airbus ile uçak siparişi sözleşmesi imzaladı",
    "Airbus ve THY uçak siparişi sözleşmesini imzaladı",
    "THY'den Airbus'a uçak siparişi: sözleşme imzaladı",
)


def test_the_report_groups_the_news_of_three_days(make: Callable[..., Env]) -> None:
    env = make()
    for i, title in enumerate(COPIES):
        env.store(i, THYAO, kap=False, title=title, hours=58 - i)
    env.store(10, THYAO, kap=False, title="THY yolcu sayısında rekor kırdı", hours=30)
    env.store(11, THYAO, kap=False, title="THY kargo terminalini açtı", hours=2)
    env.store(12, THYAO, GARAN, kap=False, title="Havacılık ve banka hisseleri", hours=2)
    env.store(13, THYAO, kap=False, title="THY eski haber", hours=80)
    env.store(14, THYAO, kap=False, title="THY tanıtım filmi", hours=3, material=False)
    body = env.report()
    flow = body["news_flow"]
    assert (flow["window_hours"], flow["story_count"], flow["direction"]) == (72, 3, "bullish")
    assert flow["streak_days"] == 3
    assert 0 < flow["news_momentum"] <= 1
    assert {s["direction"] for s in flow["stories"]} == {"bullish"}
    prompt = next(u for name, _, u in env.llm.calls if name == "NarrativeOut")
    assert "3 ayrı olayda toplandı" in prompt


def test_copies_do_not_change_the_news_score(make: Callable[..., Env]) -> None:
    scores = []
    for titles in (COPIES[:1], COPIES):
        env = make()
        for i, title in enumerate(titles):
            env.store(i, THYAO, kap=False, title=title, hours=5)
        scores.append(env.report()["scores"]["sentiment"])
    assert scores[0] == pytest.approx(scores[1])
    assert scores[0] is not None


def test_without_material_news_there_is_no_flow(make: Callable[..., Env]) -> None:
    assert make().report(AAPL)["news_flow"] is None


# ── macro ────────────────────────────────────────────────
def macro_news(env: Env) -> None:
    env.store(50, kap=False, title="TCMB politika faizini sabit tuttu", hours=3, material=None)
    env.store(51, kap=False, title="Fed faiz kararını açıkladı", hours=2, material=None)
    # an unknown source, and news about one company
    env.store(
        52, kap=False, title="TÜİK enflasyonu açıkladı", hours=1, material=None, source="blog"
    )


def test_the_report_carries_the_macro_agenda(make: Callable[..., Env]) -> None:
    env = make(analysis_cache_ttl_seconds=0)
    macro_news(env)
    body = env.report()
    macro = body["macro"]
    assert macro["mode"] == "llm"
    assert [(b["section"], b["text"]) for b in macro["bullets"]] == [
        ("tr", MACRO_TR),
        ("us", MACRO_US),
    ]
    assert {h["category"] for h in macro["headlines"]} == {"tcmb_faiz", "fed_faiz"}
    assert any(f.startswith("BIST 100 ") for f in macro["facts"])
    assert any(f.startswith("USD/TRY") for f in macro["facts"])
    prompt = next(u for name, _, u in env.llm.calls if name == "NarrativeOut")
    assert "<macro>" in prompt
    assert MACRO_TR in prompt

    us = env.report(AAPL)["macro"]
    assert [b["section"] for b in us["bullets"]] == ["us"]
    assert not any("BIST" in f or "USD/TRY" in f for f in us["facts"])
    assert env.llm.count(MacroOut) == 1  # once for both


def test_a_report_names_the_sessions_its_parts_end_on(make: Callable[..., Env]) -> None:
    env = make(analysis_cache_ttl_seconds=0)
    macro_news(env)
    same = env.report()
    assert not any("Kıyas tarihleri" in r for r in same["rationale"])
    session = date.fromisoformat(same["macro"]["index_session"])
    assert any(f"{session:%d.%m.%Y} seansında" in f for f in same["macro"]["facts"])
    prompt = [u for name, _, u in env.llm.calls if name == "NarrativeOut"][-1]
    assert f"{session:%d.%m.%Y} kapanışına göre son 5 işlem gününde varlık" in prompt

    other = make(analysis_cache_ttl_seconds=0)
    other.provider.late = True
    macro_news(other)
    body = other.report()
    own = date.fromisoformat(body["factors"]["relative_strength"]["as_of"][:10])
    assert own < session
    assert body["macro"]["index_session"] == session.isoformat()
    note = body["rationale"][-1]
    assert note.startswith("Kıyas tarihleri")
    assert f"{own:%d.%m.%Y}" in note
    assert f"{session:%d.%m.%Y}" in note
    assert other.report(AAPL)["macro"]["index_session"] is not None


def test_the_macro_agenda_does_not_change_any_score(make: Callable[..., Env]) -> None:
    with_macro, without = make(), make(macro_enabled=False)
    macro_news(with_macro)
    macro_news(without)
    a, b = with_macro.report(), without.report()
    assert a["macro"] is not None
    assert b["macro"] is None
    for key in ("scores", "scenarios", "confidence", "factors"):
        assert a[key] == b[key]
    prompt = next(u for name, _, u in without.llm.calls if name == "NarrativeOut")
    assert "<macro>" not in prompt


@pytest.mark.parametrize(
    "answer",
    [
        LLMError("down"),
        MacroOut(turkey="TCMB politika faizini yüzde 35,5'e indirdi.", usa="Fed faizi yükselecek."),
        MacroOut(turkey=None, usa=None),
    ],
)
def test_bad_macro_texts_are_replaced_by_the_template(
    make: Callable[..., Env], answer: BaseModel | Exception
) -> None:
    env = make()
    env.llm.handlers[MacroOut] = lambda _: answer
    macro_news(env)
    macro = env.report()["macro"]
    assert macro["mode"] == "template"
    assert len(macro["bullets"]) == 2
    assert macro["bullets"][0]["text"].startswith("BIST 100 ")
    assert "35,5" not in str(macro)


def test_one_text_per_input_and_a_daily_limit(make: Callable[..., Env]) -> None:
    env = make(macro_llm_max_per_day=2)
    service = env.state.macro_service
    macro_news(env)
    assert env.call(service.refresh) is True
    assert env.call(service.refresh) is False  # nothing new
    assert env.llm.count(MacroOut) == 1
    env.store(
        60, kap=False, title="Merkez Bankası faiz kararını açıkladı", hours=0.5, material=None
    )
    assert env.call(service.refresh) is True
    assert env.llm.count(MacroOut) == 2
    env.store(61, kap=False, title="PPK faiz özeti yayımlandı", hours=0.2, material=None)
    assert env.call(service.refresh) is True  # the template from here on
    assert env.llm.count(MacroOut) == 2
    env.clock.advance(hours=24)
    assert env.call(service.refresh) is True  # a new day
    assert env.llm.count(MacroOut) == 3


def test_missing_prices_leave_the_exchange_rate(make: Callable[..., Env]) -> None:
    env = make()
    env.provider.down = True
    facts = env.report()["macro"]["facts"]
    assert len(facts) == 1
    assert facts[0].startswith("USD/TRY")


def test_a_broken_macro_service_does_not_cost_the_report(
    make: Callable[..., Env], monkeypatch: pytest.MonkeyPatch
) -> None:
    env = make()

    async def broken() -> bool:
        raise RuntimeError("bug")

    monkeypatch.setattr(env.state.macro_service, "refresh", broken)
    body = env.report()
    assert body["macro"] is None
    assert body["mode"] == "llm"


def test_old_agendas_are_not_shown(
    make: Callable[..., Env], monkeypatch: pytest.MonkeyPatch
) -> None:
    env = make()
    macro_news(env)
    assert env.call(env.state.macro_service.refresh) is True

    async def nothing() -> bool:
        return False

    monkeypatch.setattr(env.state.macro_service, "refresh", nothing)
    env.clock.advance(hours=37)
    assert env.report()["macro"] is None
