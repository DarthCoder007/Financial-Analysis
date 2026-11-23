import json
from datetime import date
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pandas as pd
import pytest
import respx

from app.core.errors import ProviderUnavailableError, SymbolNotFoundError, ValidationAppError
from app.domain.indicators.engine import snapshot
from app.domain.symbols import parse_symbol
from app.providers.tefas_provider import (
    PRICE_URL,
    TefasFundProvider,
    nav_rows_to_bars,
    resample_weekly,
    snap_period_months,
)
from app.schemas.common import Interval

FIXTURES = Path(__file__).parents[1] / "fixtures"
AFT = parse_symbol("TEFAS:AFT")


def _fixture() -> dict[str, Any]:
    data: dict[str, Any] = json.loads((FIXTURES / "tefas_aft_1m.json").read_text(encoding="utf-8"))
    return data


@pytest.mark.parametrize(
    ("start", "expected"),
    [
        (date(2026, 11, 20), 1),
        (date(2026, 10, 1), 3),
        (date(2026, 5, 25), 12),  # 6 months + 1 needs the 12-month window
        (date(2025, 11, 22), 36),
        (date(2023, 1, 1), 60),
        (date(2010, 1, 1), 60),  # capped at TEFAS' 5-year history
    ],
)
def test_snap_period_months(start: date, expected: int) -> None:
    assert snap_period_months(start, date(2026, 11, 22)) == expected


def test_nav_rows_become_flat_bars() -> None:
    bars = nav_rows_to_bars(
        [
            {"tarih": "2026-11-19", "fiyat": 1.5},
            {"tarih": "2026-11-18", "fiyat": 1.4},
            {"tarih": "2026-11-19", "fiyat": 1.55},  # duplicate date: later row wins
            {"tarih": "bad", "fiyat": 1.0},
            {"tarih": "2026-11-17", "fiyat": None},
            {"tarih": "2026-11-16", "fiyat": 0},
        ]
    )
    assert [t.date().isoformat() for t in bars.index] == ["2026-11-18", "2026-11-19"]
    assert str(pd.DatetimeIndex(bars.index).tz) == "UTC"
    assert (bars["open"] == bars["close"]).all()
    assert (bars["high"] == bars["low"]).all()
    assert bars["volume"].isna().all()
    assert bars["close"].iloc[-1] == 1.55


def test_weekly_resample_aggregates_daily_navs() -> None:
    daily = nav_rows_to_bars(
        [
            {"tarih": "2026-11-09", "fiyat": 10.0},  # Mon
            {"tarih": "2026-11-11", "fiyat": 12.0},
            {"tarih": "2026-11-13", "fiyat": 11.0},  # Fri
            {"tarih": "2026-11-16", "fiyat": 11.5},  # next Mon
        ]
    )
    weekly = resample_weekly(daily)
    assert [t.date().isoformat() for t in weekly.index] == ["2026-11-09", "2026-11-16"]
    first = weekly.iloc[0]
    assert (first["open"], first["high"], first["low"], first["close"]) == (10.0, 12.0, 10.0, 11.0)


@respx.mock
async def test_get_bars_parses_live_fixture() -> None:
    route = respx.post(PRICE_URL).mock(return_value=httpx.Response(200, json=_fixture()))
    async with httpx.AsyncClient() as client:
        provider = TefasFundProvider(client, backoff_seconds=0)
        frame = await provider.get_bars(AFT, Interval.D1, date(2026, 10, 1), date(2026, 11, 22))
    sent = json.loads(route.calls[0].request.content)
    assert sent["fonKodu"] == "AFT"
    assert sent["dil"] == "TR"
    assert sent["periyod"] in (3, 6)
    assert frame.price_kind == "nav"
    assert frame.currency == "TRY"
    assert frame.name
    assert "TEKNOLOJ" in frame.name
    assert len(frame.bars) == 23
    assert frame.bars.index[-1].date() == date(2026, 11, 20)


@respx.mock
async def test_transient_5xx_is_retried() -> None:
    respx.post(PRICE_URL).mock(
        side_effect=[
            httpx.Response(503),
            httpx.ConnectError("boom"),
            httpx.Response(200, json=_fixture()),
        ]
    )
    async with httpx.AsyncClient() as client:
        frame = await TefasFundProvider(client, backoff_seconds=0).get_bars(
            AFT, Interval.D1, date(2026, 10, 1), date(2026, 11, 22)
        )
    assert not frame.bars.empty


@respx.mock
async def test_persistent_failure_is_provider_unavailable() -> None:
    respx.post(PRICE_URL).mock(return_value=httpx.Response(502))
    async with httpx.AsyncClient() as client:
        with pytest.raises(ProviderUnavailableError):
            await TefasFundProvider(client, attempts=2, backoff_seconds=0).get_bars(
                AFT, Interval.D1, date(2026, 10, 1), date(2026, 11, 22)
            )


@respx.mock
async def test_unknown_fund_is_not_found() -> None:
    respx.post(PRICE_URL).mock(
        return_value=httpx.Response(
            200, json={"errorCode": None, "errorMessage": None, "resultList": []}
        )
    )
    async with httpx.AsyncClient() as client:
        with pytest.raises(SymbolNotFoundError):
            await TefasFundProvider(client, backoff_seconds=0).get_bars(
                parse_symbol("TEFAS:ZZZ"), Interval.D1, date(2026, 10, 1), date(2026, 11, 22)
            )


@respx.mock
async def test_tefas_error_message_is_provider_error() -> None:
    respx.post(PRICE_URL).mock(
        return_value=httpx.Response(
            200, json={"errorCode": None, "errorMessage": "Sistem Hatası!!", "resultList": None}
        )
    )
    async with httpx.AsyncClient() as client:
        with pytest.raises(ProviderUnavailableError):
            await TefasFundProvider(client, backoff_seconds=0).get_bars(
                AFT, Interval.D1, date(2026, 10, 1), date(2026, 11, 22)
            )


@pytest.mark.parametrize("interval", [Interval.M5, Interval.M15, Interval.H1])
async def test_intraday_intervals_are_rejected_for_funds(interval: Interval) -> None:
    async with httpx.AsyncClient() as client:
        provider = TefasFundProvider(client)
        assert provider.supports(AFT, interval)  # claims it, to give a precise error
        with pytest.raises(ValidationAppError, match="one price per day"):
            await provider.get_bars(AFT, interval, date(2026, 11, 1), date(2026, 11, 22))


# ── indicator safety on NAV series (o = h = l = c, no volume) ─────────────────


def _nav_frame(prices: np.ndarray) -> pd.DataFrame:
    idx = pd.bdate_range(end="2026-11-20", periods=len(prices), tz="UTC")
    rows = [
        {"tarih": t.date().isoformat(), "fiyat": float(p)} for t, p in zip(idx, prices, strict=True)
    ]
    return nav_rows_to_bars(rows)


def test_indicators_on_trending_nav_are_finite() -> None:
    rng = np.random.default_rng(7)
    prices = 1.0 * np.exp(np.cumsum(rng.normal(0.0004, 0.01, 900)))
    snap = snapshot(_nav_frame(prices))
    assert all(v is not None and np.isfinite(v) for v in snap.values())
    # ATR on NAV degenerates to the smoothed absolute close-to-close move.
    assert snap["atr14"] is not None
    assert snap["atr14"] > 0


def test_indicators_on_flat_nav_have_no_division_errors() -> None:
    snap = snapshot(_nav_frame(np.full(300, 2.5)))
    assert snap["rsi14"] == 50.0
    assert snap["atr14"] == 0.0
    assert snap["atr14_pct"] == 0.0
    assert snap["bb_percent_b"] == 0.5
    assert snap["bb_bandwidth"] == 0.0
    assert snap["price_vs_sma50"] == 0.0
    assert all(v is None or np.isfinite(v) for v in snap.values())
