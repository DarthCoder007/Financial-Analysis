"""News flow of assets: the material items of the last 72 hours as stories."""

import asyncio
from collections.abc import Callable, Collection
from datetime import datetime

from app.core.language import Localized, pick
from app.db.models import NewsItemRow
from app.news.repository import NewsRepository
from app.news.stories import WINDOW, NewsFlow, StoryItem, news_flow
from app.schemas.news import NewsFlowInfo, NewsStory

# An item has one sentiment score. When news names several companies, good news for one is often
# bad news for another, so only news about a single company counts. A disclosure is filed by one
# company and may also concern a subsidiary.
MAX_MENTIONS = 1
MAX_MENTIONS_KAP = 2
SHOWN_STORIES = 3


def about_one(kind: str, mentions: int) -> bool:
    return mentions <= (MAX_MENTIONS_KAP if kind == "kap_disclosure" else MAX_MENTIONS)


def story_item(row: NewsItemRow) -> StoryItem:
    return StoryItem(
        id=row.id,
        kind=row.kind,
        title=row.title,
        detail=row.summary if row.kind == "kap_disclosure" else None,
        published_at=row.published_at,
        score=row.sentiment_score or 0.0,
        confidence=row.sentiment_confidence or 0.0,
        importance=row.importance,
        language=row.language,
    )


class NewsFlowService:
    def __init__(
        self,
        repo: NewsRepository,
        *,
        name_for: Callable[[str], str | None],
        clock: Callable[[], datetime],
    ) -> None:
        self._repo = repo
        self._name_for = name_for
        self._clock = clock

    async def flows(self, symbols: Collection[str]) -> dict[str, NewsFlow]:
        """Assets without material news are missing."""
        if not symbols:
            return {}
        now = self._clock()
        rows = await self._repo.material_items(sorted(symbols), since=now - WINDOW, until=now)
        mentions = await self._repo.mention_counts([r.id for _, r in rows])
        items: dict[str, list[StoryItem]] = {}
        for symbol, r in rows:
            if about_one(r.kind, mentions[r.id]):
                items.setdefault(symbol, []).append(story_item(r))

        def group() -> dict[str, NewsFlow]:
            return {
                symbol: news_flow(found, now=now, names=self.names(symbol))
                for symbol, found in items.items()
            }

        return await asyncio.to_thread(group)

    def names(self, symbol: str) -> tuple[str, ...]:
        """Names that stand in every title about the asset."""
        return (symbol.partition(":")[2], self._name_for(symbol) or "")


def flow_info(flow: NewsFlow | None) -> NewsFlowInfo | None:
    if flow is None or flow.momentum is None or flow.direction is None:
        return None
    return NewsFlowInfo(
        window_hours=int(WINDOW.total_seconds() // 3600),
        item_count=flow.item_count,
        story_count=flow.story_count,
        news_momentum=flow.momentum,
        direction=flow.direction,
        streak_days=flow.streak_days,
        stories=[
            NewsStory(
                id=s.lead.id,
                title=s.lead.title,
                item_count=len(s.items),
                direction=s.direction,
                started_at=s.started_at,
                updated_at=s.updated_at,
            )
            for s in flow.stories[:SHOWN_STORIES]
        ],
    )


_DIRECTION = {
    "bullish": Localized("olumlu", "positive"),
    "bearish": Localized("olumsuz", "negative"),
    "neutral": Localized("yönsüz", "without direction"),
}


def flow_line(flow: NewsFlow | None) -> str | None:
    """Fact sentence for the texts; None when there is nothing to group."""
    if flow is None or flow.item_count < 2 or flow.direction is None:
        return None
    n, direction = flow.story_count, _DIRECTION[flow.direction].get()
    text = pick(
        f"Son 72 saatte finansal açıdan önemli {flow.item_count} haber/bildirim "
        f"{'tek bir olayda' if n == 1 else f'{n} ayrı olayda'} toplandı; "
        f"olay akışı ağırlıklı {direction}",
        f"In the last 72 hours {flow.item_count} financially material news items/disclosures "
        f"formed {'a single story' if n == 1 else f'{n} separate stories'}; the story flow is "
        f"mostly {direction}",
    )
    if flow.streak_days > 1:
        days = flow.streak_days
        text += pick(
            f", {days} gün üst üste aynı yönde yeni olay var",
            f", with new stories in the same direction on {days} days in a row",
        )
    return text + "."
