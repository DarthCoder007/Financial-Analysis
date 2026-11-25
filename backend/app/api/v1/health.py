from datetime import UTC, datetime

from fastapi import APIRouter, Request
from sqlalchemy.exc import SQLAlchemyError

from app.api.deps import NewsRepositoryDep, RegistryDep, SettingsDep
from app.llm.budget import MICRO, BudgetStatus, LLMBudget
from app.schemas.meta import HealthResponse, LLMBudgetStatus, NewsSourceStatus, ProviderStatus

router = APIRouter(tags=["meta"])


@router.get("/health", response_model=HealthResponse, summary="Service, provider and news status")
async def health(
    request: Request, settings: SettingsDep, registry: RegistryDep, repo: NewsRepositoryDep
) -> HealthResponse:
    providers = [
        ProviderStatus(
            name=p.name,
            kind="price",
            markets=sorted(p.markets),
            status="configured" if registry.is_available(p) else "degraded",
        )
        for p in registry.price_providers
    ]
    providers.append(
        ProviderStatus(
            name="anthropic",
            kind="llm",
            status="configured" if settings.anthropic_api_key else "not_configured",
        )
    )
    states = await repo.fetch_states()
    llm_budget: LLMBudget = request.app.state.llm_budget
    try:
        budget = _budget(await llm_budget.status())
    except SQLAlchemyError:
        budget = None
    scheduler = getattr(request.app.state, "scheduler", None)
    return HealthResponse(
        status="ok" if registry.price_providers else "degraded",
        app=settings.app_name,
        version=settings.app_version,
        env=settings.app_env.value,
        time=datetime.now(UTC),
        providers=providers,
        llm_budget=budget,
        scheduler_running=bool(scheduler and scheduler.running),
        news_sources=[
            NewsSourceStatus(
                source=s.source,
                last_attempt_at=s.last_attempt_at,
                last_success_at=s.last_success_at,
                last_error=s.last_error,
                last_error_at=s.last_error_at,
                items_seen=s.items_seen,
                items_new=s.items_new,
            )
            for s in states
            if not s.source.startswith("kap:")  # per-symbol KAP rows would flood the list
        ],
    )


def _budget(s: BudgetStatus) -> LLMBudgetStatus:
    return LLMBudgetStatus(
        date=s.day,
        used_usd=round(s.used_microusd / MICRO, 4),
        limit_usd=s.limit_microusd / MICRO,
        calls=s.calls,
        max_calls=s.max_calls,
        budget_exhausted=s.exhausted,
        resets_at=s.resets_at,
    )
