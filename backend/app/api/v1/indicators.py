from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import IndicatorServiceDep, SymbolDep
from app.api.v1.responses import DATA_ERRORS
from app.domain.indicators.spec import DEFAULT_SET
from app.schemas.common import Interval, Range
from app.schemas.indicators import IndicatorBundle

router = APIRouter(prefix="/assets", tags=["market-data"])


@router.get(
    "/{symbol}/indicators",
    response_model=IndicatorBundle,
    summary="Technical indicator series and latest snapshot",
    responses=DATA_ERRORS,
)
async def get_indicators(
    symbol: SymbolDep,
    service: IndicatorServiceDep,
    interval: Interval = Interval.D1,
    range: Range = Range.M6,  # public query name from the API contract
    indicator_set: Annotated[
        str,
        Query(
            alias="set",
            description="Comma-separated: rsiN, smaN, emaN, atrN, macd, bbands",
            max_length=200,
        ),
    ] = DEFAULT_SET,
) -> IndicatorBundle:
    return await service.get_bundle(symbol, interval, range, indicator_set)
