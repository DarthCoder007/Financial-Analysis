"""composite.v5.1 in the API: weekly/daily alignment, chart structures, the running session and what
the narrative sees of them."""

import json
import re
from collections.abc import Callable, Iterator
from datetime import date, datetime
from typing import Any

import numpy as np
import pandas as pd
import pytest
import respx
from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.analysis.narrative import NarrativeOut
from app.main import create_app
from app.providers.registry import ProviderRegistry
from app.schemas.common import Interval
from tests.conftest import FakePriceProvider, make_ohlcv, test_settings
from tests.fakes import FakeLLM, default_narrative
from tests.integration.conftest import MutableClock
from tests.integration.test_intraday_api import IntradayProvider

TRADING = datetime.fromisoformat("2026-11-20T10:00:00+00:00")  # Friday 13:00 in Istanbul
THYAO = "/api/v1/assets/BIST:THYAO"


def daily(*legs: tuple[float, int]) -> pd.DataFrame:
    """(daily log return, sessions) pieces with a little deterministic noise."""
    steps = np.concatenate([np.full(n, r) for r, n in legs])
    noise = 0.002 * np.where(np.arange(len(steps)) % 2, 1.0, -1.0)
    close = 100 * np.exp(np.cumsum(steps + noise))
    idx = pd.bdate_range(end="2026-11-20", periods=len(close), tz="UTC", name="t")
    return pd.DataFrame(
        {
            "open": close,
            "high": close * 1.01,
            "low": close * 0.99,
            "close": close,
            "volume": np.full(len(close), 1e6),
        },
        index=idx,
    )


BOUNCE = daily((-0.003, 885), (0.012, 15))
RISE = daily((0.002, 900))


@pytest.fixture
def clock() -> MutableClock:
    return MutableClock()


@pytest.fixture
def make(mocked: respx.MockRouter, clock: MutableClock) -> Iterator[Callable[..., TestClient]]:
    clients: list[TestClient] = []

    def build(provider: FakePriceProvider, llm: FakeLLM | None = None) -> TestClient:
        app = create_app(
            test_settings(price_cache_ttl_seconds=900),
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


def report(client: TestClient, url: str = f"{THYAO}/analysis") -> dict[str, Any]:
    r = client.get(url)
    assert r.status_code == 200, r.text
    body: dict[str, Any] = r.json()
    return body


@pytest.mark.parametrize("horizon", ["short", "medium"])
def test_a_bounce_is_described_and_damped(make: Callable[..., TestClient], horizon: str) -> None:
    client = make(FakePriceProvider(BOUNCE))
    body = report(client, f"{THYAO}/analysis?horizon={horizon}")
    found = body["timeframe_alignment"]
    assert found["kind"] == "counter_trend_bounce"
    assert (found["weekly"]["direction"], found["daily"]) == ("down", "up")
    assert found["as_of"].startswith("2026-11-20")
    assert found["weekly"]["as_of"].startswith("2026-11-20")
    assert found["weekly"]["price_vs_sma50"] < 0
    assert found["session"] is None
    comp = body["scores"]["composite"]
    assert found["effect"] <= 0
    if comp > 0:  # half of it was taken back
        assert found["effect"] == pytest.approx(-comp, abs=2e-4)
    else:
        assert found["effect"] == 0
    assert body["risks"][0].startswith("Haftalık ana trend aşağı yönlü")
    assert body["rationale"][0].startswith("Zaman uyumu: haftalık ana trend")


def test_alignment_with_the_trend_changes_no_score(make: Callable[..., TestClient]) -> None:
    body = report(make(FakePriceProvider(RISE)))
    assert body["timeframe_alignment"]["kind"] == "aligned_bullish"
    assert body["timeframe_alignment"]["effect"] == 0
    assert not any("tepki" in r for r in body["risks"])


def test_structures_have_their_sentence_and_levels(make: Callable[..., TestClient]) -> None:
    seen = 0
    for seed in range(4):
        body = report(make(FakePriceProvider(make_ohlcv(seed=seed))))
        for s in body["chart_structures"]:
            seen += 1
            assert s["text"].endswith(".")
            if s["level"] is not None:
                assert s["level"] == round(s["level"], 2)
                assert s["level_name"] in ("support", "resistance", "sma50", "ema200")
        assert len(body["chart_structures"]) <= 5
    assert seen


def test_short_history_has_no_chart_story(make: Callable[..., TestClient]) -> None:
    body = report(make(FakePriceProvider(make_ohlcv(50))))
    assert body["timeframe_alignment"] is None
    assert body["chart_structures"] == []


@pytest.mark.parametrize("horizon", ["short", "medium"])
def test_funds_have_close_based_structures_only(
    mocked: respx.MockRouter, clock: MutableClock, horizon: str
) -> None:
    app = create_app(test_settings(macro_enabled=False), llm=None, clock=clock)
    with TestClient(app) as c:
        body = report(c, f"/api/v1/assets/TEFAS:AFT/analysis?horizon={horizon}")
    allowed = {"bullish_divergence", "bearish_divergence"}
    assert {s["kind"] for s in body["chart_structures"]} <= allowed
    if body["timeframe_alignment"] is not None:
        assert body["timeframe_alignment"]["session"] is None


# ── running session ──────────────────────────────────────
def test_the_session_is_used_only_when_a_chart_has_loaded_it(
    make: Callable[..., TestClient], clock: MutableClock
) -> None:
    clock.now = TRADING
    provider = IntradayProvider()
    without = report(make(provider))
    assert without["timeframe_alignment"]["session"] is None
    assert provider.requests(Interval.M5) == provider.requests(Interval.M15) == 0

    client = make(provider)
    client.get(f"{THYAO}/prices", params={"range": "1d"})
    asked = provider.requests(Interval.M5)
    body = report(client)
    assert provider.requests(Interval.M5) == asked  # no request of its own
    session = body["timeframe_alignment"]["session"]
    assert session["as_of"] == "2026-11-20T09:55:00Z"
    assert session["vwap_distance"] > 0
    assert body["scores"] == without["scores"]  # context only
    assert body["timeframe_alignment"]["as_of"].startswith("2026-11-19")  # last completed session


def test_an_old_or_closed_session_is_skipped(
    make: Callable[..., TestClient], clock: MutableClock
) -> None:
    clock.now = TRADING
    client = make(IntradayProvider())
    client.get(f"{THYAO}/prices", params={"range": "1d"})
    clock.advance(minutes=16)
    assert report(client)["timeframe_alignment"]["session"] is None
    client.get(f"{THYAO}/prices", params={"range": "1d"})
    clock.advance(hours=8)
    body = report(client, f"{THYAO}/analysis?horizon=medium")
    assert body["timeframe_alignment"]["session"] is None


# ── narrative ────────────────────────────────────────────
def told(**texts: str) -> Callable[[str], BaseModel]:
    def write(user: str) -> BaseModel:
        return default_narrative(user).model_copy(update=texts)

    return write


STORY = (
    "Haftalık ana trend aşağı yönlü sürerken günlük grafikte tepki yükselişi görülüyor; yakın "
    "direnç aşılmadıkça hareket tepki alımı sınırında kalabilir."
)


def test_the_narrative_gets_the_story_structured_and_in_words(
    make: Callable[..., TestClient],
) -> None:
    llm = FakeLLM(narrative=told(summary=STORY))
    body = report(make(FakePriceProvider(BOUNCE), llm))
    assert (body["mode"], body["summary"]) == ("llm", STORY)
    user = next(c[2] for c in llm.calls if c[0] == "NarrativeOut")
    match = re.search(r"<computed>\n(.+)\n</computed>", user)
    assert match is not None
    computed = json.loads(match.group(1))
    assert computed["timeframe_alignment"] == "counter_trend_bounce"
    assert (computed["weekly_trend"], computed["daily_trend"]) == ("down", "up")
    assert [s["kind"] for s in computed["chart_structures"]] == [
        s["kind"] for s in body["chart_structures"]
    ]
    assert "Zaman uyumu: haftalık ana trend" in user
    for s in body["chart_structures"]:
        assert s["text"] in user


def test_an_invented_structure_is_rejected(make: Callable[..., TestClient]) -> None:
    llm = FakeLLM(narrative=told(summary="Haftalık trend yukarı; negatif RSI uyumsuzluğu var."))
    body = report(make(FakePriceProvider(RISE), llm))
    assert not any(s["kind"] == "bearish_divergence" for s in body["chart_structures"])
    assert (body["mode"], body["fallback_reason"]) == ("fallback", "guard_rejected")
    assert llm.count(NarrativeOut) == 2
    assert "girdide olmayan grafik yapısı" in llm.calls[-1][2]


def test_every_chart_number_is_allowed_by_the_guard(make: Callable[..., TestClient]) -> None:
    """A narrative that copies the chart sentences word for word passes."""

    def copy(user: str) -> BaseModel:
        lines = re.findall(r"^\d+\. (.+)$", user.split("<facts>")[1], flags=re.M)
        chart = [x for x in lines if not x.startswith(("KAP", "Analiz", "Son"))]
        return default_narrative(user).model_copy(update={"rationale": chart[:6]})

    for seed in range(3):
        body = report(make(FakePriceProvider(make_ohlcv(seed=seed)), FakeLLM(narrative=copy)))
        assert body["mode"] == "llm"


def test_day_of_the_last_structure_is_a_session(make: Callable[..., TestClient]) -> None:
    body = report(make(FakePriceProvider(make_ohlcv(seed=2))))
    for s in body["chart_structures"]:
        assert date.fromisoformat(s["day"]).weekday() < 5
