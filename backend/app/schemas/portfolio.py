import datetime as dt
from datetime import datetime
from typing import Literal

from pydantic import Field

from app.schemas.common import Instant, Market, StrictModel
from app.schemas.radar import RadarBrief
from app.schemas.watchlist import WatchlistQuote


class PositionInput(StrictModel):
    quantity: float = Field(gt=0, le=1e12, allow_inf_nan=False, examples=[120])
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
