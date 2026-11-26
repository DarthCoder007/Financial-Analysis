"""Accept-Language end to end: response headers, English texts and caches kept per language."""

import re
from typing import Any

import respx
from fastapi.testclient import TestClient

from app.analysis.narrative import NarrativeOut
from app.core.disclaimer import DISCLAIMERS, Lang
from app.main import create_app
from app.news.daily_summary import NO_WATCHLIST_MESSAGE
from app.providers.registry import ProviderRegistry
from tests.conftest import FakePriceProvider, test_settings
from tests.fakes import FakeLLM
from tests.integration.conftest import NOW

EN = {"Accept-Language": "en-US,en;q=0.9"}
TR = {"Accept-Language": "tr-TR"}
ANALYSIS = "/api/v1/assets/BIST:THYAO/analysis"
TURKISH = re.compile(r"[çğıöşüÇĞİÖŞÜ]")


def _client(fake_provider: FakePriceProvider, llm: FakeLLM | None) -> TestClient:
    app = create_app(
        test_settings(), registry=ProviderRegistry([fake_provider]), llm=llm, clock=lambda: NOW
    )
    return TestClient(app)


def test_headers_and_disclaimer(mocked: respx.MockRouter, fake_provider: FakePriceProvider) -> None:
    with _client(fake_provider, None) as c:
        en = c.get("/api/v1/meta/disclaimer", headers=EN)
        tr = c.get("/api/v1/meta/disclaimer")
        chosen = c.get("/api/v1/meta/disclaimer?lang=tr", headers=EN)
    assert en.headers["content-language"] == "en"
    assert "accept-language" in en.headers["vary"].lower()
    assert (en.json()["lang"], en.json()["text"]) == ("en", DISCLAIMERS[Lang.EN])
    assert tr.headers["content-language"] == "tr"
    assert tr.json()["text"] == DISCLAIMERS[Lang.TR]
    assert chosen.json()["text"] == DISCLAIMERS[Lang.TR]  # the query parameter wins


def _texts(body: dict[str, Any]) -> list[str]:
    return [
        *body["rationale"],
        *body["risks"],
        *(s["thesis"] for s in body["scenarios"]),
        body["invalidation_condition"] or "",
    ]


def test_template_report_in_english(
    mocked: respx.MockRouter, fake_provider: FakePriceProvider
) -> None:
    with _client(fake_provider, None) as c:
        en = c.get(ANALYSIS, headers=EN).json()
        tr = c.get(ANALYSIS, headers=TR).json()
    assert en["disclaimer"] == DISCLAIMERS[Lang.EN]
    assert tr["disclaimer"] == DISCLAIMERS[Lang.TR]
    for text in _texts(en):
        assert not TURKISH.search(text), text
    assert en["invalidation_condition"].startswith("A daily close")
    assert "geçersiz kılar" in tr["invalidation_condition"]
    # Numbers come from code in both languages: the same report, other words.
    assert en["scenarios"] == [
        {**s, "thesis": e["thesis"]} for s, e in zip(tr["scenarios"], en["scenarios"], strict=True)
    ]
    assert en["invalidation_level"] == tr["invalidation_level"]


def test_reports_are_cached_per_language(
    mocked: respx.MockRouter, fake_provider: FakePriceProvider
) -> None:
    llm = FakeLLM()
    with _client(fake_provider, llm) as c:
        tr = c.get(ANALYSIS, headers=TR).json()
        en = c.get(ANALYSIS, headers=EN).json()
        again = c.get(ANALYSIS, headers=EN).json()
        tr_again = c.get(ANALYSIS).json()
    assert llm.count(NarrativeOut) == 2  # one per language, then both are stored
    assert (tr["model"]["prompt_version"], en["model"]["prompt_version"]) == (
        "analysis.v6",
        "analysis.v6.en",
    )
    assert again["generated_at"] == en["generated_at"]
    assert tr_again["generated_at"] == tr["generated_at"]
    calls = zip(llm.calls, llm.systems, strict=True)
    systems = [s for (name, _, _), s in calls if name == "NarrativeOut"]
    assert "neutral Turkish" in systems[0]
    assert "neutral English" in systems[1]
    users = [u for n, _, u in llm.calls if n == "NarrativeOut"]
    assert "Senaryo olasılıkları" in users[0]
    assert "Scenario probabilities" in users[1]


def test_watchlist_summary_messages(
    mocked: respx.MockRouter, fake_provider: FakePriceProvider
) -> None:
    device = {"X-Device-Id": "device-language-1"}
    with _client(fake_provider, None) as c:
        en = c.get("/api/v1/news/watchlist-daily-summary", headers=device | EN).json()
        tr = c.get("/api/v1/news/watchlist-daily-summary", headers=device).json()
    assert en["status"] == tr["status"] == "no_watchlist"
    assert en["message"] == NO_WATCHLIST_MESSAGE.en
    assert tr["message"] == NO_WATCHLIST_MESSAGE.tr
    assert en["disclaimer"] == DISCLAIMERS[Lang.EN]
