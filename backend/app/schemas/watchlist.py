from datetime import datetime
from typing import Literal

from pydantic import Field

from app.schemas.common import Instant, Market, StrictModel, TechnicalStatus


class WatchlistAdd(StrictModel):
    symbol: str = Field(max_length=32, examples=["BIST:THYAO", "NASDAQ:AAPL", "TEFAS:AFT"])


class WatchlistQuote(StrictModel):
    last_price: float
    change_1d: float | None = Field(description="Ratio vs the previous bar (0.0123 = +1.23%).")
    currency: str
    data_as_of: datetime


class WatchlistAnalysisBrief(StrictModel):
    """Latest stored short-horizon analysis, if still valid (never computed here)."""

    dominant_scenario: Literal["bullish", "base", "bearish"]
    probability: float
    confidence: Literal["low", "medium", "high"]
    generated_at: datetime


class WatchlistKapAlert(StrictModel):
    """Newest unseen KAP disclosure with high importance and financial impact."""

    id: str = Field(description="NewsItem.id")
    title: str
    url: str
    published_at: datetime
    count: int = Field(ge=1, description="Unseen disclosures of this symbol.")
    scored_until: datetime = Field(description="Send back to /kap-seen to clear this alert.")


class KapSeen(StrictModel):
    scored_until: Instant = Field(description="`new_kap.scored_until` that was displayed.")


class WatchlistEntry(StrictModel):
    symbol: str
    market: Market
    name: str | None
    added_at: datetime
    quote: WatchlistQuote | None
    quote_error: str | None = Field(description="Error code when the quote could not be loaded.")
    technical_status: TechnicalStatus | None = Field(
        description="Current daily chart in one word (not a forecast); null without recent data."
    )
    analysis: WatchlistAnalysisBrief | None
    new_kap: WatchlistKapAlert | None = Field(description="Set until the device marks it seen.")


class Watchlist(StrictModel):
    items: list[WatchlistEntry] = Field(description="Most recently added first.")
    max_items: int
    disclaimer: str = Field(min_length=1)
