"""Indicator response contract.

`series` is a list of a discriminated union keyed on `kind`, so generated TypeScript types narrow
cleanly on the client (`if (s.kind === "macd") s.points[0].hist`).
"""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import Field

from app.schemas.common import DataProvenance, Interval, Market, Range, StrictModel

Placement = Literal["overlay", "pane"]


class ValuePoint(StrictModel):
    t: datetime
    value: float | None


class MacdPoint(StrictModel):
    t: datetime
    macd: float | None
    signal: float | None
    hist: float | None


class BandsPoint(StrictModel):
    t: datetime
    upper: float | None
    middle: float | None
    lower: float | None
    percent_b: float | None
    bandwidth: float | None


class LineSeries(StrictModel):
    kind: Literal["line"] = "line"
    key: str = Field(examples=["rsi14", "sma50", "ema200", "atr14"])
    indicator: Literal["rsi", "sma", "ema", "atr"]
    period: int
    placement: Placement
    points: list[ValuePoint]


class MacdParams(StrictModel):
    fast: int = 12
    slow: int = 26
    signal: int = 9


class MacdSeries(StrictModel):
    kind: Literal["macd"] = "macd"
    key: str = "macd"
    params: MacdParams
    placement: Placement = "pane"
    points: list[MacdPoint]


class BollingerParams(StrictModel):
    period: int = 20
    std: float = 2.0


class BandsSeries(StrictModel):
    kind: Literal["bands"] = "bands"
    key: str = "bbands"
    params: BollingerParams
    placement: Placement = "overlay"
    points: list[BandsPoint]


IndicatorSeries = Annotated[LineSeries | MacdSeries | BandsSeries, Field(discriminator="kind")]


class IndicatorSnapshot(StrictModel):
    """Latest values with fixed standard parameters — the input for scoring (Faz 1, adım 5)."""

    t: datetime | None
    close: float | None
    rsi14: float | None
    macd: float | None
    macd_signal: float | None
    macd_hist: float | None
    bb_upper: float | None
    bb_middle: float | None
    bb_lower: float | None
    bb_percent_b: float | None
    bb_bandwidth: float | None
    sma20: float | None
    sma50: float | None
    ema200: float | None
    atr14: float | None
    atr14_pct: float | None = Field(description="ATR14 / close, as a ratio.")
    price_vs_sma20: float | None = Field(description="close / SMA20 - 1, as a ratio.")
    price_vs_sma50: float | None = Field(description="close / SMA50 - 1, as a ratio.")
    price_vs_ema200: float | None = Field(description="close / EMA200 - 1, as a ratio.")


class IndicatorBundle(StrictModel):
    symbol: str
    market: Market
    interval: Interval
    range: Range
    warmup_bars: int = Field(
        description="Extra history bars fetched before the range so recursive indicators converge."
    )
    provenance: DataProvenance
    series: list[IndicatorSeries]
    latest: IndicatorSnapshot
