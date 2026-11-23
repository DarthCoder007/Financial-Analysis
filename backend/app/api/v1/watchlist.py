from fastapi import APIRouter

from app.api.deps import DeviceId, SymbolDep, WatchlistServiceDep
from app.api.v1.responses import DATA_ERRORS
from app.schemas.watchlist import KapSeen, Watchlist, WatchlistAdd

router = APIRouter(prefix="/watchlist", tags=["watchlist"])


@router.get("", response_model=Watchlist, summary="Watchlist with quotes", responses=DATA_ERRORS)
async def get_watchlist(device_id: DeviceId, service: WatchlistServiceDep) -> Watchlist:
    return await service.get(device_id)


@router.post(
    "",
    response_model=Watchlist,
    summary="Add a symbol (idempotent; validates that the symbol has price data)",
    responses=DATA_ERRORS,
)
async def add_to_watchlist(
    body: WatchlistAdd, device_id: DeviceId, service: WatchlistServiceDep
) -> Watchlist:
    return await service.add(device_id, body.symbol)


@router.post(
    "/{symbol}/kap-seen",
    status_code=204,
    summary="Clear the new KAP disclosure badge of a symbol (idempotent)",
    responses=DATA_ERRORS,
)
async def mark_kap_seen(
    symbol: SymbolDep, body: KapSeen, device_id: DeviceId, service: WatchlistServiceDep
) -> None:
    await service.mark_kap_seen(device_id, symbol, body.scored_until)


@router.delete(
    "/{symbol}",
    response_model=Watchlist,
    summary="Remove a symbol (idempotent)",
    responses=DATA_ERRORS,
)
async def remove_from_watchlist(
    symbol: SymbolDep,
    device_id: DeviceId,
    service: WatchlistServiceDep,
) -> Watchlist:
    return await service.remove(device_id, symbol)
