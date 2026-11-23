from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import NewsServiceDep, SymbolDep
from app.api.v1.responses import DATA_ERRORS
from app.schemas.common import Instant
from app.schemas.news import NewsKindFilter, NewsMarket, NewsPage

router = APIRouter(tags=["news"])

Limit = Annotated[int, Query(ge=1, le=100)]
Cursor = Annotated[
    str | None, Query(max_length=200, description="next_cursor of the previous page")
]
Since = Annotated[Instant | None, Query(description="Only items published at/after (ISO-8601)")]


@router.get(
    "/assets/{symbol}/news",
    response_model=NewsPage,
    summary="News and KAP disclosures for one symbol (newest first)",
    responses=DATA_ERRORS,
)
async def asset_news(
    symbol: SymbolDep,
    service: NewsServiceDep,
    limit: Limit = 20,
    cursor: Cursor = None,
    since: Since = None,
) -> NewsPage:
    return await service.symbol_news(symbol, limit=limit, cursor=cursor, since=since)


@router.get(
    "/news/feed",
    response_model=NewsPage,
    summary="Market news feed (newest first)",
    responses=DATA_ERRORS,
)
async def news_feed(
    service: NewsServiceDep,
    market: NewsMarket = NewsMarket.ALL,
    kind: Annotated[list[NewsKindFilter] | None, Query()] = None,
    limit: Limit = 30,
    cursor: Cursor = None,
    since: Since = None,
) -> NewsPage:
    kinds = tuple(k.value for k in kind or ())
    return await service.feed(market=market, kinds=kinds, limit=limit, cursor=cursor, since=since)
