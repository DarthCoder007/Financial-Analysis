from fastapi import APIRouter

from app.api.deps import FundBenchmarkServiceDep, FundProfileServiceDep, SymbolDep
from app.api.v1.responses import DATA_ERRORS
from app.schemas.funds import FundBenchmark, FundProfile

router = APIRouter(prefix="/assets", tags=["market-data"])


@router.get(
    "/{symbol}/fund-profile",
    response_model=FundProfile,
    summary="Founder, category, risk value, size and asset allocation of a TEFAS fund",
    responses=DATA_ERRORS,
)
async def get_fund_profile(symbol: SymbolDep, service: FundProfileServiceDep) -> FundProfile:
    return await service.get(symbol)


@router.get(
    "/{symbol}/fund-benchmark",
    response_model=FundBenchmark,
    summary="Returns of a TEFAS fund next to USD/TRY and BIST 100",
    responses=DATA_ERRORS,
)
async def get_fund_benchmark(symbol: SymbolDep, service: FundBenchmarkServiceDep) -> FundBenchmark:
    return await service.get(symbol)
