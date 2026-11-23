"""TCMB rate, İş Yatırım page, Yahoo fallback figures, last-good cache and converted totals."""

import asyncio
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest

from app.core.cache import LastGood
from app.core.errors import ProviderUnavailableError
from app.portfolio.service import combined_totals, portfolio_totals
from app.providers.isyatirim import parse_page
from app.providers.tcmb import parse_usd_try
from app.providers.yfinance_fundamentals import ratios_from_info
from app.schemas.common import Market
from app.schemas.portfolio import FxRate, PortfolioPosition
from app.schemas.watchlist import WatchlistQuote
from tests.integration.conftest import FIXTURES, MutableClock

XML = (FIXTURES / "tcmb_today.xml").read_bytes()
HTML = (FIXTURES / "isyatirim_ratios.html").read_text(encoding="utf-8")
NOW = datetime(2026, 11, 20, 18, 0, tzinfo=UTC)


# ── TCMB ────────────────────────────────────────────────────────────────


def test_forex_buying_rate_of_one_dollar() -> None:
    quote = parse_usd_try(XML)
    assert (quote.rate, quote.date) == (50.4028, date(2026, 11, 20))
    per_hundred = XML.replace(b"<Unit>1</Unit>", b"<Unit>100</Unit>", 1)
    assert parse_usd_try(per_hundred.replace(b"50.4028", b"5040.28")).rate == pytest.approx(50.4028)


@pytest.mark.parametrize(
    "content",
    [
        b"",
        b"<html><body>Bakim</body></html>",
        XML[:400],
        XML.replace(b'Kod="USD"', b'Kod="XXX"'),
        XML.replace(b"50.4028", b""),
        XML.replace(b"50.4028", b"0"),
        XML.replace(b"50.4028", b"-5"),
        XML.replace(b"50.4028", b"nan"),
        XML.replace(b"50.4028", b"inf"),
        XML.replace(b"50.4028", b"50,40"),
        XML.replace(b"50.4028", b"504028"),
        XML.replace(b"<Unit>1</Unit>", b"<Unit>0</Unit>"),
        XML.replace(b'Tarih="20.11.2026"', b'Tarih=""'),
        XML.replace(b"<Tarih_Date", b'<!DOCTYPE x [<!ENTITY a "b">]><Tarih_Date', 1),
        XML.decode().encode("utf-16"),
        b"\xff\xfe\x00",
    ],
)
def test_unreadable_rate_is_rejected(content: bytes) -> None:
    with pytest.raises(ValueError, match=r".*"):
        parse_usd_try(content)


# ── İş Yatırım ──────────────────────────────────────────────────────────


def test_company_figures() -> None:
    companies = parse_page(HTML, min_companies=1)
    thyao = companies["THYAO"]
    assert (thyao.close, thyao.market_cap) == (329, 454_020_000_000)
    assert (thyao.pe, thyao.pb, thyao.period) == (3.1, 0.4, "2026-09")
    assert thyao.not_meaningful == frozenset()
    assert companies["ASELS"].market_cap == 1_491_120_000_000
    sasa = companies["SASA"]
    assert (sasa.pe, sasa.pb, sasa.not_meaningful) == (None, 0.4, frozenset({"pe"}))


def test_columns_are_found_by_heading() -> None:
    # A new first column after the code must not shift the values.
    page = HTML.replace("<th>Kod</th>", "<th>Kod</th><th>Yeni</th>")
    page = page.replace("</a></td>", "</a></td><td>99,9</td>")
    assert parse_page(page, min_companies=1) == parse_page(HTML, min_companies=1)


@pytest.mark.parametrize(
    "page",
    [
        "",
        "<html><body>Bakım çalışması</body></html>",
        HTML.replace("temelfinansal", "baska"),
        HTML.replace("<th>Kod</th>", "<th>Hisse</th>"),
        HTML.replace(">PD/DD<", ">P/B<"),
        HTML.replace("Piyasa Değeri<br />(mn TL)", "Piyasa Değeri<br />(bin TL)"),
    ],
)
def test_changed_layout_is_rejected(page: str) -> None:
    with pytest.raises(ValueError, match=r".*"):
        parse_page(page, min_companies=1)


def test_incomplete_page_is_rejected() -> None:
    with pytest.raises(ValueError, match="only 5/5 companies"):
        parse_page(HTML)


@pytest.mark.parametrize("text", ["", "-", "n/a", "-3,1", "0,0", "1.2.3", "3.1", "1e5", "<b>"])
def test_odd_numbers_become_null(text: str) -> None:
    page = HTML.replace('<td class="text-right">3,1</td>', f'<td class="text-right">{text}</td>')
    thyao = parse_page(page, min_companies=1)["THYAO"]
    assert thyao.pe is None
    assert thyao.not_meaningful == frozenset()
    assert thyao.pb == 0.4


# ── Yahoo fallback ──────────────────────────────────────────────────────


def info(**changes: Any) -> dict[str, Any]:
    return {
        "currency": "TRY",
        "financialCurrency": "TRY",
        "marketCap": 605_640_000_000,
        "trailingPE": 5.04,
        "priceToBook": 1.17,
        "previousClose": 144.2,
    } | changes


def test_yahoo_figures_of_a_company_reporting_in_lira() -> None:
    r = ratios_from_info(info())
    assert r is not None
    assert (r.pe, r.pb, r.market_cap, r.close) == (5.0, 1.2, 605_640_000_000, 144.2)
    assert r.period is None
    high = ratios_from_info(info(trailingPE=445.0))
    assert high is not None
    assert (high.pe, high.not_meaningful) == (None, frozenset({"pe"}))


@pytest.mark.parametrize("reporting", ["USD", "EUR", None])
def test_yahoo_ratios_of_other_reporting_currencies_are_not_used(reporting: str | None) -> None:
    r = ratios_from_info(info(financialCurrency=reporting, priceToBook=19.12))
    assert r is not None
    assert (r.pe, r.pb, r.not_meaningful) == (None, None, frozenset())
    assert r.market_cap == 605_640_000_000


def test_yahoo_odd_values() -> None:
    assert ratios_from_info({}) is None
    assert ratios_from_info(info(currency="USD")) is None
    odd = ratios_from_info(info(trailingPE="Infinity", priceToBook=float("nan"), marketCap=True))
    assert odd is None
    loss = ratios_from_info(info(trailingPE=-3.0))
    assert loss is not None
    assert loss.pe is None


# ── Last-good cache ─────────────────────────────────────────────────────


class Source:
    def __init__(self) -> None:
        self.calls = 0
        self.fail = False
        self.gate: asyncio.Event | None = None

    async def load(self) -> int:
        self.calls += 1
        if self.gate:
            await self.gate.wait()
        if self.fail:
            raise ProviderUnavailableError("down")
        return self.calls


def last_good(source: Source, clock: MutableClock) -> LastGood[int]:
    return LastGood(source.load, ttl=timedelta(hours=1), max_age=timedelta(hours=10), clock=clock)


async def test_last_good_value_survives_an_outage() -> None:
    source, clock = Source(), MutableClock(NOW)
    cache = last_good(source, clock)
    assert await cache.get() == (1, NOW)
    clock.advance(minutes=59)
    assert await cache.get() == (1, NOW)
    source.fail = True
    clock.advance(minutes=2)
    assert await cache.get() == (1, NOW)
    assert source.calls == 2
    assert await cache.get() == (1, NOW)  # left alone for a while
    assert source.calls == 2
    clock.advance(minutes=3)
    source.fail = False
    assert (await cache.get())[0] == 3
    source.fail = True
    clock.advance(hours=11)
    with pytest.raises(ProviderUnavailableError):
        await cache.get()  # too old by now


async def test_last_good_without_any_value() -> None:
    source, clock = Source(), MutableClock(NOW)
    source.fail = True
    cache = last_good(source, clock)
    for _ in range(3):
        with pytest.raises(ProviderUnavailableError):
            await cache.get()
    assert source.calls == 1


async def test_slow_load_continues_in_the_background() -> None:
    source, clock = Source(), MutableClock(NOW)
    source.gate = asyncio.Event()
    cache = last_good(source, clock)
    with pytest.raises(ProviderUnavailableError):
        await cache.get(0.01)
    source.gate.set()
    await asyncio.sleep(0.01)
    assert await cache.get(0.01) == (1, NOW)
    assert source.calls == 1


# ── Converted totals ────────────────────────────────────────────────────


def position(
    symbol: str, currency: str, quantity: float, cost: float, price: float | None
) -> PortfolioPosition:
    quote = None
    if price is not None:
        quote = WatchlistQuote(last_price=price, change_1d=None, currency=currency, data_as_of=NOW)
    return PortfolioPosition(
        symbol=symbol,
        market=Market.BIST,
        name=None,
        quantity=quantity,
        average_cost=cost,
        currency=currency,
        quote=quote,
        quote_error=None,
        cost=quantity * cost,
        value=None if price is None else quantity * price,
        pnl=None,
        pnl_ratio=None,
        new_radar=None,
        negative_kap=None,
        alerts_until=None,
        updated_at=NOW,
    )


FX = FxRate(pair="USD/TRY", rate=50.0, date=date(2026, 11, 20), source="TCMB")


def test_combined_balance_in_both_currencies() -> None:
    held = [
        position("BIST:THYAO", "TRY", 10, 800, 1000),  # 8.000 -> 10.000 TRY
        position("NASDAQ:AAPL", "USD", 2, 100, 150),  # 200 -> 300 USD
        position("BIST:GARAN", "TRY", 10, 100, None),  # no price
        position("X:EUR", "EUR", 1, 100, 100),
    ]
    in_try, in_usd = combined_totals(held, FX)
    assert (in_try.currency, in_try.positions) == ("TRY", 2)
    assert (in_try.cost, in_try.value, in_try.pnl) == (18_000, 25_000, 7_000)
    assert (in_usd.currency, in_usd.cost, in_usd.value, in_usd.pnl) == ("USD", 360, 500, 140)
    assert in_try.pnl_ratio == in_usd.pnl_ratio == round(7 / 18, 6)
    assert {t.currency for t in portfolio_totals(held)} == {"TRY", "USD", "EUR"}  # unchanged


def test_combined_balance_is_not_built_from_rounded_rows() -> None:
    held = [position(f"BIST:A{i}", "TRY", 1, 0.004, 0.004) for i in range(1000)]
    assert combined_totals(held, FX)[0].value == 4.0


def test_nothing_to_combine() -> None:
    assert combined_totals([], FX) == []
    assert combined_totals([position("X:EUR", "EUR", 1, 1, 1)], FX) == []
    assert combined_totals([position("BIST:A", "TRY", 1, 1, None)], FX) == []
