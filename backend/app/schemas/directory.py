from typing import Literal

from pydantic import AwareDatetime, Field

from app.schemas.common import AssetType, StrictModel, Trend

DirectoryCategory = Literal["stocks", "funds", "leveraged", "fx"]
DirectoryMarket = Literal["bist", "us"]
TrendFilter = Literal["all", "bullish", "sideways", "bearish"]
DirectoryState = Literal["ready", "pending", "unavailable"]


class LeverageInfo(StrictModel):
    factor: float = Field(gt=1, examples=[3])
    side: Literal["long", "short"]
    label: str = Field(examples=["3x Long"])
    description: str = Field(description="What the product aims at, in plain words.")


class DirectoryItem(StrictModel):
    symbol: str = Field(examples=["BIST:THYAO"])
    market: Literal["BIST", "NASDAQ", "NYSE", "TEFAS", "FX"]
    code: str = Field(examples=["THYAO"])
    name: str
    asset_type: AssetType
    price: float | None
    currency: str | None
    change_1d: float | None = Field(description="Ratio since the previous close.")
    volume: int | None
    data_as_of: AwareDatetime | None = Field(
        description="Time of the price; null for funds (one price per working day)."
    )
    trend: Trend | None = Field(
        description="Direction of past prices, not a forecast; null without enough history."
    )
    summary: str = Field(description="One plain sentence, written by code from the numbers.")
    leverage: LeverageInfo | None
    detail_available: bool = Field(description="False: there is no asset screen (rates, metals).")
    state: DirectoryState = Field(
        description="pending: the price is being loaded, ask again in a few seconds."
    )


class DirectoryNotice(StrictModel):
    kind: Literal["risk", "info"]
    title: str
    text: str


class DirectoryCoverage(StrictModel):
    """How many of the listed assets have been looked at: a trend filter only finds those."""

    known: int = Field(ge=0)
    total: int = Field(ge=0)


class DirectoryPage(StrictModel):
    category: DirectoryCategory
    items: list[DirectoryItem]
    page: int
    page_size: int
    total_items: int = Field(
        description="Matches so far; assets that turn out not to be traded are dropped."
    )
    has_next: bool
    coverage: DirectoryCoverage
    notices: list[DirectoryNotice]
    disclaimer: str
