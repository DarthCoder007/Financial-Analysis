from collections.abc import Iterator
from datetime import UTC, date, datetime
from typing import ClassVar

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.core.config import AppEnv, Settings
from app.core.errors import SymbolNotFoundError
from app.domain.symbols import Symbol
from app.main import create_app
from app.providers.base import PriceFrame
from app.providers.registry import ProviderRegistry
from app.schemas.common import Interval, Market

FIXED_NOW = datetime(2026, 11, 20, 18, 0, tzinfo=UTC)


def make_ohlcv(n: int = 3000, *, seed: int = 42, end: str = "2026-11-20") -> pd.DataFrame:
    """Deterministic geometric random walk on business days, stamped at 00:00 UTC."""
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range(end=end, periods=n, tz="UTC", name="t")
    close = 100 * np.exp(np.cumsum(rng.normal(0.0003, 0.018, n)))
    open_ = close * (1 + rng.normal(0, 0.004, n))
    high = np.maximum(open_, close) * (1 + np.abs(rng.normal(0, 0.006, n)))
    low = np.minimum(open_, close) * (1 - np.abs(rng.normal(0, 0.006, n)))
    volume = rng.integers(1_000_000, 20_000_000, n).astype("float64")
    return pd.DataFrame(
        {"open": open_, "high": high, "low": low, "close": close, "volume": volume}, index=idx
    )


@pytest.fixture(scope="session")
def ohlcv() -> pd.DataFrame:
    return make_ohlcv()


class FakePriceProvider:
    name = "fake"
    markets: ClassVar[frozenset[Market]] = frozenset({Market.BIST, Market.NASDAQ, Market.NYSE})

    def __init__(self, data: pd.DataFrame) -> None:
        self.data = data
        self.calls: list[tuple[str, Interval, date, date]] = []

    def supports(self, symbol: Symbol, interval: Interval) -> bool:
        return symbol.market in self.markets

    def provider_symbol(self, symbol: Symbol) -> str:
        return f"{symbol.code}.IS" if symbol.market is Market.BIST else symbol.code

    async def get_bars(
        self, symbol: Symbol, interval: Interval, start: date, end: date
    ) -> PriceFrame:
        self.calls.append((symbol.canonical, interval, start, end))
        if symbol.code == "NOPE":
            raise SymbolNotFoundError(f"{symbol} not found")
        lo, hi = pd.Timestamp(start, tz="UTC"), pd.Timestamp(end, tz="UTC")
        bars = self.data.loc[(self.data.index >= lo) & (self.data.index <= hi)]
        return PriceFrame(
            symbol=symbol,
            provider_symbol=self.provider_symbol(symbol),
            bars=bars,
            currency="TRY" if symbol.market is Market.BIST else "USD",
            exchange_timezone="Europe/Istanbul",
            source=self.name,
            delayed_minutes=15,
            adjusted=True,
        )


@pytest.fixture
def fake_provider(ohlcv: pd.DataFrame) -> FakePriceProvider:
    return FakePriceProvider(ohlcv)


def test_settings(**overrides: object) -> Settings:
    """Isolated settings: in-memory DB, no scheduler, no retry backoff, no KAP pacing."""
    base: dict[str, object] = {
        "app_env": AppEnv.TEST,
        "log_level": "WARNING",
        "price_cache_ttl_seconds": 60,
        "database_url": "sqlite+aiosqlite://",
        "db_init": "create_all",
        "scheduler_enabled": False,
        "auth_argon2_memory_kib": 1024,
        "http_backoff_seconds": 0.0,
        "kap_min_interval_seconds": 0.0,
        "news_tracked_symbols": "",
        "anthropic_api_key": None,  # never reach the real LLM from tests (see FakeLLM)
        "eodhd_api_key": None,
        "twelve_data_api_key": None,
    }
    base.update(overrides)
    # _env_file=None: ignore the developer's .env (it may hold a real ANTHROPIC_API_KEY)
    return Settings(_env_file=None, **base)  # type: ignore[arg-type]


test_settings.__test__ = False  # type: ignore[attr-defined]  # not a pytest test


@pytest.fixture
def client(fake_provider: FakePriceProvider) -> Iterator[TestClient]:
    app = create_app(
        test_settings(), registry=ProviderRegistry([fake_provider]), clock=lambda: FIXED_NOW
    )
    with TestClient(app) as c:
        yield c
