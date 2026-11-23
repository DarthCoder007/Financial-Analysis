from datetime import date
from typing import Any

import pandas as pd
import pytest
from yfinance import exceptions as yf_exc

from app.core.errors import ProviderUnavailableError, SymbolNotFoundError
from app.domain.symbols import parse_symbol
from app.providers.yfinance_provider import YFinancePriceProvider
from app.schemas.common import Interval

START, END = date(2026, 11, 1), date(2026, 11, 20)


def _raw() -> pd.DataFrame:
    idx = pd.DatetimeIndex(
        ["2026-11-19 00:00", "2026-11-20 00:00"], tz="Europe/Istanbul", name="Date"
    )
    return pd.DataFrame(
        {
            "Open": [1.0, 2.0],
            "High": [2.0, 3.0],
            "Low": [0.5, 1.5],
            "Close": [1.5, 2.5],
            "Volume": [100, 200],
        },
        index=idx,
    )


def _provider_with(
    monkeypatch: pytest.MonkeyPatch, outcomes: list[Any]
) -> tuple[YFinancePriceProvider, list[int]]:
    calls: list[int] = []

    def fake_download(*_: Any) -> tuple[pd.DataFrame, dict[str, Any]]:
        calls.append(1)
        outcome = outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome, {"currency": "TRY", "exchangeTimezoneName": "Europe/Istanbul"}

    provider = YFinancePriceProvider(timeout_seconds=5, attempts=3)
    monkeypatch.setattr(provider, "_download", fake_download)
    return provider, calls


async def test_transient_error_is_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    provider, calls = _provider_with(monkeypatch, [RuntimeError("curl timeout"), _raw()])
    frame = await provider.get_bars(parse_symbol("BIST:THYAO"), Interval.D1, START, END)
    assert len(calls) == 2
    # Daily bars are stamped at 00:00 UTC of the exchange-local session date.
    assert [t.isoformat() for t in frame.bars.index] == [
        "2026-11-19T00:00:00+00:00",
        "2026-11-20T00:00:00+00:00",
    ]
    assert list(frame.bars.columns) == ["open", "high", "low", "close", "volume"]
    assert frame.currency == "TRY"


async def test_minute_bars_keep_their_instant(monkeypatch: pytest.MonkeyPatch) -> None:
    raw = _raw()
    raw.index = pd.DatetimeIndex(
        ["2026-11-20 10:00", "2026-11-20 10:05"], tz="Europe/Istanbul", name="Datetime"
    )
    provider, _ = _provider_with(monkeypatch, [raw])
    frame = await provider.get_bars(parse_symbol("BIST:THYAO"), Interval.M5, START, END)
    assert [t.isoformat() for t in frame.bars.index] == [
        "2026-11-20T07:00:00+00:00",
        "2026-11-20T07:05:00+00:00",
    ]


async def test_persistent_error_becomes_provider_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider, calls = _provider_with(monkeypatch, [RuntimeError("down")] * 3)
    with pytest.raises(ProviderUnavailableError):
        await provider.get_bars(parse_symbol("NASDAQ:AAPL"), Interval.D1, START, END)
    assert len(calls) == 3


async def test_not_found_is_not_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    provider, calls = _provider_with(monkeypatch, [yf_exc.YFTzMissingError("ZZZZ.IS")])
    with pytest.raises(SymbolNotFoundError):
        await provider.get_bars(parse_symbol("BIST:ZZZZ"), Interval.D1, START, END)
    assert len(calls) == 1
