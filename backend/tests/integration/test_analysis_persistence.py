"""AnalysisReport storage: survives restarts, expires, keeps history, never breaks the endpoint."""

from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import respx
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.exc import OperationalError

from app.analysis.narrative import NarrativeOut
from app.core.disclaimer import get_disclaimer
from app.db.models import AnalysisReportRow
from app.llm.client import LLMError
from app.main import create_app
from app.providers.registry import ProviderRegistry
from tests.conftest import FakePriceProvider, test_settings
from tests.fakes import FakeLLM
from tests.integration.conftest import NOW

URL = "/api/v1/assets/BIST:THYAO/analysis"
DEVICE = {"X-Device-Id": "device-persist-1"}


class MutableClock:
    def __init__(self, now: datetime = NOW) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kwargs: float) -> None:
        self.now += timedelta(**kwargs)


@pytest.fixture
def clock() -> MutableClock:
    return MutableClock()


class Harness:
    """Builds app instances ("restarts") sharing one migrated SQLite file and clock."""

    def __init__(self, db: Path, provider: FakePriceProvider, clock: MutableClock) -> None:
        self._url = f"sqlite+aiosqlite:///{db.as_posix()}"
        self._provider = provider
        self._clock = clock

    def client(self, llm: FakeLLM | None, **overrides: Any) -> TestClient:
        settings = test_settings(database_url=self._url, db_init="alembic", **overrides)
        registry = ProviderRegistry([self._provider])
        return TestClient(create_app(settings, registry=registry, llm=llm, clock=self._clock))


@pytest.fixture
def harness(
    tmp_path: Path,
    mocked: respx.MockRouter,
    fake_provider: FakePriceProvider,
    clock: MutableClock,
) -> Harness:
    return Harness(tmp_path / "reports.db", fake_provider, clock)


def _execute(c: TestClient, stmt: Any) -> Any:
    async def run() -> Any:
        repo = c.app.state.analysis_service._reports  # type: ignore[attr-defined]
        async with repo._sessionmaker() as session, session.begin():
            result = await session.execute(stmt)
            return result.scalar() if stmt.is_select else None

    return c.portal.call(run)  # type: ignore[union-attr]


def _row_count(c: TestClient) -> int:
    return int(_execute(c, select(func.count()).select_from(AnalysisReportRow)))


def test_report_survives_restart(harness: Harness) -> None:
    with harness.client(FakeLLM()) as c:
        first = c.get(URL).json()
        c.post("/api/v1/watchlist", json={"symbol": "BIST:THYAO"}, headers=DEVICE)
    llm = FakeLLM()
    with harness.client(llm) as c:  # new process, same database
        watchlist = c.get("/api/v1/watchlist", headers=DEVICE).json()
        second = c.get(URL).json()
        assert _row_count(c) == 1
    assert second == first
    assert second["disclaimer"] == get_disclaimer()
    assert llm.count(NarrativeOut) == 0
    brief = watchlist["items"][0]["analysis"]
    assert brief["dominant_scenario"] == first["dominant_scenario"]
    assert brief["generated_at"] == first["generated_at"]


def test_expired_report_is_rebuilt_and_history_kept(harness: Harness, clock: MutableClock) -> None:
    llm = FakeLLM()
    with harness.client(llm) as c:
        first = c.get(URL).json()
        clock.advance(minutes=29)
        assert c.get(URL).json()["generated_at"] == first["generated_at"]
        clock.advance(minutes=2)
        third = c.get(URL).json()
        assert third["generated_at"] > first["generated_at"]
        assert _row_count(c) == 2
        assert c.get(URL).json() == third  # the newest row wins
    assert llm.count(NarrativeOut) == 2


def test_horizons_are_stored_separately(harness: Harness) -> None:
    with harness.client(None) as c:
        short = c.get(URL).json()
        medium = c.get(f"{URL}?horizon=medium").json()
        assert (short["horizon"], medium["horizon"]) == ("short", "medium")
        assert c.get(URL).json() == short
        assert _row_count(c) == 2


def test_transient_fallback_expires_early(harness: Harness, clock: MutableClock) -> None:
    with harness.client(FakeLLM(narrative=lambda _u: LLMError("down"))) as c:
        assert c.get(URL).json()["fallback_reason"] == "llm_error"
    with harness.client(FakeLLM()) as c:
        assert c.get(URL).json()["mode"] == "fallback"
        clock.advance(minutes=6)
        assert c.get(URL).json()["mode"] == "llm"


def test_no_key_fallback_is_replaced_once_llm_is_configured(harness: Harness) -> None:
    with harness.client(None) as c:
        assert c.get(URL).json()["fallback_reason"] == "no_api_key"
        assert c.get(URL).json()["fallback_reason"] == "no_api_key"
        assert _row_count(c) == 1
    with harness.client(FakeLLM()) as c:
        assert c.get(URL).json()["mode"] == "llm"


@pytest.mark.parametrize(
    "values",
    [
        {"scoring_version": "composite.v0"},
        {"disclaimer_version": "2000-01-01.v0"},
        {"payload": {"symbol": "BIST:THYAO"}},
    ],
)
def test_outdated_rows_are_not_served(harness: Harness, values: dict[str, Any]) -> None:
    llm = FakeLLM()
    with harness.client(llm) as c:
        c.get(URL)
        _execute(c, update(AnalysisReportRow).values(**values))
        r = c.get(URL)
        assert r.status_code == 200
        assert r.json()["disclaimer"] == get_disclaimer()
        assert _row_count(c) == 2
    assert llm.count(NarrativeOut) == 2


def test_zero_ttl_disables_reuse_but_keeps_history(harness: Harness) -> None:
    llm = FakeLLM()
    with harness.client(llm, analysis_cache_ttl_seconds=0) as c:
        c.get(URL)
        c.get(URL)
        assert _row_count(c) == 2
    assert llm.count(NarrativeOut) == 2


def test_database_errors_do_not_break_analysis(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def boom(*_a: object, **_k: object) -> None:
        raise OperationalError("stmt", {}, Exception("database is locked"))

    with harness.client(FakeLLM()) as c:
        repo = c.app.state.analysis_service._reports  # type: ignore[attr-defined]
        monkeypatch.setattr(repo, "add", boom)
        monkeypatch.setattr(repo, "current", boom)
        r = c.get(URL)
        w = c.post("/api/v1/watchlist", json={"symbol": "BIST:THYAO"}, headers=DEVICE)
    assert r.status_code == 200
    assert w.status_code == 200
    assert w.json()["items"][0]["analysis"] is None


def test_prune_removes_old_reports(harness: Harness, clock: MutableClock) -> None:
    with harness.client(None) as c:
        c.get(URL)
        service = c.app.state.analysis_service  # type: ignore[attr-defined]
        clock.advance(days=364)
        assert c.portal.call(service.prune) == 0  # type: ignore[union-attr]
        clock.advance(days=2)
        assert c.portal.call(service.prune) == 1  # type: ignore[union-attr]
        assert _row_count(c) == 0
