"""Live /analysis against real prices, KAP/RSS and (if ANTHROPIC_API_KEY is set) Claude.

Run explicitly: `uv run pytest -m live tests/integration/test_live_analysis.py` (costs a few cents).
"""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app

pytestmark = pytest.mark.live


@pytest.fixture(scope="module")
def live_client() -> Iterator[TestClient]:
    settings = Settings(  # reads .env (API key), but isolated DB and no scheduler
        database_url="sqlite+aiosqlite://", db_init="create_all", scheduler_enabled=False
    )
    with TestClient(create_app(settings)) as c:
        yield c


@pytest.mark.parametrize("symbol", ["BIST:THYAO", "NASDAQ:AAPL", "TEFAS:AFT"])
def test_live_analysis(live_client: TestClient, symbol: str) -> None:
    r = live_client.get(f"/api/v1/assets/{symbol}/analysis")
    assert r.status_code == 200, r.text
    body = r.json()
    assert sum(s["probability"] for s in body["scenarios"]) == pytest.approx(1.0, abs=1e-9)
    assert body["disclaimer"]
    settings: Settings = live_client.app.state.settings  # type: ignore[attr-defined]
    if settings.anthropic_api_key:
        assert body["mode"] == "llm", body["fallback_reason"]
