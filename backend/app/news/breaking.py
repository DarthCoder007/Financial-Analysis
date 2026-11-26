"""Weighty developments of the last 24 hours about the assets one owner follows or holds.

Read-only and deterministic: the scheduler collects the news and disclosures of followed assets
(`refresh_tracked`) and scores them (`news_sentiment`); this module only picks what crosses the
line. RSS feeds publish no importance of their own, so for news "high" means financially material,
about this company alone and a strong score.
"""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from app.core.disclaimer import get_disclaimer
from app.db.models import NewsItemRow
from app.news.flow import MAX_MENTIONS, MAX_MENTIONS_KAP
from app.news.repository import NewsRepository
from app.portfolio.repository import PortfolioRepository
from app.schemas.news import BreakingItem, BreakingNews, BreakingReason, SentimentLabel
from app.watchlist import WatchlistRepository

WINDOW = timedelta(hours=24)
MAX_ITEMS = 5
MAX_PER_ASSET = 2
STRONG_SCORE = 0.5  # the radar's catalyst rule uses the same line (§5.3)
MIN_CONFIDENCE = 0.6


@dataclass(frozen=True, slots=True)
class Evidence:
    kind: str
    importance: str
    material: bool | None
    score: float | None
    confidence: float | None
    mentions: int


def reason_for(e: Evidence) -> BreakingReason | None:
    """Why an item is breaking for an asset, None when it is not. Pure."""
    if e.material is not True or e.score is None:
        return None  # unscored or noise: without the model the weight is unknown
    if e.kind == "kap_disclosure":
        return "critical_kap" if e.importance == "high" and e.mentions <= MAX_MENTIONS_KAP else None
    if e.kind == "news" and e.mentions <= MAX_MENTIONS:
        strong = abs(e.score) >= STRONG_SCORE and (e.confidence or 0.0) >= MIN_CONFIDENCE
        return "strong_news" if strong else None
    return None


def _direction(row: NewsItemRow) -> SentimentLabel:
    match row.sentiment_label:
        case "bullish":
            return "bullish"
        case "bearish":
            return "bearish"
        case _:
            return "neutral"


class BreakingService:
    def __init__(
        self,
        *,
        watchlist: WatchlistRepository,
        portfolio: PortfolioRepository,
        news: NewsRepository,
        clock: Callable[[], datetime],
    ) -> None:
        self._watchlist = watchlist
        self._portfolio = portfolio
        self._news = news
        self._clock = clock

    async def page(self, owner: str) -> BreakingNews:
        watched_rows, held_rows = await asyncio.gather(
            self._watchlist.list_items(owner), self._portfolio.list_positions(owner)
        )
        watched = {r.symbol for r in watched_rows}
        held = {r.symbol for r in held_rows}
        items = await self._items(watched, held) if watched | held else []
        return BreakingNews(
            items=items,
            window_hours=int(WINDOW.total_seconds() // 3600),
            disclaimer=get_disclaimer(),
        )

    async def _items(self, watched: set[str], held: set[str]) -> list[BreakingItem]:
        since = self._clock() - WINDOW
        rows = await self._news.material_items(sorted(watched | held), since=since)
        mentions = await self._news.mention_counts([r.id for _, r in rows])
        picked: list[tuple[str, NewsItemRow, BreakingReason]] = []
        per_asset: dict[str, int] = {}
        for symbol, row in rows:  # newest first
            reason = reason_for(
                Evidence(
                    kind=row.kind,
                    importance=row.importance,
                    material=row.sentiment_material,
                    score=row.sentiment_score,
                    confidence=row.sentiment_confidence,
                    mentions=mentions.get(row.id, 1),
                )
            )
            if reason is None or per_asset.get(symbol, 0) >= MAX_PER_ASSET:
                continue
            per_asset[symbol] = per_asset.get(symbol, 0) + 1
            picked.append((symbol, row, reason))
            if len(picked) >= MAX_ITEMS:
                break
        details = await self._news.details([r.id for _, r, k in picked if k == "critical_kap"])
        out = []
        for symbol, row, reason in picked:
            detail = details.get(row.id)
            impact = detail.impact_summary if detail else None
            out.append(
                BreakingItem(
                    id=f"{row.id}-{symbol}",
                    news_id=row.id,
                    symbol=symbol,
                    kind="kap_disclosure" if row.kind == "kap_disclosure" else "news",
                    reason=reason,
                    title=row.title,
                    summary=impact or row.sentiment_reason,
                    url=row.url,
                    source_name=row.source_name,
                    published_at=row.published_at,
                    direction=_direction(row),
                    in_watchlist=symbol in watched,
                    in_portfolio=symbol in held,
                )
            )
        return out
