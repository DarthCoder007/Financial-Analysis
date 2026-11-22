from datetime import UTC, datetime

from fastapi import APIRouter

from app.api.deps import RegistryDep, SettingsDep
from app.schemas.meta import HealthResponse, ProviderStatus

router = APIRouter(tags=["meta"])


@router.get("/health", response_model=HealthResponse, summary="Service and provider status")
async def health(settings: SettingsDep, registry: RegistryDep) -> HealthResponse:
    providers = [
        ProviderStatus(name=p.name, kind="price", markets=sorted(p.markets), status="configured")
        for p in registry.price_providers
    ]
    providers.append(
        ProviderStatus(
            name="anthropic",
            kind="llm",
            status="configured" if settings.anthropic_api_key else "not_configured",
        )
    )
    return HealthResponse(
        status="ok" if registry.price_providers else "degraded",
        app=settings.app_name,
        version=settings.app_version,
        env=settings.app_env.value,
        time=datetime.now(UTC),
        providers=providers,
    )
