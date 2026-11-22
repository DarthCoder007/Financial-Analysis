from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import SearchServiceDep
from app.api.v1.responses import DATA_ERRORS
from app.schemas.search import AssetSearchResponse, SearchMarket

router = APIRouter(tags=["assets"])


@router.get(
    "/assets/search",
    response_model=AssetSearchResponse,
    summary="Search BIST stocks, TEFAS funds and US stocks by code or name",
    description=(
        "Turkish/diacritic-insensitive. Ranking: exact code, code prefix, brand alias, name "
        "prefix, word prefix, substring. An exact 3-character TEFAS code outside the built-in "
        "fund list is verified live against TEFAS."
    ),
    responses=DATA_ERRORS,
)
async def search_assets(
    service: SearchServiceDep,
    q: Annotated[str, Query(min_length=1, max_length=64, examples=["türk hava"])],
    market: SearchMarket = "ALL",
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> AssetSearchResponse:
    return await service.search(q, market=market, limit=limit)
