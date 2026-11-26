"""Period profit/loss: pure math over daily closes and the transaction log."""

import datetime as dt

import pandas as pd
import pytest

from app.portfolio.performance import Flow, Holding, books, close_on, measure, period_start
from app.schemas.portfolio import FxRate, PnlPeriod

TODAY = dt.date(2026, 11, 20)


def closes(*pairs: tuple[str, float]) -> pd.Series:
    return pd.Series([p for _, p in pairs], index=[dt.date.fromisoformat(d) for d, _ in pairs])


SERIES = closes(
    ("2026-10-15", 90),
    ("2026-11-12", 95),
    ("2026-11-13", 100),
    ("2026-11-19", 104),
    ("2026-11-20", 110),
)


def holding(**kw: object) -> Holding:
    base: dict[str, object] = {
        "symbol": "BIST:THYAO",
        "currency": "TRY",
        "quantity": 10.0,
        "average_cost": 80.0,
        "closes": SERIES,
    }
    return Holding(**(base | kw))  # type: ignore[arg-type]


def test_close_on_takes_last_close_on_or_before() -> None:
    assert close_on(SERIES, dt.date(2026, 11, 14)) == 100
    assert close_on(SERIES, dt.date(2026, 10, 1)) is None


def test_period_starts() -> None:
    h = holding()
    assert period_start(h, PnlPeriod.DAY, TODAY) == dt.date(2026, 11, 19)
    assert period_start(h, PnlPeriod.WEEK, TODAY) == dt.date(2026, 11, 13)
    assert period_start(h, PnlPeriod.MONTH, TODAY) == dt.date(2026, 10, 21)


def test_held_through_the_period() -> None:
    m = measure(holding(), dt.date(2026, 11, 13))
    assert m is not None
    assert (m.value, m.base, m.pnl, m.entered) == (1100, 1000, 100, False)


def test_buy_inside_the_period_is_a_flow_not_a_gain() -> None:
    # 5 held at the start (close 100), 5 more bought at 106 inside the period
    flows = (Flow(dt.date(2026, 10, 1), "buy", 5, 400), Flow(dt.date(2026, 11, 18), "buy", 5, 530))
    m = measure(holding(flows=flows), dt.date(2026, 11, 13))
    assert m is not None
    assert m.base == 500 + 530
    assert m.pnl == pytest.approx(1100 - 500 - 530)  # 70
    assert m.entered


def test_sell_and_dividend_inside_the_period() -> None:
    flows = (
        Flow(dt.date(2026, 10, 1), "buy", 15, 1200),
        Flow(dt.date(2026, 11, 17), "sell", 5, 520),
        Flow(dt.date(2026, 11, 18), "dividend", 0, 30),
    )
    m = measure(holding(flows=flows), dt.date(2026, 11, 13))
    assert m is not None
    assert m.base == 1500  # 15 at 100
    assert m.pnl == pytest.approx(1100 - 1500 + 520 + 30)  # 150


def test_typed_in_after_the_start_is_marked_to_market() -> None:
    # no logged buy (typed in by hand at an old cost): its earlier gain is not this week's
    m = measure(holding(), dt.date(2026, 11, 13))
    assert m is not None
    assert (m.base, m.pnl, m.entered) == (1000, 100, False)


def test_no_price_at_the_start_is_skipped() -> None:
    assert measure(holding(), dt.date(2026, 9, 1)) is None


def test_books_convert_at_one_rate() -> None:
    usd = holding(symbol="NASDAQ:AAPL", currency="USD", quantity=1.0, average_cost=100.0)
    fx = FxRate(pair="USD/TRY", rate=40.0, date=TODAY, source="TCMB")
    try_book, usd_book = books([holding(), usd], fx, TODAY)
    assert (try_book.currency, usd_book.currency) == ("TRY", "USD")
    total = {p.period: p for p in try_book.periods}[PnlPeriod.TOTAL]
    assert total.value == 1100 + 110 * 40
    assert total.pnl == 300 + 10 * 40
    assert total.pnl_ratio == pytest.approx(700 / 4800, abs=1e-6)
    day = {p.period: p for p in usd_book.periods}[PnlPeriod.DAY]
    assert day.pnl == pytest.approx((60 + 6 * 40) / 40)
    assert day.since == dt.date(2026, 11, 19)
    assert try_book.converted
    assert usd_book.converted


def test_books_without_rate_stay_per_currency() -> None:
    only = books([holding()], None, TODAY)
    assert [b.currency for b in only] == ["TRY"]
    assert not only[0].converted
    assert [p.period for p in only[0].periods] == list(PnlPeriod)
