from datetime import date, datetime

from pydantic import Field

from app.domain.fund_allocation import AssetKind
from app.schemas.common import Range, StrictModel


class FundShare(StrictModel):
    kind: AssetKind
    label: str = Field(examples=["Yabancı hisse"])
    weight: float = Field(
        description="Share of the fund (0.25 = 25%); negative for borrowed money (repo)."
    )


class FundProfile(StrictModel):
    """What TEFAS publishes about a fund; null when it does not publish a value."""

    symbol: str = Field(examples=["TEFAS:AFT"])
    name: str | None
    founder: str | None = Field(
        description="Founding company, taken from the beginning of the fund's title."
    )
    category: str | None = Field(examples=["Hisse Senedi Fonu"])
    risk: int | None = Field(ge=1, le=7, description="Risk value as published (1 low, 7 high).")
    investors: int | None = Field(description="Number of investors.")
    size: float | None = Field(description="Total value of the fund in `currency`.")
    currency: str = Field(examples=["TRY"])
    allocation: list[FundShare] | None = Field(
        description="Asset types, grouped, at most five, largest first; null when unknown."
    )
    source: str = Field(examples=["TEFAS"])
    fetched_at: datetime
    disclaimer: str = Field(min_length=1)


class BenchmarkPeriod(StrictModel):
    """Returns over one period as ratios (0.05 = 5%)."""

    range: Range
    price_from: date = Field(description="Dates of the fund prices that are compared.")
    price_to: date
    valued_from: date = Field(
        description=(
            "Working days those prices value the fund on (a TEFAS price is that of the previous "
            "close); USD/TRY and BIST 100 are read on these days."
        )
    )
    valued_to: date
    fund: float
    usd_try: float | None = Field(description="Change of TCMB's buying rate; null when unknown.")
    bist100: float | None = Field(
        description="Change of the BIST 100 price index (without dividends); null when unknown."
    )


class FundBenchmark(StrictModel):
    symbol: str = Field(examples=["TEFAS:AFT"])
    periods: list[BenchmarkPeriod] = Field(
        description="1mo, 3mo, 6mo and 1y; a period the fund has no prices for is left out."
    )
    sources: list[str] = Field(examples=[["TEFAS", "TCMB", "Yahoo Finance"]])
    disclaimer: str = Field(min_length=1)
