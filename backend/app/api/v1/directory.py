from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import DirectoryServiceDep, RatesServiceDep
from app.api.v1.responses import DATA_ERRORS
from app.schemas.directory import (
    DirectoryCategory,
    DirectoryMarket,
    DirectoryPage,
    TrendFilter,
)
from app.schemas.fx import FxRates

router = APIRouter(tags=["directory"])


@router.get(
    "/assets/directory",
    response_model=DirectoryPage,
    summary="Paged market directory with prices, direction and one plain sentence",
    description=(
        "Categories: stocks (BIST and US), funds (TEFAS), leveraged (US products), fx (rates and "
        "metals). `market` only applies to stocks and leveraged. `trend` filters by the direction "
        "of past prices; right after a start it only finds what was already loaded, see "
        "`coverage`. Prices come from batches and caches; no language model is called."
    ),
    responses=DATA_ERRORS,
)
async def list_directory(
    service: DirectoryServiceDep,
    category: DirectoryCategory,
    market: DirectoryMarket | None = None,
    trend: TrendFilter = "all",
    q: Annotated[str, Query(max_length=64, examples=["türk hava"])] = "",
    page: Annotated[int, Query(ge=1, le=1000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=50)] = 25,
) -> DirectoryPage:
    return await service.page(
        category, market=market, trend=trend, q=q, page=page, page_size=page_size
    )


@router.get(
    "/fx/rates",
    response_model=FxRates,
    summary="Exchange rates and precious metals with their daily change",
    description=(
        "Yahoo Finance, with the central bank's daily rates as a fallback for currencies. Gram "
        "prices are computed from the ounce and USD/TRY."
    ),
    responses=DATA_ERRORS,
)
async def list_rates(service: RatesServiceDep) -> FxRates:
    return await service.get()
