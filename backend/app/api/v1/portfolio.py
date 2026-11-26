from typing import Annotated

from fastapi import APIRouter, Path, Query

from app.api.deps import (
    OwnerKey,
    PerformanceServiceDep,
    PortfolioHealthServiceDep,
    PortfolioServiceDep,
    SymbolDep,
    TransactionServiceDep,
)
from app.api.v1.responses import DATA_ERRORS
from app.domain.symbols import parse_symbol
from app.schemas.portfolio import (
    AlertsSeen,
    Portfolio,
    PortfolioHealth,
    PortfolioPerformance,
    PositionInput,
    TransactionInput,
    TransactionLog,
)

router = APIRouter(prefix="/portfolio", tags=["portfolio"])


@router.get(
    "",
    response_model=Portfolio,
    summary="Positions with profit/loss, totals per currency and alert badges",
    responses=DATA_ERRORS,
)
async def get_portfolio(owner: OwnerKey, service: PortfolioServiceDep) -> Portfolio:
    return await service.get(owner)


@router.get(
    "/performance",
    response_model=PortfolioPerformance,
    summary="Profit/loss of the open positions over a day, a week, a month and in total",
    responses=DATA_ERRORS,
)
async def get_performance(owner: OwnerKey, service: PerformanceServiceDep) -> PortfolioPerformance:
    return await service.get(owner)


@router.get(
    "/health",
    response_model=PortfolioHealth,
    summary="Spread of the open positions over assets, markets and currencies (no model call)",
    description=(
        "Weights, concentration (largest asset, HHI, effective number of positions) and TL / "
        "foreign currency exposure, computed by code. Funds count by their published allocation. "
        "Descriptive, not investment advice — see `disclaimer`."
    ),
    responses=DATA_ERRORS,
)
async def get_health(owner: OwnerKey, service: PortfolioHealthServiceDep) -> PortfolioHealth:
    return await service.get(owner)


@router.get(
    "/transactions",
    response_model=TransactionLog,
    summary="Buys, sells and dividends with realised profit/loss per currency",
    responses=DATA_ERRORS,
)
async def get_transactions(
    owner: OwnerKey,
    service: TransactionServiceDep,
    symbol: Annotated[str | None, Query(max_length=32, description="Canonical symbol")] = None,
    limit: Annotated[int, Query(ge=1, le=1000)] = 200,
) -> TransactionLog:
    parsed = parse_symbol(symbol) if symbol is not None else None
    return await service.log(owner, parsed, limit=limit)


@router.post(
    "/transactions",
    response_model=TransactionLog,
    summary="Record a buy, sell or dividend; returns the log of the asset",
    description=(
        "A buy updates quantity and average cost (and opens the position), a sell reduces the "
        "position and stores the realised profit/loss, a dividend changes neither. 422 with "
        "`details.reason`: insufficient_quantity, no_position, out_of_order, future_date."
    ),
    responses=DATA_ERRORS,
)
async def add_transaction(
    body: TransactionInput, owner: OwnerKey, service: TransactionServiceDep
) -> TransactionLog:
    return await service.record(owner, body)


@router.delete(
    "/transactions/{transaction_id}",
    response_model=TransactionLog,
    summary="Undo an entry and restore the position; returns the log of the asset",
    description="422 with `details.reason`: not_latest, position_changed. See `removable`.",
    responses=DATA_ERRORS,
)
async def undo_transaction(
    transaction_id: Annotated[int, Path(ge=1, le=2**31 - 1)],
    owner: OwnerKey,
    service: TransactionServiceDep,
) -> TransactionLog:
    return await service.undo(owner, transaction_id)


@router.put(
    "/{symbol}",
    response_model=Portfolio,
    summary="Add or replace a position (validates that the symbol has price data)",
    responses=DATA_ERRORS,
)
async def put_position(
    symbol: SymbolDep, body: PositionInput, owner: OwnerKey, service: PortfolioServiceDep
) -> Portfolio:
    return await service.put(owner, symbol, body)


@router.delete(
    "/{symbol}",
    response_model=Portfolio,
    summary="Remove a position (idempotent)",
    responses=DATA_ERRORS,
)
async def remove_position(
    symbol: SymbolDep, owner: OwnerKey, service: PortfolioServiceDep
) -> Portfolio:
    return await service.remove(owner, symbol)


@router.post(
    "/{symbol}/alerts-seen",
    status_code=204,
    summary="Clear the radar and negative KAP badges of a position (idempotent)",
    responses=DATA_ERRORS,
)
async def mark_alerts_seen(
    symbol: SymbolDep, body: AlertsSeen, owner: OwnerKey, service: PortfolioServiceDep
) -> None:
    await service.mark_alerts_seen(owner, symbol, body.until)
