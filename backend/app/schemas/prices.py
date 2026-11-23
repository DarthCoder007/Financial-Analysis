import datetime as dt
from datetime import datetime
from typing import Literal

from pydantic import Field, model_validator

from app.schemas.common import DataProvenance, Interval, Market, Range, StrictModel


class PriceBar(StrictModel):
    """One OHLCV bar. Daily/weekly bars use the exchange-local session date at 00:00Z."""

    t: datetime
    o: float
    h: float
    l: float  # noqa: E741 - compact wire format agreed in the API contract
    c: float
    v: int | None = Field(description="Volume; null when the source has none (e.g. funds/FX).")


class LevelDistance(StrictModel):
    price: float
    distance: float = Field(description="price / last_price - 1 (negative below the price).")


class IntradayContext(StrictModel):
    """Reference figures of the last trading day. They describe it; they are not a forecast."""

    session_date: dt.date = Field(description="Exchange-local date of the bars.")
    session_open: bool = Field(description="The session was in progress when it was fetched.")
    last_price: float = Field(
        description="Last bar; after the session the official close (closing auction included)."
    )
    previous_close: float | None = Field(description="Close of the session before.")
    change: float | None = Field(description="last_price / previous_close - 1")
    intraday_vwap: float | None = Field(
        description="Volume-weighted average price of the session; null without volume data."
    )
    day_high: float
    day_low: float
    momentum: Literal["positive", "negative", "neutral"] = Field(
        description="Move of the last hour and position to the VWAP, both beyond the usual noise "
        "(a share of the daily ATR) in the same direction; otherwise neutral."
    )
    support: LevelDistance | None = Field(description="Nearest daily level below the price.")
    resistance: LevelDistance | None = Field(description="Nearest daily level above the price.")


class PriceSeries(StrictModel):
    symbol: str = Field(examples=["BIST:THYAO"])
    market: Market
    provider_symbol: str = Field(examples=["THYAO.IS"])
    name: str | None = Field(default=None, examples=["Turk Hava Yollari Anonim Ortakligi"])
    currency: str | None = Field(examples=["TRY"])
    exchange_timezone: str | None = Field(examples=["Europe/Istanbul"])
    interval: Interval
    range: Range
    provenance: DataProvenance
    bars: list[PriceBar]
    intraday: IntradayContext | None = Field(
        default=None, description="Range 1d only; null for every other range."
    )
    disclaimer: str = Field(min_length=1)

    @model_validator(mode="after")
    def _check_intraday(self) -> "PriceSeries":
        if (self.intraday is not None) != (self.range is Range.D1):
            raise ValueError("intraday belongs to range 1d")
        return self
