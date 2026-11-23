"""Average cost and realised profit/loss."""

import pytest

from app.domain.ledger import Holding, InsufficientQuantityError, amount, buy, sell, total


def test_a_buy_averages_the_cost() -> None:
    first = buy(None, 100, 10)
    assert first == Holding(100, 10)
    assert buy(first, 50, 16) == Holding(150, 12)


def test_decimals_do_not_drift() -> None:
    held = None
    for _ in range(10):
        held = buy(held, 0.1, 0.3)
    assert held == Holding(1.0, 0.3)


def test_a_sell_realises_against_the_average() -> None:
    sale = sell(Holding(150, 12), 60, 15)
    assert (sale.remaining, sale.realized) == (Holding(90, 12), 180.0)
    loss = sell(sale.remaining, 90, 11.5)
    assert (loss.remaining, loss.realized) == (None, -45.0)


def test_everything_can_be_sold_after_fractional_buys() -> None:
    held = buy(buy(None, 0.1, 10), 0.2, 10)
    assert held.quantity == 0.3  # 0.30000000000000004 in binary arithmetic
    assert sell(held, 0.3, 11).remaining is None


@pytest.mark.parametrize("held", [None, Holding(10, 5)])
def test_not_more_than_held(held: Holding | None) -> None:
    with pytest.raises(InsufficientQuantityError):
        sell(held, 10.00000001, 5)


def test_money_is_rounded_half_up() -> None:
    assert amount(3, 0.335) == 1.01  # 1.005
    assert sell(Holding(1, 1), 1, 1.005).realized == 0.01
    assert total([0.1, 0.2]) == 0.3
    assert total([]) == 0.0


def test_very_large_positions_stay_exact() -> None:
    assert buy(Holding(1e12, 1e9), 1e-8, 1e9).average_cost == 1e9
