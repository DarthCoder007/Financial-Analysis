from datetime import date

import pytest

from app.core.errors import InvalidSymbolError, MarketNotSupportedError, ValidationAppError
from app.domain.indicators.spec import (
    BandsSpec,
    LineSpec,
    MacdSpec,
    parse_indicator_set,
    warmup_bars,
)
from app.domain.periods import bars_to_calendar_days, fetch_start, validate_interval_range
from app.domain.symbols import Symbol, parse_symbol
from app.providers.yfinance_provider import YFinancePriceProvider
from app.schemas.common import Interval, Market, Range


@pytest.mark.parametrize(
    ("raw", "market", "code"),
    [
        ("BIST:THYAO", Market.BIST, "THYAO"),
        ("bist:thyao", Market.BIST, "THYAO"),
        (" BIST:THYAO.IS ", Market.BIST, "THYAO"),
        ("BIST:XU100", Market.BIST, "XU100"),
        ("NASDAQ:AAPL", Market.NASDAQ, "AAPL"),
        ("NYSE:BRK.B", Market.NYSE, "BRK.B"),
        ("TEFAS:AFT", Market.TEFAS, "AFT"),
    ],
)
def test_parse_symbol_valid(raw: str, market: Market, code: str) -> None:
    sym = parse_symbol(raw)
    assert sym == Symbol(market, code)
    assert sym.canonical == f"{market.value}:{code}"


@pytest.mark.parametrize("raw", ["THYAO", "LSE:VOD", "BIST:", "BIST:TH YAO", "TEFAS:AFTX", ":AAPL"])
def test_parse_symbol_invalid(raw: str) -> None:
    with pytest.raises(InvalidSymbolError):
        parse_symbol(raw)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("BIST:THYAO", "THYAO.IS"),
        ("BIST:XU100", "XU100.IS"),
        ("NASDAQ:AAPL", "AAPL"),
        ("NYSE:BRK.B", "BRK-B"),
    ],
)
def test_yfinance_symbol_mapping(raw: str, expected: str) -> None:
    assert YFinancePriceProvider().provider_symbol(parse_symbol(raw)) == expected


def test_yfinance_rejects_tefas() -> None:
    provider = YFinancePriceProvider()
    sym = parse_symbol("TEFAS:AFT")
    assert not provider.supports(sym, Interval.D1)
    with pytest.raises(MarketNotSupportedError):
        provider.provider_symbol(sym)


def test_parse_indicator_set_defaults_and_dedup() -> None:
    specs = parse_indicator_set("rsi, RSI14, macd, bb, sma50, ema, atr")
    assert specs == [
        LineSpec("rsi", 14),
        MacdSpec(),
        BandsSpec(),
        LineSpec("sma", 50),
        LineSpec("ema", 20),
        LineSpec("atr", 14),
    ]


@pytest.mark.parametrize("raw", ["", "foo", "sma1", "sma999", ",".join(["sma2"] * 13)])
def test_parse_indicator_set_invalid(raw: str) -> None:
    with pytest.raises(ValidationAppError):
        parse_indicator_set(raw)


def test_warmup_sizes() -> None:
    assert warmup_bars(LineSpec("sma", 50)) == 50
    assert warmup_bars(LineSpec("ema", 200)) == 600
    assert warmup_bars(LineSpec("rsi", 14)) == 140
    assert warmup_bars(MacdSpec()) == 87


def test_hourly_range_limit() -> None:
    validate_interval_range(Interval.H1, Range.Y1)
    with pytest.raises(ValidationAppError):
        validate_interval_range(Interval.H1, Range.Y5)


def test_lookback_windows() -> None:
    assert bars_to_calendar_days(0, Interval.D1) == 0
    assert bars_to_calendar_days(250, Interval.D1) >= 350
    today = date(2026, 11, 20)
    assert fetch_start(today, Interval.H1, Range.Y1, warmup=600) >= date(2024, 11, 21)
