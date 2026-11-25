from typing import Literal

from pydantic import AwareDatetime, Field

from app.schemas.common import StrictModel, Trend

RateCode = Literal["USDTRY", "EURTRY", "GBPTRY", "CHFTRY", "XAUUSD", "GRAMTRY", "SILVERTRY"]


class FxRateItem(StrictModel):
    code: RateCode
    label: str = Field(examples=["USD/TRY"])
    name: str = Field(examples=["ABD Doları"])
    kind: Literal["currency", "metal"]
    unit: str = Field(description="What one price buys.", examples=["1 USD", "1 gram"])
    value: float = Field(gt=0)
    currency: Literal["TRY", "USD"]
    decimals: int = Field(ge=0, le=6, description="Decimals to show.")
    change_1d: float | None = Field(
        description="Ratio since the close before it; null when that close is unknown."
    )
    trend: Trend | None = Field(
        description="Direction of past prices, not a forecast; null without enough history."
    )
    summary: str = Field(description="One plain sentence about past prices.")
    as_of: AwareDatetime
    source: str = Field(examples=["Yahoo Finance"])


class FxRates(StrictModel):
    items: list[FxRateItem]
    unavailable: list[RateCode] = Field(description="Rates no source could deliver.")
    fetched_at: AwareDatetime
    note: str = Field(description="Where the metal prices come from.")
    disclaimer: str
