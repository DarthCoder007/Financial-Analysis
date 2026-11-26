from fastapi import APIRouter, Depends

from app.api.deps import AnalysisServiceDep, QuotaOwner, SymbolDep, analysis_rate_limit
from app.api.v1.responses import DATA_ERRORS
from app.schemas.analysis import AnalysisReport, Horizon

router = APIRouter(prefix="/assets", tags=["analysis"])


@router.get(
    "/{symbol}/analysis",
    response_model=AnalysisReport,
    summary="Combined technical + news analysis with scenario probabilities",
    description=(
        "Scores and scenario probabilities are computed deterministically "
        "(`model.scoring_version`). The narrative is written by an LLM from those numbers and "
        "checked by output guards; without an API key or on LLM failure the report is still "
        "returned with template text (`mode = fallback`). Not investment advice — see `disclaimer`."
    ),
    responses=DATA_ERRORS,
    dependencies=[Depends(analysis_rate_limit)],
)
async def get_analysis(
    symbol: SymbolDep,
    service: AnalysisServiceDep,
    owner: QuotaOwner,
    horizon: Horizon = Horizon.SHORT,
) -> AnalysisReport:
    return await service.get_report(symbol, horizon, owner=owner)
