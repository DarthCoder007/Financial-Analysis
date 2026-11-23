"""FastAPI dependencies. Services live on app.state so tests can inject fakes via create_app()."""

from typing import Annotated

from fastapi import Depends, Path, Request

from app.analysis.service import AnalysisService
from app.core.config import Settings
from app.core.rate_limit import enforce
from app.domain.symbols import Symbol, parse_symbol
from app.news.repository import NewsRepository
from app.news.service import NewsService
from app.providers.registry import ProviderRegistry
from app.search import AssetSearchService
from app.services.indicator_service import IndicatorService
from app.services.price_service import PriceService
from app.watchlist import WatchlistService


def get_settings_dep(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def get_registry(request: Request) -> ProviderRegistry:
    registry: ProviderRegistry = request.app.state.registry
    return registry


def get_price_service(request: Request) -> PriceService:
    service: PriceService = request.app.state.price_service
    return service


def get_indicator_service(request: Request) -> IndicatorService:
    service: IndicatorService = request.app.state.indicator_service
    return service


def get_news_service(request: Request) -> NewsService:
    service: NewsService = request.app.state.news_service
    return service


def get_news_repository(request: Request) -> NewsRepository:
    repo: NewsRepository = request.app.state.news_repository
    return repo


def get_analysis_service(request: Request) -> AnalysisService:
    service: AnalysisService = request.app.state.analysis_service
    return service


def get_watchlist_service(request: Request) -> WatchlistService:
    service: WatchlistService = request.app.state.watchlist_service
    return service


def get_search_service(request: Request) -> AssetSearchService:
    service: AssetSearchService = request.app.state.search_service
    return service


def symbol_path(
    symbol: Annotated[
        str,
        Path(
            description="Canonical symbol MARKET:CODE (e.g. BIST:THYAO, NASDAQ:AAPL, TEFAS:AFT)",
            examples=["BIST:THYAO"],
            max_length=32,
        ),
    ],
) -> Symbol:
    return parse_symbol(symbol)


def analysis_rate_limit(request: Request) -> None:
    """Stricter limit for routes that may call the LLM."""
    enforce(request.app.state.analysis_limiter, request)


SymbolDep = Annotated[Symbol, Depends(symbol_path)]
SettingsDep = Annotated[Settings, Depends(get_settings_dep)]
RegistryDep = Annotated[ProviderRegistry, Depends(get_registry)]
PriceServiceDep = Annotated[PriceService, Depends(get_price_service)]
IndicatorServiceDep = Annotated[IndicatorService, Depends(get_indicator_service)]
NewsServiceDep = Annotated[NewsService, Depends(get_news_service)]
NewsRepositoryDep = Annotated[NewsRepository, Depends(get_news_repository)]
AnalysisServiceDep = Annotated[AnalysisService, Depends(get_analysis_service)]
WatchlistServiceDep = Annotated[WatchlistService, Depends(get_watchlist_service)]
SearchServiceDep = Annotated[AssetSearchService, Depends(get_search_service)]
