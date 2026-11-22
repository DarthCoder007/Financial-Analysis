"""Smoke tests against the real Yahoo Finance API. Run explicitly: `uv run pytest -m live`."""

import pytest
import ta
import yfinance as yf
from fastapi.testclient import TestClient

from app.core.config import AppEnv, Settings
from app.main import create_app

pytestmark = pytest.mark.live


@pytest.fixture(scope="module")
def live_client() -> TestClient:
    return TestClient(create_app(Settings(app_env=AppEnv.TEST, log_level="WARNING")))


@pytest.mark.parametrize(("symbol", "currency"), [("BIST:THYAO", "TRY"), ("NASDAQ:AAPL", "USD")])
def test_live_prices_and_indicators(live_client: TestClient, symbol: str, currency: str) -> None:
    p = live_client.get(f"/api/v1/assets/{symbol}/prices?interval=1d&range=6mo")
    assert p.status_code == 200, p.text
    body = p.json()
    assert body["currency"] == currency
    assert len(body["bars"]) > 100

    i = live_client.get(f"/api/v1/assets/{symbol}/indicators?interval=1d&range=6mo")
    assert i.status_code == 200, i.text
    latest = i.json()["latest"]
    assert latest["close"] == body["bars"][-1]["c"]

    # Independent cross-check: raw yfinance data + `ta` reference library.
    ticker = body["provider_symbol"]
    raw = yf.Ticker(ticker).history(period="2y", interval="1d", auto_adjust=True)
    close = raw["Close"].dropna()
    ref_sma50 = ta.trend.SMAIndicator(close, window=50).sma_indicator().iloc[-1]
    ref_rsi = ta.momentum.RSIIndicator(close, window=14).rsi().iloc[-1]
    assert latest["sma50"] == pytest.approx(ref_sma50, rel=1e-4)
    assert latest["rsi14"] == pytest.approx(ref_rsi, abs=0.01)
