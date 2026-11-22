from datetime import date

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.core.disclaimer import Lang, get_disclaimer
from app.domain.indicators import rsi
from tests.conftest import FakePriceProvider


def _assert_error(resp_json: dict[str, object], code: str) -> None:
    err = resp_json["error"]
    assert isinstance(err, dict)
    assert err["code"] == code
    assert err["message"]
    assert err["request_id"]


def test_health(client: TestClient) -> None:
    r = client.get("/api/v1/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert {p["name"] for p in body["providers"]} == {"fake", "anthropic"}
    assert r.headers["X-Request-ID"]


def test_request_id_is_echoed(client: TestClient) -> None:
    r = client.get("/api/v1/health", headers={"X-Request-ID": "abc-123"})
    assert r.headers["X-Request-ID"] == "abc-123"


@pytest.mark.parametrize("lang", ["tr", "en"])
def test_disclaimer(client: TestClient, lang: str) -> None:
    r = client.get(f"/api/v1/meta/disclaimer?lang={lang}")
    assert r.status_code == 200
    assert r.json()["text"] == get_disclaimer(Lang(lang))


def test_prices_daily_6mo(client: TestClient) -> None:
    r = client.get("/api/v1/assets/BIST:THYAO/prices?interval=1d&range=6mo")
    assert r.status_code == 200
    body = r.json()
    assert body["symbol"] == "BIST:THYAO"
    assert body["provider_symbol"] == "THYAO.IS"
    assert body["currency"] == "TRY"
    bars = body["bars"]
    assert 120 <= len(bars) <= 135
    assert bars[0]["t"] >= "2026-05-21"
    assert bars[-1]["t"].startswith("2026-11-20T00:00:00")
    assert body["provenance"]["data_as_of"] == bars[-1]["t"]
    assert set(bars[0]) == {"t", "o", "h", "l", "c", "v"}
    assert all(b["l"] <= min(b["o"], b["c"]) and b["h"] >= max(b["o"], b["c"]) for b in bars)


def test_prices_url_encoded_symbol(client: TestClient) -> None:
    r = client.get("/api/v1/assets/nasdaq%3Aaapl/prices?range=1mo")
    assert r.status_code == 200
    assert r.json()["symbol"] == "NASDAQ:AAPL"


def test_prices_are_cached(client: TestClient, fake_provider: FakePriceProvider) -> None:
    for _ in range(3):
        assert client.get("/api/v1/assets/BIST:THYAO/prices").status_code == 200
    assert len(fake_provider.calls) == 1


@pytest.mark.parametrize(
    ("path", "status", "code"),
    [
        ("/api/v1/assets/THYAO/prices", 422, "INVALID_SYMBOL"),
        ("/api/v1/assets/LSE:VOD/prices", 422, "INVALID_SYMBOL"),
        ("/api/v1/assets/TEFAS:AFT/prices", 422, "MARKET_NOT_SUPPORTED"),
        ("/api/v1/assets/BIST:NOPE/prices", 404, "SYMBOL_NOT_FOUND"),
        ("/api/v1/assets/BIST:THYAO/prices?interval=5m", 422, "VALIDATION_ERROR"),
        ("/api/v1/assets/BIST:THYAO/prices?interval=1h&range=5y", 422, "VALIDATION_ERROR"),
        ("/api/v1/assets/BIST:THYAO/indicators?set=foo", 422, "VALIDATION_ERROR"),
        ("/api/v1/does-not-exist", 404, "NOT_FOUND"),
    ],
)
def test_error_envelope(client: TestClient, path: str, status: int, code: str) -> None:
    r = client.get(path)
    assert r.status_code == status
    _assert_error(r.json(), code)


def test_indicators_default_set(client: TestClient, fake_provider: FakePriceProvider) -> None:
    r = client.get("/api/v1/assets/BIST:THYAO/indicators?interval=1d&range=6mo")
    assert r.status_code == 200
    body = r.json()
    keys = [s["key"] for s in body["series"]]
    assert keys == ["rsi14", "macd", "bbands", "sma20", "sma50", "ema200", "atr14"]
    assert body["warmup_bars"] >= 600  # ema200 warm-up

    n_bars = len(client.get("/api/v1/assets/BIST:THYAO/prices?range=6mo").json()["bars"])
    for s in body["series"]:
        assert len(s["points"]) == n_bars
        assert s["points"][0]["t"] >= "2026-05-21"
        # Thanks to warm-up, even EMA200 has no nulls inside the visible range.
        first = s["points"][0]
        assert all(v is not None for k, v in first.items() if k != "t"), s["key"]

    by_kind = {s["kind"] for s in body["series"]}
    assert by_kind == {"line", "macd", "bands"}
    latest = body["latest"]
    assert latest["t"].startswith("2026-11-20")
    assert 0 <= latest["rsi14"] <= 100
    assert latest["macd_hist"] == pytest.approx(latest["macd"] - latest["macd_signal"], abs=1e-5)


def test_indicator_values_match_domain(
    client: TestClient, fake_provider: FakePriceProvider
) -> None:
    body = client.get("/api/v1/assets/NASDAQ:AAPL/indicators?set=rsi14&range=3mo").json()
    _, _, start, end = fake_provider.calls[-1]
    window = fake_provider.data.loc[
        (fake_provider.data.index >= pd.Timestamp(start, tz="UTC"))
        & (fake_provider.data.index <= pd.Timestamp(end, tz="UTC"))
    ]
    expected = rsi(window["close"], 14).iloc[-1]
    assert body["series"][0]["points"][-1]["value"] == pytest.approx(expected, abs=1e-6)
    assert start < date(2026, 8, 20)
