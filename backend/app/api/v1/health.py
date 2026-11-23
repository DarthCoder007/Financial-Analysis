from datetime import UTC, datetime

from fastapi import APIRouter, Request

from app.api.deps import NewsRepositoryDep, RegistryDep, SettingsDep
from app.schemas.meta import HealthResponse, NewsSourceStatus, ProviderStatus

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
    scheduler = getattr(request.app.state, "scheduler", None)
    return HealthResponse(
        status="ok" if registry.price_providers else "degraded",
        app=settings.app_name,
        version=settings.app_version,
        env=settings.app_env.value,
        time=datetime.now(UTC),
        providers=providers,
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
