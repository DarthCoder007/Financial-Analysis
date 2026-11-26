import datetime as dt
from datetime import datetime
from enum import StrEnum
from typing import Literal, Self

from pydantic import Field, model_validator

from app.schemas.common import Instant, Market, StrictModel
from app.schemas.radar import RadarBrief
from app.schemas.watchlist import WatchlistQuote

MAX_QUANTITY = 1e12
MAX_TRANSACTIONS = 5000  # per device


class PositionInput(StrictModel):
    quantity: float = Field(gt=0, le=MAX_QUANTITY, allow_inf_nan=False, examples=[120])
    average_cost: float = Field(
        gt=0,
        le=1e9,
        allow_inf_nan=False,
        description="Per unit, in the currency of the asset.",
        examples=[310.2],
    )


class NegativeKap(StrictModel):
    """Newest unopened KAP disclosure scored as financially material and negative."""

    id: str = Field(description="NewsItem.id")
    title: str
    url: str
    published_at: datetime
    count: int = Field(ge=1, description="Unopened negative disclosures of this asset.")


class AlertsSeen(StrictModel):
    until: Instant = Field(description="`alerts_until` that was displayed.")


class PortfolioPosition(StrictModel):
    symbol: str
    market: Market
    name: str | None
    quantity: float
    average_cost: float
    currency: str
    quote: WatchlistQuote | None
    quote_error: str | None = Field(description="Error code when the quote could not be loaded.")
    cost: float = Field(description="quantity * average_cost")
    value: float | None = Field(description="quantity * last price; null without a quote.")
    pnl: float | None = Field(description="value - cost")
    pnl_ratio: float | None = Field(description="pnl / cost (0.05 = +5%).")
    new_radar: RadarBrief | None = Field(description="Unopened radar signal of this asset.")
    negative_kap: NegativeKap | None
    alerts_until: datetime | None = Field(
        description="Send back to /alerts-seen to clear both badges; null without badges."
    )
    updated_at: datetime


class PortfolioTotal(StrictModel):
    """Sum of priced positions in one currency."""

    currency: str
    positions: int = Field(ge=1)
    cost: float
    value: float
    pnl: float
    pnl_ratio: float


class FxRate(StrictModel):
    """Indicative central bank rate (forex buying), one per working day."""

    pair: Literal["USD/TRY"]
    rate: float = Field(gt=0, description="TRY for one USD.", examples=[50.4028])
    date: dt.date
    source: str = Field(examples=["TCMB"])


class Portfolio(StrictModel):
    positions: list[PortfolioPosition] = Field(description="Most recently added first.")
    totals: list[PortfolioTotal] = Field(
        description="Per currency, nothing converted; currency with the most positions first."
    )
    combined: list[PortfolioTotal] = Field(
        description=(
            "The TRY and USD totals added up at `fx`: once in TRY, once in USD. Costs use the same "
            "rate, so currency gains are not part of the profit/loss. Empty without a rate."
        )
    )
    fx: FxRate | None = Field(description="Rate behind `combined`; null when unavailable.")
    unconverted: int = Field(
        description="Priced positions in other currencies, left out of `combined`."
    )
    unpriced: int = Field(description="Positions left out of the totals (no price available).")
    max_items: int
    disclaimer: str = Field(min_length=1)


class TransactionKind(StrEnum):
    BUY = "buy"
    SELL = "sell"
    DIVIDEND = "dividend"


class TransactionInput(StrictModel):
    """Buy and sell: quantity and price. Dividend: the amount received in total."""

    symbol: str = Field(max_length=32, examples=["BIST:THYAO"])
    kind: TransactionKind
    quantity: float | None = Field(
        default=None, ge=1e-8, le=MAX_QUANTITY, allow_inf_nan=False, examples=[50]
    )
    price: float | None = Field(
        default=None,
        ge=1e-6,
        le=1e9,
        allow_inf_nan=False,
        description="Per unit, in the currency of the asset.",
        examples=[321.5],
    )
    amount: float | None = Field(
        default=None, ge=0.01, le=1e15, allow_inf_nan=False, description="Dividend received."
    )
    executed_on: dt.date | None = Field(
        default=None,
        ge=dt.date(1970, 1, 1),
        description="Default: today (Europe/Istanbul). Not in the future; buys and sells of an "
        "asset are entered in date order.",
    )

    @model_validator(mode="after")
    def _fields_of_kind(self) -> Self:
        if self.kind is TransactionKind.DIVIDEND:
            if self.amount is None or self.quantity is not None or self.price is not None:
                raise ValueError("a dividend has an amount only")
        elif self.quantity is None or self.price is None or self.amount is not None:
            raise ValueError("a buy or sell has a quantity and a price")
        return self


class Transaction(StrictModel):
    id: int
    symbol: str
    kind: TransactionKind
    executed_on: dt.date
    currency: str
    quantity: float | None = Field(description="Null for dividends.")
    price: float | None
    amount: float = Field(description="quantity * price, or the dividend received.")
    realized_pnl: float | None = Field(
        description="Sells: (price - average cost) * quantity, without fees and taxes."
    )
    realized_pnl_ratio: float | None = Field(description="price / average cost - 1")
    quantity_after: float = Field(description="Held after this entry; 0 when everything was sold.")
    average_cost_after: float | None
    removable: bool = Field(
        description="Can be undone: dividends, and the latest buy or sell of an asset while its "
        "position has not been edited since."
    )
    created_at: datetime


class TransactionTotal(StrictModel):
    currency: str
    realized_pnl: float = Field(description="Of all sells; dividends are not part of it.")
    dividends: float


class TransactionLog(StrictModel):
    symbol: str | None = Field(description="Null: all assets.")
    transactions: list[Transaction] = Field(description="Newest date first.")
    count: int = Field(ge=0, description="Entries in the log; `transactions` is cut at `limit`.")
    totals: list[TransactionTotal] = Field(description="Per currency, over the whole log.")
    disclaimer: str = Field(min_length=1)


class PnlPeriod(StrEnum):
    DAY = "day"
    WEEK = "week"
    MONTH = "month"
    TOTAL = "total"


class PeriodPnl(StrictModel):
    """Profit/loss of the open positions over one period, computed from prices and the log only."""

    period: PnlPeriod
    since: dt.date | None = Field(
        description="Close used as the start (previous close, 7 or 30 days back); null for total."
    )
    value: float = Field(description="Value now.")
    base: float = Field(
        description="Value at `since` plus buys in the period (total: cost); the ratio's base."
    )
    pnl: float = Field(
        description="value - value at `since` - buys + sells + dividends in the period."
    )
    pnl_ratio: float | None = Field(description="pnl / base; null when the base is 0.")
    positions: int = Field(ge=0, description="Positions measured.")
    entered: int = Field(
        ge=0, description="Positions bought during the period (measured from their entry)."
    )


class PerformanceBook(StrictModel):
    currency: str
    converted: bool = Field(description="True when other currencies were converted at `fx`.")
    periods: list[PeriodPnl] = Field(min_length=4, max_length=4)


class PortfolioPerformance(StrictModel):
    books: list[PerformanceBook] = Field(
        description="TRY and USD at `fx` (no currency gains); one book per currency without a rate."
    )
    fx: FxRate | None
    unpriced: int = Field(ge=0, description="Positions without a daily close, left out.")
    unconverted: int = Field(ge=0, description="Positions in other currencies, left out.")
    as_of: datetime
    disclaimer: str = Field(min_length=1)


# ── health (app/portfolio/health.py) ─────────────────────
class HealthShare(StrictModel):
    key: Literal["bist", "us", "tefas"]
    label: str = Field(examples=["BIST", "ABD", "TEFAS"])
    value: float = Field(description="In TRY.")
    weight: float = Field(ge=0, le=1)


class CurrencyExposure(StrictModel):
    """Share of the value that is in TL and in foreign currency. US stocks are USD; a fund counts
    by its published allocation (foreign equities and foreign debt are foreign currency)."""

    try_weight: float = Field(ge=0, le=1)
    foreign_weight: float = Field(ge=0, le=1)
    fund_foreign_weight: float = Field(
        ge=0, le=1, description="Part of `foreign_weight` that comes from funds' holdings."
    )
    funds_unknown: int = Field(
        ge=0, description="Funds without a published allocation: counted as TL."
    )


class Concentration(StrictModel):
    largest_symbol: str
    largest_name: str | None
    largest_weight: float = Field(ge=0, le=1)
    top3_weight: float = Field(ge=0, le=1)
    hhi: float = Field(ge=0, le=1, description="Sum of squared weights.")
    effective_positions: float = Field(description="1 / hhi: as many equal positions.")
    level: Literal["low", "moderate", "high"]


class HealthWarning(StrictModel):
    code: Literal["single_asset", "single_market", "one_currency", "few_positions"]
    symbol: str | None = None
    weight: float | None = None
    text: str


class PortfolioHealth(StrictModel):
    """Spread of the open positions, computed by code from prices; it describes, it does not
    advise (no model call)."""

    status: Literal["ready", "empty", "unavailable"]
    base_currency: Literal["TRY"] = "TRY"
    total_value: float | None = Field(description="Priced positions, in TRY.")
    positions: int
    priced: int
    unpriced: int = Field(description="Positions without a price: left out.")
    markets: list[HealthShare]
    currency: CurrencyExposure | None
    concentration: Concentration | None
    warnings: list[HealthWarning]
    summary: list[str] = Field(description="Sentences written by code, in the request language.")
    message: str | None = Field(description="Why there is nothing to show (`empty`/`unavailable`).")
    fx: FxRate | None
    generated_at: datetime
    disclaimer: str = Field(min_length=1)
