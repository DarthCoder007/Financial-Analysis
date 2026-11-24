from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import Field

from app.schemas.common import StrictModel


class NewsMarket(StrEnum):
    BIST = "BIST"  # Türkiye: Turkish outlets + KAP
    US = "US"  # US markets outlets and per-ticker feeds
    ALL = "ALL"


class NewsKindFilter(StrEnum):
    NEWS = "news"
    KAP_DISCLOSURE = "kap_disclosure"


SentimentLabel = Literal["bullish", "neutral", "bearish"]
CatalystType = Literal[
    "yeni_is_iliskisi",
    "temettu",
    "bedelsiz_sermaye",
    "bilanco",
    "geri_alim",
    "ortaklik_pay",
    "dava_ceza",
    "diger",
]


class NewsSentiment(StrictModel):
    label: SentimentLabel = Field(description="Expected direction for the tagged company.")
    score: float = Field(ge=-1, le=1)
    confidence: float = Field(ge=0, le=1)
    is_financially_material: bool = Field(
        description="False for noise (e.g. match results of listed clubs); excluded from scoring."
    )
    reason: str | None = Field(description="One-sentence explanation (Turkish).")
    model: str = Field(examples=["claude-haiku-5-5", "rules.v1"])


class NewsStory(StrictModel):
    """News and disclosures about the same event."""

    id: str = Field(description="NewsItem.id of the leading item (a disclosure if there is one).")
    title: str
    item_count: int = Field(ge=1)
    direction: SentimentLabel
    started_at: datetime
    updated_at: datetime


class NewsFlowInfo(StrictModel):
    """Financially material news of the last hours about one asset, grouped into stories.
    Describes what was published; it is not part of any score and not a forecast."""

    window_hours: int = Field(examples=[72])
    item_count: int = Field(ge=1)
    story_count: int = Field(ge=1, description="Copies and follow-ups of a story count once.")
    news_momentum: float = Field(
        ge=-1,
        le=1,
        description="Weighted direction of the stories, shrunk and scaled by `streak_days` / 3.",
    )
    direction: SentimentLabel
    streak_days: int = Field(
        ge=0, le=3, description="Consecutive days with new stories of this direction."
    )
    stories: list[NewsStory] = Field(max_length=3, description="Weightiest first.")


class NewsItem(StrictModel):
    id: str = Field(examples=["kap-1695191", "news-3f2a9c0d1e2b4a5c6d7e8f90"])
    kind: Literal["news", "kap_disclosure", "press_release", "macro"]
    title: str
    summary: str | None
    url: str
    source: str = Field(
        description="Stable source key, e.g. 'kap', 'bloomberght', 'yahoo_finance'."
    )
    source_name: str = Field(examples=["KAP", "Bloomberg HT"])
    region: Literal["TR", "US", "GLOBAL"]
    language: str = Field(examples=["tr", "en"])
    category: str | None = Field(description="KAP subject or the feed's category, when present.")
    published_at: datetime
    symbols: list[str] = Field(
        description="Canonical symbols, strongest evidence first (source > ticker > name > alias)."
    )
    importance: Literal["low", "medium", "high"]
    sentiment: NewsSentiment | None = Field(
        description="Per-item sentiment; null until the item has been scored."
    )


class NewsPage(StrictModel):
    items: list[NewsItem]
    next_cursor: str | None = Field(description="Opaque keyset cursor for the next page.")
    disclaimer: str = Field(min_length=1)
