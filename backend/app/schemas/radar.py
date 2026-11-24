from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import Field

from app.schemas.common import Market, StrictModel
from app.schemas.news import CatalystType, NewsFlowInfo, SentimentLabel


class RadarSetup(StrEnum):
    TECHNICAL_NEWS = "technical_news"  # technical score and fresh material news agree
    TECHNICAL = "technical"  # breakout, crossover or reversal on the daily chart
    CATALYST = "catalyst"  # important KAP disclosure or strongly scored news


class RadarTrigger(StrEnum):
    TECHNICAL_STRENGTH = "technical_strength"
    RSI_REVERSAL = "rsi_reversal"
    MACD_CROSS = "macd_cross"
    BOLLINGER_BREAK = "bollinger_break"
    SMA_CROSS = "sma_cross"
    KAP = "kap"
    NEWS = "news"


class RadarPriority(StrEnum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


RadarDirection = Literal["bullish", "bearish", "neutral"]


class RadarCatalyst(StrictModel):
    """News item behind a signal, as scored when the signal was last updated."""

    id: str = Field(description="NewsItem.id")
    kind: Literal["news", "kap_disclosure", "press_release", "macro"]
    title: str
    url: str
    source_name: str
    published_at: datetime
    label: SentimentLabel
    score: float = Field(ge=-1, le=1)
    catalyst_type: CatalystType | None = Field(
        default=None, description="KAP disclosures only; null before their text was read."
    )
    impact_summary: str | None = Field(
        default=None, description="One Turkish sentence from the disclosure's text."
    )


class RadarKapImpact(StrictModel):
    """What an important KAP disclosure of the asset says."""

    id: str = Field(description="NewsItem.id")
    url: str
    published_at: datetime
    catalyst_type: CatalystType
    impact_summary: str = Field(
        min_length=1, description="One Turkish sentence from the disclosure's text."
    )


class RadarSignal(StrictModel):
    """Rules that match right now. Describes the current state; it is not a forecast."""

    id: int
    symbol: str
    market: Market
    name: str | None
    direction: RadarDirection = Field(
        description="'neutral': an important disclosure without a clear direction."
    )
    priority: RadarPriority
    setups: list[RadarSetup] = Field(min_length=1)
    triggers: list[RadarTrigger] = Field(min_length=1)
    technical_score: float | None = Field(ge=-1, le=1)
    summary: str = Field(min_length=1, description="Why it is on the radar: two Turkish sentences.")
    mode: Literal["llm", "template"]
    catalysts: list[RadarCatalyst] = Field(description="Strongest first; empty without news.")
    kap_impact: RadarKapImpact | None = Field(
        default=None,
        description="Disclosure behind the signal, or the newest one of the asset (last two weeks "
        "by default); not necessarily the reason for the signal.",
    )
    news_flow: NewsFlowInfo | None = Field(
        default=None, description="Null without financially material news in the last 72 hours."
    )
    detected_at: datetime
    alert_at: datetime = Field(description="Detection, or when the priority last rose.")
    data_as_of: datetime | None = Field(description="Last price bar used by the technical rules.")
    in_watchlist: bool
    in_portfolio: bool


class RadarPage(StrictModel):
    items: list[RadarSignal] = Field(description="Highest priority first, then newest.")
    scanned_at: datetime | None = Field(description="Last scan; null before the first one.")
    universe_size: int = Field(description="Assets covered by the last scan.")
    disclaimer: str = Field(min_length=1)


class RadarBrief(StrictModel):
    """Signal shown as a badge on a portfolio position."""

    id: int
    direction: RadarDirection
    priority: RadarPriority
    triggers: list[RadarTrigger]
    alert_at: datetime
