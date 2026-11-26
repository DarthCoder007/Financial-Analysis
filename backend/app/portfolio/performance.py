"""Profit/loss of the open positions over a day, a week, a month and in total.

Numbers come from code only: daily closes from the price service, quantities and flows from the
position and its transaction log. For a period starting at the close of `since`:

    pnl = value now - value at `since` - buys + sells + dividends (all within the period)

The quantity at `since` is the current quantity with the period's buys taken out and its sells put
back; quantity without a logged buy in the period counts as held at `since`, because the day it was
typed in is not the day it was bought. The ratio's base is the value at `since` plus the
period's buys: the capital that was at work. Commissions and taxes are not known and not included.
"""

import asyncio
import datetime as dt
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta

import pandas as pd

from app.core.disclaimer import get_disclaimer
from app.core.errors import AppError
from app.db.models import PortfolioPositionRow, PortfolioTransactionRow
from app.domain.symbols import parse_symbol
from app.portfolio.repository import PortfolioRepository
from app.portfolio.transactions import TransactionRepository
from app.schemas.portfolio import (
    FxRate,
    PerformanceBook,
    PeriodPnl,
    PnlPeriod,
    PortfolioPerformance,
)
from app.services.fx_service import FxService
from app.services.price_service import PriceService

MONEY_DECIMALS = 2
RATIO_DECIMALS = 6
CONVERTIBLE = ("TRY", "USD")
PERIOD_DAYS = {PnlPeriod.WEEK: 7, PnlPeriod.MONTH: 30}
UNKNOWN = "?"
CONCURRENCY = 8
BUDGET_SECONDS = 12.0


@dataclass(frozen=True, slots=True)
class Flow:
    on: dt.date
    kind: str  # buy | sell | dividend
    quantity: float
    amount: float


@dataclass(frozen=True, slots=True)
class Holding:
    symbol: str
    currency: str
    quantity: float
    average_cost: float
    closes: pd.Series  # daily closes, indexed by session date, ascending
    flows: tuple[Flow, ...] = field(default=())


@dataclass(frozen=True, slots=True)
class Measure:
    value: float
    base: float
    pnl: float
    entered: bool


def close_on(closes: pd.Series, day: dt.date) -> float | None:
    """Last close on or before `day`; None when the history starts later."""
    before = closes[closes.index <= day]
    if before.empty:
        return None
    value = float(before.iloc[-1])
    return value if math.isfinite(value) else None


def period_start(holding: Holding, period: PnlPeriod, today: dt.date) -> dt.date | None:
    """Day: the previous session (as the daily change); week/month: calendar days back."""
    if period is PnlPeriod.DAY:
        dates = list(holding.closes.index)
        return dates[-2] if len(dates) > 1 else None
    return today - timedelta(days=PERIOD_DAYS[period])


def measure(holding: Holding, since: dt.date) -> Measure | None:
    """One position over the period after the close of `since`. Pure."""
    if holding.closes.empty:
        return None
    last = float(holding.closes.iloc[-1])
    if not math.isfinite(last):
        return None
    inside = [f for f in holding.flows if f.on > since]
    bought = sum(f.amount for f in inside if f.kind == "buy")
    sold = sum(f.amount for f in inside if f.kind == "sell")
    dividends = sum(f.amount for f in inside if f.kind == "dividend")
    quantity_then = holding.quantity
    quantity_then -= sum(f.quantity for f in inside if f.kind == "buy")
    quantity_then += sum(f.quantity for f in inside if f.kind == "sell")
    quantity_then = max(0.0, quantity_then)
    # Quantity without a logged buy in the period (typed in by hand, or bought earlier) was held
    # at `since`: the day it was typed in is not its purchase date, so its old gain stays out.
    entered = any(f.kind == "buy" for f in inside)
    price_then = close_on(holding.closes, since) if quantity_then > 0 else 0.0
    if price_then is None:
        return None
    value = holding.quantity * last
    value_then = quantity_then * price_then
    pnl = value - value_then - bought + sold + dividends
    return Measure(value=value, base=value_then + bought, pnl=pnl, entered=entered)


def total_measure(holding: Holding) -> Measure | None:
    if holding.closes.empty:
        return None
    last = float(holding.closes.iloc[-1])
    if not math.isfinite(last):
        return None
    cost = holding.quantity * holding.average_cost
    value = holding.quantity * last
    return Measure(value=value, base=cost, pnl=value - cost, entered=False)


def book(
    holdings: Sequence[Holding], *, currency: str, rates: dict[str, float], today: dt.date
) -> PerformanceBook:
    """Holdings priced in `rates` (TRY per unit of their currency), summed in `currency`. Pure."""
    to_book = rates[currency]
    periods: list[PeriodPnl] = []
    for period in PnlPeriod:
        value = base = pnl = 0.0
        count = entered = 0
        starts: list[dt.date] = []
        for h in holdings:
            if period is PnlPeriod.TOTAL:
                m = total_measure(h)
            else:
                since = period_start(h, period, today)
                if since is None:
                    continue
                starts.append(since)
                m = measure(h, since)
            if m is None:
                continue
            k = rates[h.currency] / to_book
            value, base, pnl = value + m.value * k, base + m.base * k, pnl + m.pnl * k
            count += 1
            entered += int(m.entered)
        periods.append(
            PeriodPnl(
                period=period,
                since=None if period is PnlPeriod.TOTAL else (max(starts) if starts else None),
                value=round(value, MONEY_DECIMALS),
                base=round(base, MONEY_DECIMALS),
                pnl=round(pnl, MONEY_DECIMALS),
                pnl_ratio=round(pnl / base, RATIO_DECIMALS) if base > 0 else None,
                positions=count,
                entered=entered,
            )
        )
    return PerformanceBook(
        currency=currency,
        converted=len({h.currency for h in holdings} | {currency}) > 1,
        periods=periods,
    )


def books(holdings: Sequence[Holding], fx: FxRate | None, today: dt.date) -> list[PerformanceBook]:
    """TRY and USD at one rate when it is known, else one book per currency. Pure."""
    present = sorted({h.currency for h in holdings})
    if fx is not None:
        rates = {"TRY": 1.0, "USD": fx.rate}
        return [book(holdings, currency=c, rates=rates, today=today) for c in CONVERTIBLE]
    return [
        book([h for h in holdings if h.currency == c], currency=c, rates={c: 1.0}, today=today)
        for c in present
    ]


def flows_of(rows: Sequence[PortfolioTransactionRow]) -> tuple[Flow, ...]:
    return tuple(
        Flow(on=r.executed_on, kind=r.kind, quantity=r.quantity or 0.0, amount=r.amount)
        for r in rows
    )


class PerformanceService:
    def __init__(
        self,
        positions: PortfolioRepository,
        ledger: TransactionRepository,
        *,
        prices: PriceService,
        fx: FxService,
        clock: Callable[[], datetime],
    ) -> None:
        self._positions = positions
        self._ledger = ledger
        self._prices = prices
        self._fx = fx
        self._clock = clock

    async def get(self, device_id: str) -> PortfolioPerformance:
        rows, log = await asyncio.gather(
            self._positions.list_positions(device_id), self._ledger.list(device_id)
        )
        by_symbol: dict[str, list[PortfolioTransactionRow]] = {}
        for t in log:
            by_symbol.setdefault(t.symbol, []).append(t)
        fx = await self._fx.usd_try() if rows else None
        loaded = await self._load(rows, by_symbol)
        holdings = [h for h in loaded if h is not None]
        priced = [h for h in holdings if not h.closes.empty]
        usable = [
            h for h in priced if h.currency in CONVERTIBLE or (fx is None and h.currency != UNKNOWN)
        ]
        return PortfolioPerformance(
            books=books(usable, fx, self._prices.today()) if usable else [],
            fx=fx,
            unpriced=len(rows) - len(priced),
            unconverted=len(priced) - len(usable),
            as_of=self._clock(),
            disclaimer=get_disclaimer(),
        )

    async def _load(
        self,
        rows: Sequence[PortfolioPositionRow],
        log: dict[str, list[PortfolioTransactionRow]],
    ) -> list[Holding | None]:
        sem = asyncio.Semaphore(CONCURRENCY)
        deadline = asyncio.get_running_loop().time() + BUDGET_SECONDS

        async def one(row: PortfolioPositionRow) -> Holding | None:
            try:
                async with asyncio.timeout_at(deadline), sem:
                    frame = await self._prices.get_recent(parse_symbol(row.symbol))
            except (TimeoutError, AppError):
                return None
            close = frame.bars["close"].dropna()
            closes = pd.Series(close.to_numpy(), index=[ts.date() for ts in close.index])
            return Holding(
                symbol=row.symbol,
                currency=frame.currency or UNKNOWN,
                quantity=row.quantity,
                average_cost=row.average_cost,
                closes=closes,
                flows=flows_of(log.get(row.symbol, [])),
            )

        return list(await asyncio.gather(*(one(r) for r in rows)))
