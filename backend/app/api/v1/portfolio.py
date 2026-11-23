from fastapi import APIRouter

from app.api.deps import DeviceId, PortfolioServiceDep, SymbolDep
from app.api.v1.responses import DATA_ERRORS
from app.schemas.portfolio import AlertsSeen, Portfolio, PositionInput

router = APIRouter(prefix="/portfolio", tags=["portfolio"])


@router.get(
    "",
    response_model=Portfolio,
    summary="Positions with profit/loss, totals per currency and alert badges",
    responses=DATA_ERRORS,
)
async def get_portfolio(device_id: DeviceId, service: PortfolioServiceDep) -> Portfolio:
    return await service.get(device_id)


@router.put(
    "/{symbol}",
    response_model=Portfolio,
    summary="Add or replace a position (validates that the symbol has price data)",
    responses=DATA_ERRORS,
)
async def put_position(
    symbol: SymbolDep, body: PositionInput, device_id: DeviceId, service: PortfolioServiceDep
) -> Portfolio:
    return await service.put(device_id, symbol, body)


@router.delete(
    "/{symbol}",
    response_model=Portfolio,
    summary="Remove a position (idempotent)",
    responses=DATA_ERRORS,
)
async def remove_position(
    symbol: SymbolDep, device_id: DeviceId, service: PortfolioServiceDep
) -> Portfolio:
    return await service.remove(device_id, symbol)


@router.post(
    "/{symbol}/alerts-seen",
    status_code=204,
    summary="Clear the radar and negative KAP badges of a position (idempotent)",
    responses=DATA_ERRORS,
)
async def mark_alerts_seen(
    symbol: SymbolDep, body: AlertsSeen, device_id: DeviceId, service: PortfolioServiceDep
) -> None:
    await service.mark_alerts_seen(device_id, symbol, body.until)
