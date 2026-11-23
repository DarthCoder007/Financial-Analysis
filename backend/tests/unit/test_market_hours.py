from datetime import datetime, timedelta

import pytest

from app.domain.market_hours import is_open, price_refresh_due
from app.schemas.common import Market


def _t(text: str) -> datetime:
    return datetime.fromisoformat(text)


@pytest.mark.parametrize(
    ("market", "at", "expected"),
    [
        (Market.BIST, "2026-11-23T07:00:00+00:00", True),  # 10:00 Istanbul
        (Market.BIST, "2026-11-23T15:30:00+00:00", True),  # 18:30, delayed closing prints
        (Market.BIST, "2026-11-23T16:00:00+00:00", False),
        (Market.BIST, "2026-11-22T10:00:00+00:00", False),  # Sunday
        (Market.NASDAQ, "2026-11-23T14:30:00+00:00", True),  # 09:30 New York (EST)
        (Market.NASDAQ, "2026-07-06T13:30:00+00:00", True),  # 09:30 New York (EDT)
        (Market.NYSE, "2026-11-23T13:30:00+00:00", False),
        (Market.TEFAS, "2026-11-23T10:00:00+00:00", False),
    ],
)
def test_is_open(market: Market, at: str, expected: bool) -> None:
    assert is_open(market, _t(at)) is expected


def test_refresh_once_after_the_close_then_rarely() -> None:
    closed = _t("2026-11-23T17:00:00+00:00")  # BIST closed
    assert price_refresh_due(Market.BIST, closed, None)
    assert price_refresh_due(Market.BIST, closed, _t("2026-11-23T15:30:00+00:00"))
    assert not price_refresh_due(Market.BIST, closed, closed - timedelta(minutes=10))
    assert price_refresh_due(Market.TEFAS, closed, closed - timedelta(hours=6))
