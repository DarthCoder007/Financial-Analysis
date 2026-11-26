"""/analysis end to end: fake prices, respx-mocked KAP/RSS/TEFAS, FakeLLM (or no LLM)."""

from datetime import timedelta
from typing import Any

import pytest
import respx
from fastapi.testclient import TestClient

from app.analysis.narrative import NarrativeOut
from app.llm.client import LLMError
from app.main import create_app
from app.providers.registry import ProviderRegistry
from app.sentiment.service import SentimentBatchOut
from tests.conftest import FakePriceProvider, test_settings
from tests.fakes import FakeLLM, default_narrative
from tests.integration.conftest import NOW


def _client(
    fake_provider: FakePriceProvider | None, llm: FakeLLM | None, **overrides: Any
) -> TestClient:
    registry = ProviderRegistry([fake_provider]) if fake_provider else None
    app = create_app(test_settings(**overrides), registry=registry, llm=llm, clock=lambda: NOW)
    return TestClient(app)


@pytest.fixture
def fake_llm() -> FakeLLM:
    return FakeLLM()


def _check_contract(body: dict[str, Any]) -> None:
    probs = {s["kind"]: s["probability"] for s in body["scenarios"]}
    assert set(probs) == {"bullish", "base", "bearish"}
    assert sum(probs.values()) == pytest.approx(1.0, abs=1e-9)
    assert body["dominant_scenario"] == max(probs, key=lambda k: probs[k])
    assert 2 <= len(body["rationale"]) <= 6
    assert 1 <= len(body["risks"]) <= 5
    assert body["disclaimer"].startswith("Bu içerik algoritmik")
    assert body["model"]["scoring_version"] == "composite.v5.1"
    assert all(s["thesis"] for s in body["scenarios"])


def test_fallback_without_api_key(
    mocked: respx.MockRouter, fake_provider: FakePriceProvider
) -> None:
    with _client(fake_provider, None) as c:
        r = c.get("/api/v1/assets/BIST:THYAO/analysis")
    assert r.status_code == 200, r.text
    body = r.json()
    _check_contract(body)
    assert (body["mode"], body["fallback_reason"]) == ("fallback", "no_api_key")
    assert body["model"]["llm"] is None
    # Without an LLM only rule-based judgements exist: KAP admin notices -> non-material.
    assert body["model"]["sentiment_models"] == ["rules.v1"]
    assert body["scores"]["sentiment"] is None
    assert body["sentiment_summary"]["news_count"] >= 5
    assert body["technical_summary"]["indicators"]["close"] == body["last_price"]
    assert any("Haber akışı sınırlı" in risk for risk in body["risks"])


def test_llm_mode_uses_sentiment_and_narrative(
    mocked: respx.MockRouter, fake_provider: FakePriceProvider, fake_llm: FakeLLM
) -> None:
    with _client(fake_provider, fake_llm) as c:
        body = c.get("/api/v1/assets/BIST:THYAO/analysis").json()
        news = c.get("/api/v1/assets/BIST:THYAO/news?limit=50").json()["items"]
    _check_contract(body)
    assert body["mode"] == "llm"
    assert body["fallback_reason"] is None
    assert body["model"]["llm"] == "fake-claude-sonnet-5-5"
    assert body["model"]["prompt_version"] == "analysis.v6"
    assert body["summary"] == default_narrative("").summary  # type: ignore[attr-defined]
    assert body["scores"]["sentiment"] is not None
    assert body["scores"]["sentiment"] > 0
    drivers = body["sentiment_summary"]["top_drivers"]
    assert drivers
    assert drivers[0]["id"] == "kap-1695191"
    assert set(body["model"]["sentiment_models"]) == {"rules.v1", "fake-claude-haiku-5-5"}

    # LLM saw only non-rule items, once; the narrative context carries computed facts.
    assert fake_llm.count(SentimentBatchOut) == 1
    sent_user = next(u for n, _, u in fake_llm.calls if n == "SentimentBatchOut")
    assert "SPK İşlem Yasağı" not in sent_user
    narr_user = next(u for n, _, u in fake_llm.calls if n == "NarrativeOut")
    assert "<facts>" in narr_user
    assert "Senaryo olasılıkları" in narr_user

    by_id = {i["id"]: i for i in news}
    s = by_id["kap-1695191"]["sentiment"]
    assert s["label"] == "bullish"
    assert s["is_financially_material"] is True
    assert by_id["kap-1700461"]["sentiment"]["model"] == "rules.v1"


def test_cached_report_and_items_scored_once(
    mocked: respx.MockRouter, fake_provider: FakePriceProvider, fake_llm: FakeLLM
) -> None:
    with _client(fake_provider, fake_llm) as c:
        first = c.get("/api/v1/assets/BIST:THYAO/analysis").json()
        second = c.get("/api/v1/assets/BIST:THYAO/analysis").json()
        assert first["generated_at"] == second["generated_at"]  # stored for 30 min
        # expire the stored report (restart/expiry behaviour: test_analysis_persistence.py)
        c.app.state.analysis_service._clock = lambda: NOW + timedelta(minutes=31)  # type: ignore[attr-defined]
        c.get("/api/v1/assets/BIST:THYAO/analysis")
    assert fake_llm.count(SentimentBatchOut) == 1  # stored sentiment is reused
    assert fake_llm.count(NarrativeOut) == 2


def test_guard_rejects_advice_and_invented_numbers(
    mocked: respx.MockRouter, fake_provider: FakePriceProvider
) -> None:
    def bad(_user: str) -> NarrativeOut:
        out = default_narrative("")
        assert isinstance(out, NarrativeOut)
        return out.model_copy(
            update={"summary": "Hemen alın: hedef fiyat 987,65 TL.", "risks": ["Yok."]}
        )

    llm = FakeLLM(narrative=bad)
    with _client(fake_provider, llm) as c:
        body = c.get("/api/v1/assets/BIST:THYAO/analysis").json()
    _check_contract(body)
    assert (body["mode"], body["fallback_reason"]) == ("fallback", "guard_rejected")
    assert llm.count(NarrativeOut) == 2  # one corrective retry, then templates
    retry_user = [u for n, _, u in llm.calls if n == "NarrativeOut"][1]
    assert "<correction>" in retry_user
    assert "987,65" in retry_user
    assert "987,65" not in body["summary"]


def test_guard_retry_can_succeed(
    mocked: respx.MockRouter, fake_provider: FakePriceProvider
) -> None:
    def flaky(user: str) -> NarrativeOut:
        out = default_narrative("")
        assert isinstance(out, NarrativeOut)
        return (
            out if "<correction>" in user else out.model_copy(update={"summary": "Kesin kazanç!"})
        )

    with _client(fake_provider, FakeLLM(narrative=flaky)) as c:
        body = c.get("/api/v1/assets/BIST:THYAO/analysis").json()
    assert body["mode"] == "llm"


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (LLMError("down"), "llm_error"),
        (LLMError("declined", reason="refusal"), "refusal"),
    ],
)
def test_llm_failures_fall_back(
    mocked: respx.MockRouter, fake_provider: FakePriceProvider, error: LLMError, reason: str
) -> None:
    llm = FakeLLM(narrative=lambda _u: error)
    with _client(fake_provider, llm) as c:
        r = c.get("/api/v1/assets/BIST:THYAO/analysis")
    assert r.status_code == 200
    body = r.json()
    _check_contract(body)
    assert (body["mode"], body["fallback_reason"]) == ("fallback", reason)


def test_sentiment_outage_does_not_break_analysis(
    mocked: respx.MockRouter, fake_provider: FakePriceProvider
) -> None:
    llm = FakeLLM(sentiment=lambda _u: LLMError("rate limited"))
    with _client(fake_provider, llm) as c:
        body = c.get("/api/v1/assets/BIST:THYAO/analysis").json()
        repo = c.app.state.news_repository  # type: ignore[attr-defined]
        pending = c.portal.call(  # type: ignore[union-attr]
            lambda: repo.pending_sentiment(
                limit=50, max_attempts=3, symbol="BIST:THYAO", since=NOW - timedelta(days=14)
            )
        )
    assert body["mode"] == "llm"
    assert body["scores"]["sentiment"] is None
    # the 3 non-rule items in the window failed once and stay pending for the next run
    assert sorted(r.sentiment_attempts for r in pending) == [1, 1, 1]


def test_fund_analysis_with_short_history(mocked: respx.MockRouter) -> None:
    with _client(None, FakeLLM(), macro_enabled=False) as c:
        r = c.get("/api/v1/assets/TEFAS:AFT/analysis")
    assert r.status_code == 200, r.text
    body = r.json()
    _check_contract(body)
    assert body["currency"] == "TRY"
    assert body["sentiment_summary"]["news_count"] == 0
    assert body["scores"]["sentiment"] is None
    assert body["technical_summary"]["indicators"]["ema200"] is None  # ~1 month of NAVs
    assert body["provenance"]["price_kind"] == "nav"


def test_medium_horizon_and_validation(
    mocked: respx.MockRouter, fake_provider: FakePriceProvider
) -> None:
    with _client(fake_provider, None) as c:
        medium = c.get("/api/v1/assets/NASDAQ:AAPL/analysis?horizon=medium")
        bad = c.get("/api/v1/assets/NASDAQ:AAPL/analysis?horizon=forever")
        missing = c.get("/api/v1/assets/NASDAQ:NOPE/analysis")
    assert medium.status_code == 200, medium.text
    assert medium.json()["technical_summary"]["interval"] == "1wk"
    assert medium.json()["sentiment_summary"]["window_days"] == 45
    assert bad.status_code == 422
    assert missing.status_code == 404


def test_scheduler_job_scores_pending(
    mocked: respx.MockRouter, fake_provider: FakePriceProvider, fake_llm: FakeLLM
) -> None:
    with _client(fake_provider, fake_llm) as c:
        news = c.app.state.news_service  # type: ignore[attr-defined]
        sentiment = c.app.state.sentiment_service  # type: ignore[attr-defined]
        c.portal.call(news.refresh_directory)  # type: ignore[union-attr]
        c.portal.call(news.collect_general)  # type: ignore[union-attr]
        stats = c.portal.call(sentiment.score_pending)  # type: ignore[union-attr]
        again = c.portal.call(sentiment.score_pending)  # type: ignore[union-attr]
    assert stats.by_llm > 0
    assert stats.failed == 0
    assert again.considered == 0  # everything scored exactly once
