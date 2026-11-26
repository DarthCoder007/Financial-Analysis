from datetime import datetime
from typing import Literal

from pydantic import Field

from app.schemas.common import StrictModel

Ratio = Literal["pe", "pb"]


class Fundamentals(StrictModel):
    """Key figures of a company as published by the source; null when it does not publish one."""

    symbol: str = Field(examples=["BIST:THYAO"])
    currency: str = Field(description="Currency of `price` and `market_cap`.", examples=["TRY"])
    price: float | None = Field(description="Closing price the figures are based on.")
    market_cap: float | None = Field(description="Market value (not in millions).")
    pe: float | None = Field(description="Price / earnings, trailing 12 months.")
    pb: float | None = Field(description="Price / book value.")
    not_meaningful: list[Ratio] = Field(
        description="Ratios the source marks as not meaningful (loss, or above 40): value is null."
    )
    period: str | None = Field(
        description="Last financial period in the ratios (YYYY-MM).", examples=["2026-09"]
    )
    sector: str | None = Field(
        default=None,
        description="Sector as the source publishes it, in Turkish; null when it has none.",
        examples=["Bankacılık"],
    )
    source: str = Field(examples=["İş Yatırım"])
    fetched_at: datetime
    disclaimer: str = Field(min_length=1)
