"""Collector output types (pre-persistence). Pure data, no I/O."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

NewsKind = Literal["news", "kap_disclosure", "press_release", "macro"]
Importance = Literal["low", "medium", "high"]
Region = Literal["TR", "US", "GLOBAL"]
MatchType = Literal["source", "ticker", "name", "alias"]

IMPORTANCE_RANK: dict[Importance, int] = {"low": 0, "medium": 1, "high": 2}


@dataclass(slots=True)
class RawNewsItem:
    """A normalized item as produced by a collector, before dedup and storage."""

    kind: NewsKind
    source: str  # stable source key, e.g. "kap", "bloomberght"
    source_name: str  # display name, e.g. "KAP", "Bloomberg HT"
    region: Region
    language: str
    title: str
    url: str
    published_at: datetime  # aware UTC
    fetched_at: datetime  # aware UTC
    summary: str | None = None
    category: str | None = None
    external_id: str | None = None
    importance: Importance = "low"
    symbols: dict[str, MatchType] = field(default_factory=dict)  # canonical symbol -> how matched
    tickers: tuple[str, ...] = ()  # tickers the feed itself names (upper case, no exchange)

    def add_symbol(self, symbol: str, match: MatchType) -> None:
        # "source" is the strongest evidence; never downgrade it.
        if self.symbols.get(symbol) != "source":
            self.symbols[symbol] = match


@dataclass(frozen=True, slots=True)
class CollectResult:
    source: str
    items: list[RawNewsItem]
    error: str | None = None
