"""A used-up daily LLM budget end to end: reports fall back, background jobs wait, /health tells."""

from collections.abc import Callable
from typing import Any

import httpx
import pytest
import respx

from app.analysis.narrative import NarrativeOut
from app.llm.budget import BudgetedLLM, LLMBudget
from app.llm.client import TokenUsage
from app.macro.text import MacroOut
from app.news.repository import NewsQuery
from app.radar.summaries import RadarSummariesOut
from tests.fakes import default_narrative
from tests.integration import test_news_depth as depth
from tests.integration import test_radar_api as radar
from tests.integration.test_news_depth import THYAO, Env

make = depth.make


def budget_of(client: Any) -> dict[str, Any]:
    body: dict[str, Any] = client.get("/api/v1/health").json()["llm_budget"]
    return body


def test_health_shows_the_use_of_the_day(make: Callable[..., Env]) -> None:
    env = make(macro_enabled=False)
    start = budget_of(env.client)
    assert (start["used_usd"], start["limit_usd"]) == (0.0, 2.0)
    assert (start["calls"], start["max_calls"], start["budget_exhausted"]) == (0, 600, False)
    assert (start["date"], start["resets_at"]) == ("2026-11-22", "2026-11-22T21:00:00Z")
    env.llm.usage = (TokenUsage(model="claude-sonnet-5-5", output=2000),)
    env.store(1, THYAO)
    assert env.report()["mode"] == "llm"
    used = budget_of(env.client)
    assert used["calls"] == len(env.llm.calls) > 0
    assert used["used_usd"] == pytest.approx(0.02 * used["calls"])


def test_reports_fall_back_until_the_next_day(make: Callable[..., Env]) -> None:
    env = make(llm_daily_budget_usd=0.01, macro_enabled=False)
    env.llm.usage = (TokenUsage(model="claude-sonnet-5-5", output=2000),)
    assert env.report()["mode"] == "llm"
    assert budget_of(env.client)["budget_exhausted"] is True
    made = len(env.llm.calls)

    r = env.client.get("/api/v1/assets/BIST:GARAN/analysis")
    assert r.status_code == 200
    body = r.json()
    assert (body["mode"], body["fallback_reason"]) == ("fallback", "budget_exhausted")
    assert body["model"]["llm"] is None
    assert body["disclaimer"]
    assert len(env.llm.calls) == made
    assert budget_of(env.client)["calls"] == made  # a refused call is not counted

    env.clock.advance(hours=9, minutes=1)  # midnight in Turkey
    assert budget_of(env.client)["budget_exhausted"] is False
    assert env.report("BIST:GARAN")["mode"] == "llm"


def test_a_budget_fallback_is_kept_for_minutes_only(make: Callable[..., Env]) -> None:
    env = make(llm_daily_max_calls=0)
    first = env.report()
    assert first["fallback_reason"] == "budget_exhausted"
    env.clock.advance(seconds=200)
    assert env.report()["generated_at"] == first["generated_at"]
    env.clock.advance(seconds=200)
    assert env.report()["generated_at"] != first["generated_at"]


def test_the_correction_of_a_text_is_also_limited(make: Callable[..., Env]) -> None:
    env = make(llm_daily_max_calls=1, macro_enabled=False)
    out = default_narrative("")
    assert isinstance(out, NarrativeOut)
    env.llm.handlers[NarrativeOut] = lambda _: out.model_copy(update={"summary": "Kesin kazanç!"})
    assert env.report()["fallback_reason"] == "budget_exhausted"
    assert env.llm.count(NarrativeOut) == 1


def test_news_wait_for_the_next_budget_without_losing_attempts(make: Callable[..., Env]) -> None:
    env = make(llm_daily_max_calls=0)
    news_id = env.store(1, THYAO, material=None)
    for _ in range(5):  # more than SENTIMENT_MAX_ATTEMPTS
        stats = env.call(env.state.sentiment_service.score_pending)
        assert (stats.by_llm, stats.failed, stats.errors) == (0, 0, [])
    rows, _ = env.call(env.state.news_repository.query, NewsQuery(limit=10))
    row = next(r for r in rows if r.id == news_id)
    assert (row.sentiment_attempts, row.sentiment_scored_at) == (0, None)
    allow(env)
    assert env.call(env.state.sentiment_service.score_pending).by_llm == 1


def test_disclosures_are_not_requested_without_budget(
    make: Callable[..., Env], mocked: respx.MockRouter
) -> None:
    page = depth.page(mocked)
    depth.attachment(mocked, httpx.Response(404))
    env = make(llm_daily_max_calls=0)
    news_id = env.store(1, THYAO)
    for _ in range(5):
        assert env.read_disclosures() == 0
    assert not page.called
    assert env.details(news_id) == {}
    allow(env)
    assert env.read_disclosures() == 1


def test_the_macro_agenda_uses_its_template_and_is_rewritten_later(
    make: Callable[..., Env],
) -> None:
    env = make(
        llm_daily_max_calls=0, macro_llm_max_per_day=1, analysis_fallback_cache_ttl_seconds=0
    )
    depth.macro_news(env)
    service = env.state.macro_service
    assert env.call(service.refresh) is True
    assert env.call(service.refresh) is False
    macro = env.report()["macro"]
    assert macro["mode"] == "template"
    assert len(macro["bullets"]) == 2
    allow(env)
    assert env.call(service.refresh) is True  # the one text of the day was not used up
    assert env.llm.count(MacroOut) == 1
    assert env.report()["macro"]["mode"] == "llm"


def test_radar_signals_keep_the_template_and_are_explained_later(
    make: Callable[..., Env],
) -> None:
    env = make(llm_daily_max_calls=0)
    env.llm.handlers[RadarSummariesOut] = radar.good_summary
    env.store(1, THYAO)

    def signal() -> dict[str, Any]:
        radar.scan(env.client)
        found: dict[str, Any] = next(i for i in radar.items(env.client) if i["symbol"] == THYAO)
        return found

    waiting = signal()
    assert waiting["mode"] == "template"
    assert waiting["summary"]
    assert env.llm.count(RadarSummariesOut) == 0
    allow(env)
    assert signal()["mode"] == "llm"


def allow(env: Env) -> None:
    budget = env.state.llm_budget
    assert isinstance(budget, LLMBudget)
    budget.max_calls = 100


def test_every_service_shares_the_counted_client(make: Callable[..., Env]) -> None:
    state = make().state
    for service in (
        state.sentiment_service,
        state.kap_detail_service,
        state.macro_service,
        state.analysis_service,
        state.radar_scanner,
        state.digest_service,
    ):
        assert isinstance(service._llm, BudgetedLLM)
    assert isinstance(state.llm_budget, LLMBudget)
