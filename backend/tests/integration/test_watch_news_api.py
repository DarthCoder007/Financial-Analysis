"""Breaking developments and the daily news summary of the watchlist, end to end."""

from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import pandas as pd
import pytest
import respx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.disclaimer import get_disclaimer
from app.llm.client import LLMError
from app.main import create_app
from app.news.daily_summary import EMPTY_MESSAGE, FUND_NOTE, NO_WATCHLIST_MESSAGE, SummaryOut
from app.news.normalize import canonical_url, sha256
from app.news.repository import SentimentUpdate, item_id
from app.news.types import RawNewsItem
from app.providers.registry import ProviderRegistry
from tests.conftest import FakePriceProvider, test_settings
from tests.fakes import FakeLLM
from tests.integration.conftest import NOW, MutableClock

DEV = {"X-Device-Id": "device-watch-news-1"}
OTHER = {"X-Device-Id": "device-watch-news-2"}
BREAKING = "/api/v1/news/breaking"
SUMMARY = "/api/v1/news/watchlist-daily-summary"


def _bullets(user: str) -> SummaryOut:
    bullets = []
    if 'code="THYAO"' in user:
        ref = user.split('code="THYAO"')[0].rsplit('ref="', 1)[1].split('"')[0]
        bullets.append({"text": "THYAO, yeni bir sözleşme imzaladığını duyurdu.", "ids": [ref]})
    if 'code="AAPL"' in user:
        ref = user.split('code="AAPL"')[0].rsplit('ref="', 1)[1].split('"')[0]
        bullets.append({"text": "AAPL hakkında yeni bir ürün haberi yayımlandı.", "ids": [ref]})
    return SummaryOut.model_validate({"bullets": bullets})


@pytest.fixture
def clock() -> MutableClock:
    return MutableClock(NOW)


@pytest.fixture
def llm() -> FakeLLM:
    fake = FakeLLM()
    fake.handlers[SummaryOut] = _bullets
    return fake


@pytest.fixture
def settings() -> Settings:
    return test_settings()


@pytest.fixture
def client(
    mocked: respx.MockRouter, clock: MutableClock, llm: FakeLLM, settings: Settings
) -> Iterator[TestClient]:
    idx = pd.bdate_range(end=NOW.date(), periods=150, tz="UTC", name="t")
    data = pd.DataFrame(100.0, index=idx, columns=["open", "high", "low", "close", "volume"])
    provider = FakePriceProvider(data)
    app = create_app(settings, registry=ProviderRegistry([provider]), llm=llm, clock=clock)
    with TestClient(app) as c:
        yield c


def state(client: TestClient) -> Any:
    assert isinstance(client.app, FastAPI)
    return client.app.state


def follow(client: TestClient, *symbols: str, headers: dict[str, str] = DEV) -> None:
    repo = state(client).watchlist_service._repo
    assert client.portal is not None
    for symbol in symbols:
        client.portal.call(repo.add, headers["X-Device-Id"], symbol, NOW)


def hold(client: TestClient, symbol: str, headers: dict[str, str] = DEV) -> None:
    r = client.put(
        f"/api/v1/portfolio/{symbol}", json={"quantity": 10, "average_cost": 90}, headers=headers
    )
    assert r.status_code == 200, r.text


def add(
    client: TestClient,
    key: str,
    *,
    kind: str = "kap_disclosure",
    symbols: tuple[str, ...] = ("BIST:THYAO",),
    hours_ago: float = 2,
    importance: str = "high",
    material: bool | None = True,
    score: float = 0.3,
    confidence: float = 0.8,
    label: str = "bullish",
    title: str | None = None,
) -> str:
    repo = state(client).news_repository
    at = NOW - timedelta(hours=hours_ago)
    kap = kind == "kap_disclosure"
    item = RawNewsItem(
        kind=kind,  # type: ignore[arg-type]
        source="kap" if kap else "bloomberght",
        source_name="KAP" if kap else "Bloomberg HT",
        region="TR",
        language="tr",
        title=title or f"Şirket — Bildirim {key}",
        url=f"https://www.kap.org.tr/tr/Bildirim/{key}" if kap else f"https://x.example/{key}",
        published_at=at,
        fetched_at=at,
        category="Özel Durum Açıklaması (Genel)" if kap else None,
        external_id=key if kap else None,
        importance=importance,  # type: ignore[arg-type]
        symbols=dict.fromkeys(symbols, "source"),
    )
    assert client.portal is not None
    client.portal.call(repo.save, [item])
    news_id = item_id(item, sha256(canonical_url(item.url)))
    if material is not None:
        update = SentimentUpdate(
            news_id=news_id,
            label=label,
            score=score,
            confidence=confidence,
            material=material,
            reason="Gerekçe cümlesi.",
            model="test",
            prompt_version="test",
            scored_at=at,
        )
        client.portal.call(repo.save_sentiment, [update])
    return news_id


# ── breaking ───────────────────────────────────────────────────────────────


def test_breaking_lists_critical_kap_and_strong_news_of_followed_assets(
    client: TestClient,
) -> None:
    follow(client, "BIST:THYAO")
    hold(client, "BIST:ASELS")
    add(client, "1001")  # critical KAP of a followed asset
    add(client, "1002", importance="medium")  # not important enough
    add(client, "1003", material=False)  # noise
    add(client, "1004", material=None)  # unscored: weight unknown
    add(client, "1005", hours_ago=30)  # older than a day
    add(client, "1006", symbols=("BIST:GARAN",))  # not followed
    add(client, "n1", kind="news", symbols=("BIST:ASELS",), score=-0.6, label="bearish")
    add(client, "n2", kind="news", symbols=("BIST:ASELS",), score=0.3, title="Zayıf haber")
    add(client, "n3", kind="news", symbols=("BIST:ASELS", "BIST:THYAO"), score=0.9)  # two firms

    r = client.get(BREAKING, headers=DEV)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["disclaimer"] == get_disclaimer()
    assert body["window_hours"] == 24
    found = {(i["symbol"], i["news_id"], i["reason"]) for i in body["items"]}
    assert ("BIST:THYAO", "kap-1001", "critical_kap") in found
    assert {i["news_id"] for i in body["items"]} & {"kap-1002", "kap-1003", "kap-1004"} == set()
    assert {i["news_id"] for i in body["items"]} & {"kap-1005", "kap-1006"} == set()
    strong = [i for i in body["items"] if i["reason"] == "strong_news"]
    assert [(i["symbol"], i["direction"], i["in_portfolio"]) for i in strong] == [
        ("BIST:ASELS", "bearish", True)
    ]
    thyao = next(i for i in body["items"] if i["news_id"] == "kap-1001")
    assert thyao["id"] == "kap-1001-BIST:THYAO"
    assert thyao["in_watchlist"]
    assert not thyao["in_portfolio"]
    # another owner follows nothing: nothing to show
    assert client.get(BREAKING, headers=OTHER).json()["items"] == []


def test_breaking_caps_items_per_asset_and_needs_an_owner(client: TestClient) -> None:
    follow(client, "BIST:THYAO")
    for n in range(4):
        add(client, f"20{n}", hours_ago=1 + n)
    items = client.get(BREAKING, headers=DEV).json()["items"]
    assert [i["news_id"] for i in items] == ["kap-200", "kap-201"]  # newest two
    assert client.get(BREAKING).status_code == 422  # neither account nor device


# ── daily summary ───────────────────────────────────────────────────────────


def test_summary_without_watchlist_and_without_news(client: TestClient, llm: FakeLLM) -> None:
    body = client.get(SUMMARY, headers=DEV).json()
    assert body["status"] == "no_watchlist"
    assert body["message"] == NO_WATCHLIST_MESSAGE.tr
    follow(client, "BIST:THYAO")
    add(client, "3001", symbols=("BIST:GARAN",))  # not on the list
    body = client.get(SUMMARY, headers=DEV).json()
    assert body["status"] == "empty"
    assert body["message"] == EMPTY_MESSAGE.tr
    assert body["bullets"] == []
    assert body["sources"] == []
    assert body["disclaimer"] == get_disclaimer()
    assert llm.count(SummaryOut) == 0


def test_summary_is_written_by_the_model_from_watchlist_items_only(
    client: TestClient, llm: FakeLLM
) -> None:
    follow(client, "BIST:THYAO", "TEFAS:AFT")
    hold(client, "BIST:ASELS")  # held, not on the watchlist: not part of the summary
    add(client, "4001", title="TÜRK HAVA YOLLARI — Yeni İş İlişkisi")
    add(client, "4002", symbols=("BIST:ASELS",))
    body = client.get(SUMMARY, headers=DEV).json()
    assert body["status"] == "ready"
    assert body["ai_generated"] is True
    assert body["fallback_reason"] is None
    assert body["bullets"] == [
        {"text": "THYAO, yeni bir sözleşme imzaladığını duyurdu.", "symbols": ["BIST:THYAO"]}
    ]
    assert body["symbols"] == ["BIST:THYAO"]
    assert [s["id"] for s in body["sources"]] == ["kap-4001"]
    assert body["note"] == FUND_NOTE.tr  # a fund is on the list
    (_, model, user) = llm.calls[-1]
    assert model == "claude-haiku-5-5"
    assert "ASELS" not in user
    assert "device" not in user
    assert "kap-4001" not in user  # the model sees short references only

    # the same items: served from the cache, no second call
    calls = llm.count(SummaryOut)
    assert client.get(SUMMARY, headers=DEV).json()["bullets"] == body["bullets"]
    assert llm.count(SummaryOut) == calls
    # a new item: written again
    add(client, "4003", hours_ago=1)
    client.get(SUMMARY, headers=DEV)
    assert llm.count(SummaryOut) == calls + 1


def test_summary_falls_back_to_fixed_wording(client: TestClient, llm: FakeLLM) -> None:
    follow(client, "BIST:THYAO")
    add(client, "5001", title="TÜRK HAVA YOLLARI — Kar Payı Dağıtımı")
    llm.handlers[SummaryOut] = lambda _: SummaryOut.model_validate(
        {"bullets": [{"text": "THYAO yükselecek, %12 kazandırır.", "ids": ["n1"]}]}
    )
    body = client.get(SUMMARY, headers=DEV).json()
    assert body["ai_generated"] is False
    assert body["fallback_reason"] == "guard_rejected"
    assert body["bullets"][0]["text"].startswith("THYAO, KAP'ta yeni bildirim yayımladı:")
    assert body["bullets"][0]["symbols"] == ["BIST:THYAO"]


def test_summary_when_the_budget_is_spent(client: TestClient, llm: FakeLLM) -> None:
    follow(client, "BIST:THYAO")
    add(client, "6001")
    llm.handlers[SummaryOut] = lambda _: LLMError("spent", reason="budget")
    body = client.get(SUMMARY, headers=DEV).json()
    assert body["fallback_reason"] == "budget_exhausted"
    assert body["status"] == "ready"
    assert body["bullets"]


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [
        ({"watchlist_summary_llm_enabled": False}, "llm_disabled"),
        ({"watchlist_summary_llm_max_per_day": 0}, "budget_exhausted"),
    ],
)
def test_summary_switches(
    mocked: respx.MockRouter,
    clock: MutableClock,
    llm: FakeLLM,
    overrides: dict[str, object],
    reason: str,
) -> None:
    idx = pd.bdate_range(end=NOW.date(), periods=150, tz="UTC", name="t")
    data = pd.DataFrame(100.0, index=idx, columns=["open", "high", "low", "close", "volume"])
    app = create_app(
        test_settings(**overrides),
        registry=ProviderRegistry([FakePriceProvider(data)]),
        llm=llm,
        clock=clock,
    )
    with TestClient(app) as c:
        follow(c, "BIST:THYAO")
        add(c, "7001")
        body = c.get(SUMMARY, headers=DEV).json()
    assert body["fallback_reason"] == reason
    assert llm.count(SummaryOut) == 0
