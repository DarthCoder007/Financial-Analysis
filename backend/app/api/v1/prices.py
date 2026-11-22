from fastapi import APIRouter

from app.api.deps import PriceServiceDep, SymbolDep
from app.api.v1.responses import DATA_ERRORS
from app.schemas.common import Interval, Range
from app.schemas.prices import PriceSeries

router = APIRouter(prefix="/assets", tags=["market-data"])


@router.get(
    "/{symbol}/prices",
    response_model=PriceSeries,
    summary="OHLCV price series",
    responses=DATA_ERRORS,
)
async def get_prices(
    symbol: SymbolDep,
    service: PriceServiceDep,
    interval: Interval = Interval.D1,
    range: Range = Range.M6,  # public query name from the API contract
) -> PriceSeries:
    return await service.get_series(symbol, interval, range)
