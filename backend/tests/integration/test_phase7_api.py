"""Sector index comparison, portfolio health and the daily AI limit per device, end to end."""

from datetime import date
from typing import Any

import pytest
import respx
from fastapi.testclient import TestClient

from app.analysis.narrative import NarrativeOut
from app.core.errors import SymbolNotFoundError
from app.domain.symbols import Symbol
from app.main import create_app
from app.providers.base import PriceFrame
from app.providers.registry import ProviderRegistry
from app.schemas.common import Interval
from tests.conftest import FakePriceProvider, test_settings
from tests.fakes import FakeLLM
from tests.integration.conftest import NOW

ANALYSIS = "/api/v1/assets/BIST:THYAO/analysis"
DEVICE_A = {"X-Device-Id": "device-quota-a"}
DEVICE_B = {"X-Device-Id": "device-quota-b"}
EN = {"Accept-Language": "en"}


class MissingIndices(FakePriceProvider):
    """The fake provider without some sector indices (Yahoo has no history for most)."""

    def __init__(self, base: FakePriceProvider, missing: set[str]) -> None:
        super().__init__(base.data)
        self.missing = missing

    async def get_bars(
        self, symbol: Symbol, interval: Interval, start: date, end: date
    ) -> PriceFrame:
        if symbol.code in self.missing:
            raise SymbolNotFoundError(f"{symbol} not found")
        return await super().get_bars(symbol, interval, start, end)


def _client(provider: FakePriceProvider, llm: FakeLLM | None, **overrides: Any) -> TestClient:
    app = create_app(
        test_settings(**overrides),
        registry=ProviderRegistry([provider]),
        llm=llm,
        clock=lambda: NOW,
    )
    return TestClient(app)


# ── sector ───────────────────────────────────────────────
def test_sector_comparison_in_the_report(
    mocked: respx.MockRouter, fake_provider: FakePriceProvider
) -> None:
    llm = FakeLLM()
    with _client(fake_provider, llm) as c:
        body = c.get(ANALYSIS, headers=DEVICE_A).json()
    sector = body["factors"]["sector_relative_strength"]
    # THYAO: "Havayolları ve Hizm." -> BIST Ulaştırma (the fake prices are the same series)
    assert sector["benchmark"] == "BIST:XULAS"
    assert sector["benchmark_name"] == "BIST Ulaştırma"
    assert sector["sector"] == "Havayolları ve Hizm."
    assert sector["alpha_5d"] == sector["alpha_20d"] == 0.0
    user = next(u for n, _, u in llm.calls if n == "NarrativeOut")
    assert '"sector_index": "BIST:XULAS"' in user
    assert "Sektör kıyası (BIST Ulaştırma" in user
    assert "skora girmez" in user


def test_sector_falls_back_to_the_group_index_then_to_nothing(
    mocked: respx.MockRouter, fake_provider: FakePriceProvider
) -> None:
    with _client(MissingIndices(fake_provider, {"XULAS"}), None) as c:
        group = c.get(ANALYSIS, headers=EN).json()["factors"]["sector_relative_strength"]
    assert (group["benchmark"], group["benchmark_name"]) == ("BIST:XUHIZ", "BIST Services")
    with _client(MissingIndices(fake_provider, {"XULAS", "XUHIZ"}), None) as c:
        r = c.get(ANALYSIS)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["factors"]["sector_relative_strength"] is None
    assert body["factors"]["relative_strength"] is not None  # BIST 100 stays


# ── portfolio health ─────────────────────────────────────
def test_portfolio_health(mocked: respx.MockRouter, fake_provider: FakePriceProvider) -> None:
    with _client(fake_provider, None) as c:
        empty = c.get("/api/v1/portfolio/health", headers=DEVICE_A).json()
        for symbol, quantity in (("BIST:THYAO", 100.0), ("BIST:GARAN", 5.0), ("NASDAQ:AAPL", 1.0)):
            r = c.put(
                f"/api/v1/portfolio/{symbol}",
                json={"quantity": quantity, "average_cost": 10.0},
                headers=DEVICE_A,
            )
            assert r.status_code == 200, r.text
        tr = c.get("/api/v1/portfolio/health", headers=DEVICE_A).json()
        en = c.get("/api/v1/portfolio/health", headers=DEVICE_A | EN).json()
    assert (empty["status"], empty["message"]) == ("empty", "Portföyde varlık yok.")
    assert tr["status"] == "ready"
    assert tr["priced"] == 3
    weights = {m["key"]: m["weight"] for m in tr["markets"]}
    assert set(weights) == {"bist", "us"}
    assert sum(weights.values()) == pytest.approx(1.0, abs=1e-3)
    # Same prices for every asset in the fake provider: the quantities decide, AAPL in USD.
    concentration = tr["concentration"]
    assert concentration["largest_symbol"] in ("BIST:THYAO", "NASDAQ:AAPL")
    assert concentration["level"] == "high"
    assert {w["code"] for w in tr["warnings"]} >= {"single_asset"}
    currency = tr["currency"]
    assert currency["try_weight"] + currency["foreign_weight"] == pytest.approx(1.0, abs=1e-3)
    assert tr["summary"][0].startswith("Fiyatı bilinen 3 varlık")
    assert en["summary"][0].startswith("3 priced assets")
    assert tr["concentration"] == en["concentration"]  # numbers from code, words per language


# ── daily AI limit ───────────────────────────────────────
def test_new_reports_count_against_the_device_limit(
    mocked: respx.MockRouter, fake_provider: FakePriceProvider
) -> None:
    llm = FakeLLM()
    with _client(fake_provider, llm, llm_per_user_daily_limit=1) as c:
        first = c.get(ANALYSIS, headers=DEVICE_A).json()
        refused = c.get(f"{ANALYSIS}?horizon=medium", headers=DEVICE_A).json()
        stored = c.get(ANALYSIS, headers=DEVICE_A).json()  # stored: free
        other = c.get(f"{ANALYSIS}?horizon=medium", headers=DEVICE_B).json()
    assert first["mode"] == "llm"
    assert (refused["mode"], refused["fallback_reason"]) == ("fallback", "user_quota")
    assert refused["scenarios"]  # the deterministic report is complete
    assert stored["generated_at"] == first["generated_at"]
    assert other["mode"] == "llm"  # the refused report was not stored for everyone
    assert llm.count(NarrativeOut) == 2
