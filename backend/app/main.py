"""FastAPI application factory and lifespan (HTTP client, DB, scheduler)."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta
from typing import Literal

import httpx
import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.alerts import AlertService
from app.analysis.context import MarketContextLoader
from app.analysis.repository import AnalysisRepository
from app.analysis.service import AnalysisService
from app.api.v1.router import api_router
from app.audit.repository import AuditRepository
from app.audit.service import AuditService
from app.auth.claim import GuestClaimService
from app.auth.passwords import Passwords
from app.auth.repository import AuthRepository
from app.auth.service import AuthService
from app.auth.throttle import AuthThrottle
from app.auth.tokens import TokenCodec
from app.backup import BackupService
from app.core.config import Settings, get_settings
from app.core.errors import register_error_handlers
from app.core.language import language_middleware
from app.core.logging import configure_logging, request_context_middleware
from app.core.rate_limit import RateLimiter, rate_limit_middleware
from app.core.security_headers import security_headers_middleware
from app.db.session import build_engine, build_sessionmaker, init_schema
from app.digest.repository import DigestRepository
from app.digest.service import DigestService
from app.directory.service import DirectoryService
from app.domain.symbols import Symbol, parse_symbol
from app.domain.us_names import US_NAMES
from app.llm.budget import BudgetedLLM, LLMBudget, UserQuota
from app.llm.client import StructuredLLM, build_llm
from app.macro.repository import MacroRepository
from app.macro.service import MacroService
from app.news.breaking import BreakingService
from app.news.collectors.eodhd import EodhdNewsCollector
from app.news.collectors.kap import KapCollector
from app.news.collectors.rss import RssCollector
from app.news.daily_summary import WatchlistSummaryService
from app.news.flow import NewsFlowService
from app.news.kap_detail import KapDetailService
from app.news.repository import NewsRepository
from app.news.scheduler import build_scheduler
from app.news.service import NewsService
from app.portfolio.health import PortfolioHealthService
from app.portfolio.performance import PerformanceService
from app.portfolio.repository import PortfolioRepository
from app.portfolio.service import PortfolioService
from app.portfolio.transactions import TransactionRepository, TransactionService
from app.price_alerts import PriceAlertRepository, PriceAlertService
from app.providers.bulk import BulkQuotes
from app.providers.http import build_http_client
from app.providers.isyatirim import IsYatirimClient
from app.providers.registry import ProviderRegistry, build_eodhd_client, build_registry
from app.providers.tcmb import TcmbClient
from app.providers.tefas_provider import TefasFundList, TefasFundPages
from app.providers.yahoo_spark import YahooSpark
from app.providers.yfinance_fundamentals import YFinanceFundamentals
from app.radar.repository import RadarRepository
from app.radar.rules import HIGH
from app.radar.scanner import RadarScanner
from app.radar.service import OPEN_MAX_AGE, RadarService
from app.radar.universe import DEFAULT_UNIVERSE
from app.regime.service import RegimeService
from app.schemas.common import Market
from app.search import AssetSearchService
from app.sentiment.service import SentimentService
from app.services.fund_service import FundBenchmarkService, FundProfileService
from app.services.fundamentals_service import FundamentalsService
from app.services.fx_service import FxService
from app.services.indicator_service import IndicatorService
from app.services.price_service import Clock, PriceService, utc_now
from app.services.rates_service import RatesService
from app.watchlist import WatchlistRepository, WatchlistService
from app.watchlist_refresh import WatchlistRefresher

log = structlog.get_logger(__name__)


def create_app(
    settings: Settings | None = None,
    *,
    registry: ProviderRegistry | None = None,
    http_client: httpx.AsyncClient | None = None,
    llm: StructuredLLM | Literal["auto"] | None = "auto",
    clock: Clock = utc_now,
    bulk: BulkQuotes | None = None,
) -> FastAPI:
    """`llm="auto"` builds the Anthropic client from ANTHROPIC_API_KEY (None if unset)."""
    settings = settings or get_settings()
    configure_logging(settings.log_level, json_logs=settings.is_production)

    http = http_client or build_http_client(settings)
    engine = build_engine(settings.database_url)
    sessionmaker = build_sessionmaker(engine)
    eodhd = build_eodhd_client(settings, http)
    registry = registry or build_registry(settings, http, eodhd=eodhd, clock=clock)
    price_service = PriceService(
        registry,
        cache_ttl_seconds=settings.price_cache_ttl_seconds,
        realtime_ttl_seconds=settings.price_realtime_ttl_seconds,
        clock=clock,
    )
    eodhd_news = None
    if eodhd is not None:
        eodhd_news = EodhdNewsCollector(
            eodhd,
            min_interval=timedelta(minutes=settings.eodhd_news_minutes),
            lookback=timedelta(days=settings.news_symbol_lookback_days),
            clock=clock,
        )
    news_repo = NewsRepository(sessionmaker)
    watchlist_repo = WatchlistRepository(sessionmaker)
    portfolio_repo = PortfolioRepository(sessionmaker)
    price_alert_repo = PriceAlertRepository(sessionmaker)

    async def followed() -> list[Symbol]:
        """Everything on somebody's watchlist or in somebody's portfolio."""
        found = [*await watchlist_repo.all_symbols(), *await portfolio_repo.all_symbols()]
        return list({s.canonical: s for s in found}.values())

    async def priced() -> list[Symbol]:
        """Followed symbols plus those with a waiting price alert."""
        found = [*await followed(), *await price_alert_repo.waiting_symbols()]
        return list({s.canonical: s for s in found}.values())

    kap = KapCollector(
        http,
        attempts=settings.http_retry_attempts,
        backoff_seconds=settings.http_backoff_seconds,
        min_interval_seconds=settings.kap_min_interval_seconds,
        clock=clock,
    )
    news_service = NewsService(
        news_repo,
        RssCollector(
            http,
            attempts=settings.http_retry_attempts,
            backoff_seconds=settings.http_backoff_seconds,
            clock=clock,
        ),
        kap,
        settings,
        watched=followed,
        eodhd=eodhd_news,
        clock=clock,
    )
    for raw in settings.tracked_symbol_list:
        news_service.track(parse_symbol(raw))

    llm_budget = LLMBudget(
        sessionmaker,
        limit_usd=settings.llm_daily_budget_usd,
        max_calls=settings.llm_daily_max_calls,
        clock=clock,
    )
    llm_client = build_llm(settings) if llm == "auto" else llm
    user_quota = UserQuota(sessionmaker, limit=settings.llm_per_user_daily_limit, clock=clock)
    if llm_client is not None:
        llm_client = BudgetedLLM(llm_client, llm_budget, user_quota)

    def company_name(symbol: str) -> str | None:
        if symbol.startswith("BIST:"):
            company = news_service.directory.companies.get(symbol.removeprefix("BIST:"))
            return company.title if company else None
        return None

    def asset_name(symbol: str) -> str | None:
        return company_name(symbol) or US_NAMES.get(symbol)

    news_flow = NewsFlowService(news_repo, name_for=asset_name, clock=clock)
    sentiment_service = SentimentService(
        news_repo, llm_client, settings, name_for=company_name, clock=clock
    )
    radar_repo = RadarRepository(sessionmaker)

    async def noteworthy() -> list[Symbol]:
        """BIST 30 and the stocks with an open high-priority radar signal."""
        rows = await radar_repo.open_signals(
            seen_since=clock() - OPEN_MAX_AGE, min_priority=HIGH, market=(Market.BIST.value,)
        )
        index = [s for s in DEFAULT_UNIVERSE if s.market is Market.BIST]
        return [*index, *(parse_symbol(r.symbol) for r in rows)]

    kap_details = KapDetailService(
        news_repo,
        kap,
        llm_client,
        settings,
        followed=followed,
        universe=noteworthy,
        clock=clock,
    )
    regime_service = RegimeService(price_service, clock=clock)
    fundamentals_service = FundamentalsService(
        IsYatirimClient(
            http,
            attempts=settings.http_retry_attempts,
            backoff_seconds=settings.http_backoff_seconds,
        ),
        YFinanceFundamentals(timeout_seconds=settings.provider_timeout_seconds),
        ttl_seconds=settings.fundamentals_cache_ttl_seconds,
        clock=clock,
    )
    tcmb = TcmbClient(
        http, attempts=settings.http_retry_attempts, backoff_seconds=settings.http_backoff_seconds
    )
    bulk = bulk or YahooSpark(timeout_seconds=settings.provider_timeout_seconds)
    fund_pages = TefasFundPages(
        http, attempts=settings.http_retry_attempts, backoff_seconds=settings.http_backoff_seconds
    )
    rates_service = RatesService(
        bulk, tcmb, ttl_seconds=settings.fx_rates_cache_ttl_seconds, clock=clock
    )
    directory_service = DirectoryService(
        news=news_service,
        bulk=bulk,
        rates=rates_service,
        fund_list=TefasFundList(
            http,
            attempts=settings.http_retry_attempts,
            backoff_seconds=settings.http_backoff_seconds,
        ),
        fund_pages=fund_pages,
        ttl_seconds=settings.directory_price_ttl_seconds,
        clock=clock,
    )
    macro_service = MacroService(
        MacroRepository(sessionmaker),
        news_repo=news_repo,
        regimes=regime_service,
        tcmb=tcmb,
        llm=llm_client,
        settings=settings,
        clock=clock,
    )
    analysis_service = AnalysisService(
        prices=price_service,
        news=news_service,
        news_repo=news_repo,
        reports=AnalysisRepository(sessionmaker),
        sentiment=sentiment_service,
        context=MarketContextLoader(
            price_service, regime_service, fundamentals_service, clock=clock
        ),
        kap_details=kap_details,
        news_flow=news_flow,
        macro=macro_service,
        llm=llm_client,
        settings=settings,
        clock=clock,
    )
    watchlist_service = WatchlistService(
        watchlist_repo,
        prices=price_service,
        analysis=analysis_service,
        news=news_service,
        news_repo=news_repo,
        max_items=settings.watchlist_max_items,
        clock=clock,
    )

    watchlist_refresher = WatchlistRefresher(priced, prices=price_service, clock=clock)

    async def watched_symbols(device_id: str) -> list[str]:
        return [r.symbol for r in await watchlist_repo.list_items(device_id)]

    async def held_symbols(device_id: str) -> list[str]:
        return [r.symbol for r in await portfolio_repo.list_positions(device_id)]

    radar_scanner = RadarScanner(
        radar_repo,
        universe=DEFAULT_UNIVERSE,
        followed=followed,
        prices=price_service,
        news_repo=news_repo,
        regimes=regime_service,
        kap_details=kap_details,
        flow=news_flow,
        llm=llm_client,
        settings=settings,
        name_for=asset_name,
        clock=clock,
    )
    radar_service = RadarService(
        radar_repo,
        radar_scanner,
        kap_details=kap_details,
        flow=news_flow,
        watched=watched_symbols,
        held=held_symbols,
        clock=clock,
    )
    audit_service = AuditService(AuditRepository(sessionmaker), prices=price_service, clock=clock)
    fx_service = FxService(tcmb, ttl_seconds=settings.fx_cache_ttl_seconds, clock=clock)
    portfolio_service = PortfolioService(
        portfolio_repo,
        prices=price_service,
        radar=radar_service,
        news=news_service,
        news_repo=news_repo,
        fx=fx_service,
        max_items=settings.portfolio_max_items,
        clock=clock,
    )
    ledger_lock = asyncio.Lock()
    ledger_repo = TransactionRepository(sessionmaker)
    transaction_service = TransactionService(
        ledger_repo,
        portfolio=portfolio_service,
        max_positions=settings.portfolio_max_items,
        clock=clock,
        lock=ledger_lock,
    )
    performance_service = PerformanceService(
        portfolio_repo, ledger_repo, prices=price_service, fx=fx_service, clock=clock
    )
    auth_service = AuthService(
        AuthRepository(sessionmaker),
        passwords=Passwords(memory_kib=settings.auth_argon2_memory_kib),
        tokens=TokenCodec(settings, clock=clock),
        throttle=AuthThrottle(settings),
        claims=GuestClaimService(sessionmaker, lock=ledger_lock),
        settings=settings,
        clock=clock,
    )

    price_alert_service = PriceAlertService(
        price_alert_repo,
        prices=price_service,
        max_items=settings.price_alerts_max_items,
        clock=clock,
    )
    digest_service = DigestService(
        DigestRepository(sessionmaker),
        prices=price_service,
        news_repo=news_repo,
        llm=llm_client,
        settings=settings,
        name_for=US_NAMES.get,
        clock=clock,
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        await init_schema(engine, settings)
        scheduler = None
        if settings.scheduler_enabled:
            scheduler = build_scheduler(
                news_service,
                settings,
                sentiment_service,
                analysis_service,
                watchlist_refresher,
                radar_scanner,
                price_alert_service,
                digest_service,
                kap_details,
                audit_service,
                macro_service,
                auth_service,
                directory_service,
            )
            scheduler.start()
            app.state.scheduler = scheduler
            log.info("scheduler_started", jobs=[j.id for j in scheduler.get_jobs()])
        try:
            yield
        finally:
            if scheduler:
                scheduler.shutdown(wait=False)
            await directory_service.aclose()
            await news_service.aclose()
            if llm_client is not None:
                await llm_client.aclose()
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
    app.state.fundamentals_service = fundamentals_service
    app.state.fund_profile_service = FundProfileService(
        fund_pages,
        ttl_seconds=settings.fund_profile_cache_ttl_seconds,
        clock=clock,
    )
    app.state.fund_benchmark_service = FundBenchmarkService(price_service, tcmb)
    app.state.news_repository = news_repo
    app.state.llm_budget = llm_budget
    app.state.news_service = news_service
    app.state.sentiment_service = sentiment_service
    app.state.regime_service = regime_service
    app.state.kap_detail_service = kap_details
    app.state.macro_service = macro_service
    app.state.analysis_service = analysis_service
    app.state.watchlist_service = watchlist_service
    app.state.watchlist_refresher = watchlist_refresher
    app.state.portfolio_service = portfolio_service
    app.state.transaction_service = transaction_service
    app.state.performance_service = performance_service
    app.state.portfolio_health_service = PortfolioHealthService(
        portfolio_service, app.state.fund_profile_service, clock=clock
    )
    app.state.radar_scanner = radar_scanner
    app.state.radar_service = radar_service
    app.state.audit_service = audit_service
    app.state.alert_service = AlertService(
        watchlist=watchlist_repo,
        portfolio=portfolio_repo,
        radar=radar_service,
        news=news_repo,
        price_alerts=price_alert_repo,
        digests=digest_service,
        clock=clock,
    )
    app.state.price_alert_service = price_alert_service
    app.state.breaking_service = BreakingService(
        watchlist=watchlist_repo, portfolio=portfolio_repo, news=news_repo, clock=clock
    )
    app.state.watchlist_summary_service = WatchlistSummaryService(
        watchlist=watchlist_repo, news=news_repo, llm=llm_client, settings=settings, clock=clock
    )
    app.state.digest_service = digest_service
    app.state.backup_service = BackupService(
        sessionmaker,
        news=news_service,
        watchlist_max_items=settings.watchlist_max_items,
        portfolio_max_items=settings.portfolio_max_items,
        clock=clock,
        lock=ledger_lock,
    )
    app.state.auth_service = auth_service
    app.state.rates_service = rates_service
    app.state.directory_service = directory_service
    app.state.search_service = AssetSearchService(news_service, price_service)
    app.state.scheduler = None
    app.state.analysis_limiter = RateLimiter(settings.rate_limit_analysis_per_minute)

    # Innermost, so that 429 responses still carry CORS and X-Request-ID headers.
    app.middleware("http")(rate_limit_middleware(RateLimiter(settings.rate_limit_per_minute)))
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID"],
    )
    app.middleware("http")(language_middleware)
    app.middleware("http")(request_context_middleware)
    app.middleware("http")(security_headers_middleware(hsts=settings.is_production))
    register_error_handlers(app)
    app.include_router(api_router)
    return app


app = create_app()
