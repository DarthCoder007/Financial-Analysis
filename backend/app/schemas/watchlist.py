from datetime import datetime
from typing import Literal

from pydantic import Field

from app.schemas.common import Market, StrictModel


class WatchlistAdd(StrictModel):
    symbol: str = Field(max_length=32, examples=["BIST:THYAO", "NASDAQ:AAPL", "TEFAS:AFT"])


class WatchlistQuote(StrictModel):
    last_price: float
    change_1d: float | None = Field(description="Ratio vs the previous bar (0.0123 = +1.23%).")
    currency: str
    data_as_of: datetime


class WatchlistAnalysisBrief(StrictModel):
    """Latest cached short-horizon analysis, if one was generated recently (never computed here)."""

    dominant_scenario: Literal["bullish", "base", "bearish"]
    probability: float
    confidence: Literal["low", "medium", "high"]
    generated_at: datetime


class WatchlistEntry(StrictModel):
    symbol: str
    market: Market
    name: str | None
    added_at: datetime
    quote: WatchlistQuote | None
    quote_error: str | None = Field(description="Error code when the quote could not be loaded.")
    analysis: WatchlistAnalysisBrief | None


class Watchlist(StrictModel):
    items: list[WatchlistEntry] = Field(description="Most recently added first.")
    max_items: int
