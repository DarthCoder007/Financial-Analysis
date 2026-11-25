from fastapi import APIRouter

from app.api.deps import OwnerKey, SymbolDep, WatchlistServiceDep
from app.api.v1.responses import DATA_ERRORS
from app.schemas.watchlist import KapSeen, Watchlist, WatchlistAdd

router = APIRouter(prefix="/watchlist", tags=["watchlist"])


@router.get("", response_model=Watchlist, summary="Watchlist with quotes", responses=DATA_ERRORS)
async def get_watchlist(owner: OwnerKey, service: WatchlistServiceDep) -> Watchlist:
    return await service.get(owner)


@router.post(
    "",
    response_model=Watchlist,
    summary="Add a symbol (idempotent; validates that the symbol has price data)",
    responses=DATA_ERRORS,
)
async def add_to_watchlist(
    body: WatchlistAdd, owner: OwnerKey, service: WatchlistServiceDep
) -> Watchlist:
    return await service.add(owner, body.symbol)


@router.post(
    "/{symbol}/kap-seen",
    status_code=204,
    summary="Clear the new KAP disclosure badge of a symbol (idempotent)",
    responses=DATA_ERRORS,
)
async def mark_kap_seen(
    symbol: SymbolDep, body: KapSeen, owner: OwnerKey, service: WatchlistServiceDep
) -> None:
    await service.mark_kap_seen(owner, symbol, body.scored_until)


@router.delete(
    "/{symbol}",
    response_model=Watchlist,
    summary="Remove a symbol (idempotent)",
    responses=DATA_ERRORS,
)
async def remove_from_watchlist(
    symbol: SymbolDep,
    owner: OwnerKey,
    service: WatchlistServiceDep,
) -> Watchlist:
    return await service.remove(owner, symbol)
