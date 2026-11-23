from fastapi import APIRouter

from app.api.deps import FundamentalsServiceDep, SymbolDep
from app.api.v1.responses import DATA_ERRORS
from app.schemas.fundamentals import Fundamentals

router = APIRouter(prefix="/assets", tags=["market-data"])


@router.get(
    "/{symbol}/fundamentals",
    response_model=Fundamentals,
    summary="P/E, P/B and market value of a BIST company",
    responses=DATA_ERRORS,
)
async def get_fundamentals(symbol: SymbolDep, service: FundamentalsServiceDep) -> Fundamentals:
    return await service.get(symbol)
