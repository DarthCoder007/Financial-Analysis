from datetime import datetime
from typing import Literal

from pydantic import Field, model_validator

from app.schemas.common import Market, StrictModel

PriceAlertKind = Literal["price_above", "price_below", "rsi_above", "rsi_below"]
RSI_MIN, RSI_MAX = 1.0, 99.0


class PriceAlertInput(StrictModel):
    symbol: str = Field(min_length=3, max_length=32, examples=["BIST:THYAO"])
    kind: PriceAlertKind
    threshold: float = Field(
        gt=0,
        le=1e9,
        allow_inf_nan=False,
        description="Price in the currency of the asset, or RSI(14) of the daily bars (1-99).",
        examples=[320],
    )

    @model_validator(mode="after")
    def _rsi_scale(self) -> "PriceAlertInput":
        if self.kind.startswith("rsi") and not RSI_MIN <= self.threshold <= RSI_MAX:
            raise ValueError("an RSI threshold must be between 1 and 99")
        return self


class PriceAlert(StrictModel):
    """Set by the user, checked on (possibly delayed) prices, reported once."""

    id: int
    symbol: str
    market: Market
    kind: PriceAlertKind
    threshold: float
    currency: str
    created_at: datetime
    triggered_at: datetime | None = Field(description="Null while the alert is waiting.")
    triggered_value: float | None = Field(description="Price or RSI that met the condition.")
    data_as_of: datetime | None = Field(description="Bar of `triggered_value`.")


class PriceAlertList(StrictModel):
    items: list[PriceAlert] = Field(description="Waiting first, then triggered; newest first.")
    max_items: int = Field(description="Alerts that can wait at the same time.")
    disclaimer: str = Field(min_length=1)
