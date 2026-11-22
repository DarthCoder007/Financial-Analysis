from datetime import datetime

from pydantic import Field

from app.schemas.common import DataProvenance, Interval, Market, Range, StrictModel


class PriceBar(StrictModel):
    """One OHLCV bar. Daily/weekly bars use the exchange-local session date at 00:00Z."""

    t: datetime
    o: float
    h: float
    l: float  # noqa: E741 - compact wire format agreed in the API contract
    c: float
    v: int | None = Field(description="Volume; null when the source has none (e.g. funds/FX).")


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
