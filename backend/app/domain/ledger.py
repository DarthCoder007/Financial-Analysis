"""Average-cost bookkeeping of a position. Pure, exact decimal arithmetic.

Buy   new average = (quantity * average + bought * price) / (quantity + bought)
Sell  realised profit/loss = (price - average) * sold; the average does not change
Fees and taxes are not part of it.
"""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, localcontext

UNIT = Decimal("1e-8")  # precision of quantities and average costs
CENT = Decimal("0.01")
PRECISION = 60  # 1e12 units at 1e9 each, with all decimals


class InsufficientQuantityError(Exception):
    """More is sold than is held."""


@dataclass(frozen=True, slots=True)
class Holding:
    quantity: float
    average_cost: float


@dataclass(frozen=True, slots=True)
class Sale:
    remaining: Holding | None  # None: everything was sold
    realized: float


def _dec(value: float) -> Decimal:
    return Decimal(str(value))  # the shortest text of the float: what the user typed


def _round(value: Decimal, step: Decimal) -> float:
    return float(value.quantize(step, rounding=ROUND_HALF_UP))


def buy(held: Holding | None, quantity: float, price: float) -> Holding:
    with localcontext() as ctx:
        ctx.prec = PRECISION
        q, p = _dec(quantity), _dec(price)
        if held is None:
            return Holding(_round(q, UNIT), _round(p, UNIT))
        q0, c0 = _dec(held.quantity), _dec(held.average_cost)
        total = q0 + q
        return Holding(_round(total, UNIT), _round((q0 * c0 + q * p) / total, UNIT))


def sell(held: Holding | None, quantity: float, price: float) -> Sale:
    if held is None:
        raise InsufficientQuantityError
    with localcontext() as ctx:
        ctx.prec = PRECISION
        q0, c0, q, p = (_dec(v) for v in (held.quantity, held.average_cost, quantity, price))
        rest = (q0 - q).quantize(UNIT, rounding=ROUND_HALF_UP)
        if rest < 0:
            raise InsufficientQuantityError
        realized = _round((p - c0) * q, CENT)
        return Sale(Holding(float(rest), held.average_cost) if rest > 0 else None, realized)


def amount(quantity: float, price: float) -> float:
    with localcontext() as ctx:
        ctx.prec = PRECISION
        return _round(_dec(quantity) * _dec(price), CENT)


def total(values: list[float]) -> float:
    with localcontext() as ctx:
        ctx.prec = PRECISION
        return _round(sum((_dec(v) for v in values), Decimal(0)), CENT)
