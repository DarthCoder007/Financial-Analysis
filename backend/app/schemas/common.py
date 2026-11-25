"""Shared schema primitives and the error envelope."""

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict, Field


class StrictModel(BaseModel):
    """Base for every API model: unknown fields are rejected (strict contract)."""

    model_config = ConfigDict(extra="forbid", frozen=True)


def _plausible(value: datetime) -> datetime:
    # Conversion to UTC overflows at the ends of the calendar.
    if not 1970 <= value.year <= 2100:
        raise ValueError("date out of range")
    return value


# Client-supplied instants: an explicit offset is required, absurd dates are rejected (422).
Instant = Annotated[AwareDatetime, AfterValidator(_plausible)]


class Interval(StrEnum):
    M5 = "5m"  # range=1d only
    M15 = "15m"  # range=1d only
    H1 = "1h"
    D1 = "1d"
    W1 = "1wk"


class Range(StrEnum):
    D1 = "1d"  # last trading day, intraday bars
    W1 = "1wk"
    M1 = "1mo"
    M3 = "3mo"
    M6 = "6mo"
    Y1 = "1y"
    Y5 = "5y"


class Market(StrEnum):
    BIST = "BIST"
    NASDAQ = "NASDAQ"
    NYSE = "NYSE"
    TEFAS = "TEFAS"


class TechnicalStatus(StrEnum):
    """Describes the current chart; it is not a forecast."""

    UPTREND = "uptrend"
    DOWNTREND = "downtrend"
    SIDEWAYS = "sideways"
    OVERBOUGHT = "overbought"
    OVERSOLD = "oversold"


class Trend(StrEnum):
    """Direction of past prices (moving averages or fund returns); it is not a forecast."""

    BULLISH = "bullish"
    SIDEWAYS = "sideways"
    BEARISH = "bearish"


class AssetType(StrEnum):
    STOCK = "stock"
    FUND = "fund"
    ETF = "etf"
    INDEX = "index"
    FX = "fx"


class ErrorBody(StrictModel):
    code: str = Field(examples=["SYMBOL_NOT_FOUND"])
    message: str
    details: dict[str, Any] | None = None
    request_id: str | None = None


class ErrorResponse(StrictModel):
    error: ErrorBody


class DataProvenance(StrictModel):
    """Source transparency block attached to every data response."""

    source: str = Field(description="Provider that served the data, e.g. 'yfinance'.")
    provider_source: str | None = Field(
        default=None,
        description="Display name of the provider; null in reports stored before it existed.",
        examples=["Twelve Data"],
    )
    is_realtime: bool = Field(
        default=False,
        description=(
            "True when a real-time feed served the data during the trading session "
            "(as of `fetched_at`)."
        ),
    )
    delayed_minutes: int | None = Field(
        description="Known delay of the data feed in minutes; null when unknown."
    )
    adjusted: bool = Field(description="True when prices are split/dividend adjusted.")
    price_kind: Literal["ohlcv", "nav"] = Field(
        description=(
            "'ohlcv': exchange bars. 'nav': one fund unit price per day — daily bars have "
            "open=high=low=close and no volume, so range-based indicators (ATR) measure "
            "close-to-close moves."
        )
    )
    data_as_of: datetime | None = Field(description="Timestamp of the latest bar (UTC).")
    fetched_at: datetime = Field(description="When the backend retrieved the data (UTC).")
