"""FastAPI application factory."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_router
from app.core.config import Settings, get_settings
from app.core.errors import register_error_handlers
from app.core.logging import configure_logging, request_context_middleware
from app.providers.registry import ProviderRegistry, build_registry
from app.services.indicator_service import IndicatorService
from app.services.price_service import Clock, PriceService, utc_now


def create_app(
    settings: Settings | None = None,
    *,
    registry: ProviderRegistry | None = None,
    clock: Clock = utc_now,
) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level, json_logs=settings.is_production)

    app = FastAPI(
        title="Finance Analysis API",
        version=settings.app_version,
        description=(
            "Market data, technical indicators, news and AI-assisted analysis. "
            "Analytical outputs are algorithmic scenarios, not investment advice."
        ),
    )
    registry = registry or build_registry(settings)
    price_service = PriceService(
        registry, cache_ttl_seconds=settings.price_cache_ttl_seconds, clock=clock
    )
    app.state.settings = settings
    app.state.registry = registry
    app.state.price_service = price_service
    app.state.indicator_service = IndicatorService(price_service)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID"],
    )
    app.middleware("http")(request_context_middleware)
    register_error_handlers(app)
    app.include_router(api_router)
    return app


app = create_app()
