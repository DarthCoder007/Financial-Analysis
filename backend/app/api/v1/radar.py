from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import AuditServiceDep, OptionalDeviceId, RadarServiceDep
from app.api.v1.responses import DATA_ERRORS
from app.domain.symbols import parse_symbol
from app.schemas.audit import RadarPerformance
from app.schemas.radar import RadarDirection, RadarPage, RadarPriority, RadarSetup
from app.schemas.search import SearchMarket

router = APIRouter(tags=["radar"])


@router.get(
    "/radar",
    response_model=RadarPage,
    summary="Assets whose radar rules match right now (highest priority first)",
    responses=DATA_ERRORS,
)
async def radar(
    service: RadarServiceDep,
    device_id: OptionalDeviceId = None,
    setup: RadarSetup | None = None,
    direction: RadarDirection | None = None,
    min_priority: RadarPriority = RadarPriority.LOW,
    market: SearchMarket = "ALL",
    symbol: Annotated[str | None, Query(max_length=32, description="Canonical symbol")] = None,
    mine: Annotated[
        bool, Query(description="Only the device's watchlist and portfolio (X-Device-Id required).")
    ] = False,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> RadarPage:
    return await service.page(
        device_id=device_id,
        mine=mine,
        symbol=parse_symbol(symbol) if symbol is not None else None,
        setup=setup,
        direction=direction,
        min_priority=min_priority,
        market=market,
        limit=limit,
    )


@router.get(
    "/radar/performance",
    response_model=RadarPerformance,
    summary="Self-audit: what happened 5 and 10 trading days after past signals and reports",
    responses=DATA_ERRORS,
)
async def radar_performance(service: AuditServiceDep) -> RadarPerformance:
    return await service.performance()
