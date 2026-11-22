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


class NewsSentiment(StrictModel):
    label: Literal["positive", "neutral", "negative"]
    score: float = Field(ge=-1, le=1)
    confidence: float = Field(ge=0, le=1)
    model: str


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
        description="Filled by the sentiment stage (Faz 1 / adım 5); null until then."
    )


class NewsPage(StrictModel):
    items: list[NewsItem]
    next_cursor: str | None = Field(description="Opaque keyset cursor for the next page.")
