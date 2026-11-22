"""FastAPI application factory and lifespan (HTTP client, DB, scheduler)."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_router
from app.core.config import Settings, get_settings
from app.core.errors import register_error_handlers
from app.core.logging import configure_logging, request_context_middleware
from app.db.session import build_engine, build_sessionmaker, init_schema
from app.domain.symbols import parse_symbol
from app.news.collectors.kap import KapCollector
from app.news.collectors.rss import RssCollector
from app.news.repository import NewsRepository
from app.news.scheduler import build_scheduler
from app.news.service import NewsService
from app.providers.http import build_http_client
from app.providers.registry import ProviderRegistry, build_registry
from app.services.indicator_service import IndicatorService
from app.services.price_service import Clock, PriceService, utc_now

log = structlog.get_logger(__name__)


def create_app(
    settings: Settings | None = None,
    *,
    registry: ProviderRegistry | None = None,
    http_client: httpx.AsyncClient | None = None,
    clock: Clock = utc_now,
) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level, json_logs=settings.is_production)

    http = http_client or build_http_client(settings)
    engine = build_engine(settings.database_url)
    sessionmaker = build_sessionmaker(engine)
    registry = registry or build_registry(settings, http)
    price_service = PriceService(
        registry, cache_ttl_seconds=settings.price_cache_ttl_seconds, clock=clock
    )
    news_repo = NewsRepository(sessionmaker)
    news_service = NewsService(
        news_repo,
        RssCollector(
            http,
            attempts=settings.http_retry_attempts,
            backoff_seconds=settings.http_backoff_seconds,
            clock=clock,
        ),
        KapCollector(
            http,
            attempts=settings.http_retry_attempts,
            backoff_seconds=settings.http_backoff_seconds,
            min_interval_seconds=settings.kap_min_interval_seconds,
            clock=clock,
        ),
        settings,
        clock=clock,
    )
    for raw in settings.tracked_symbol_list:
        news_service.track(parse_symbol(raw))

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        await init_schema(engine, settings)
        scheduler = None
        if settings.scheduler_enabled:
            scheduler = build_scheduler(news_service, settings)
            scheduler.start()
            app.state.scheduler = scheduler
            log.info("scheduler_started", jobs=[j.id for j in scheduler.get_jobs()])
        try:
            yield
        finally:
            if scheduler:
                scheduler.shutdown(wait=False)
            await news_service.aclose()
            await http.aclose()
            await engine.dispose()

    app = FastAPI(
        title="Finance Analysis API",
        version=settings.app_version,
        description=(
            "Market data, technical indicators, news and AI-assisted analysis. "
            "Analytical outputs are algorithmic scenarios, not investment advice."
        ),
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.registry = registry
    app.state.price_service = price_service
    app.state.indicator_service = IndicatorService(price_service)
    app.state.news_repository = news_repo
    app.state.news_service = news_service
    app.state.scheduler = None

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
