"""FastAPI dependencies. Services live on app.state so tests can inject fakes via create_app()."""

from typing import Annotated

from fastapi import Depends, Header, Path, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.alerts import AlertService
from app.analysis.service import AnalysisService
from app.audit.service import AuditService
from app.auth.service import AuthService
from app.backup import BackupService
from app.core.config import Settings
from app.core.errors import UnauthorizedError
from app.core.rate_limit import client_of, enforce
from app.db.models import UserRow
from app.digest.service import DigestService
from app.directory.service import DirectoryService
from app.domain.owners import user_owner
from app.domain.symbols import Symbol, parse_symbol
from app.news.breaking import BreakingService
from app.news.daily_summary import WatchlistSummaryService
from app.news.repository import NewsRepository
from app.news.service import NewsService
from app.portfolio.health import PortfolioHealthService
from app.portfolio.performance import PerformanceService
from app.portfolio.service import PortfolioService
from app.portfolio.transactions import TransactionService
from app.price_alerts import PriceAlertService
from app.providers.registry import ProviderRegistry
from app.radar.service import RadarService
from app.search import AssetSearchService
from app.services.fund_service import FundBenchmarkService, FundProfileService
from app.services.fundamentals_service import FundamentalsService
from app.services.indicator_service import IndicatorService
from app.services.price_service import PriceService
from app.services.rates_service import RatesService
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


def get_fund_profile_service(request: Request) -> FundProfileService:
    service: FundProfileService = request.app.state.fund_profile_service
    return service


def get_fund_benchmark_service(request: Request) -> FundBenchmarkService:
    service: FundBenchmarkService = request.app.state.fund_benchmark_service
    return service


def get_fundamentals_service(request: Request) -> FundamentalsService:
    service: FundamentalsService = request.app.state.fundamentals_service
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


def get_portfolio_service(request: Request) -> PortfolioService:
    service: PortfolioService = request.app.state.portfolio_service
    return service


def get_portfolio_health_service(request: Request) -> PortfolioHealthService:
    service: PortfolioHealthService = request.app.state.portfolio_health_service
    return service


def get_performance_service(request: Request) -> PerformanceService:
    service: PerformanceService = request.app.state.performance_service
    return service


def get_transaction_service(request: Request) -> TransactionService:
    service: TransactionService = request.app.state.transaction_service
    return service


def get_radar_service(request: Request) -> RadarService:
    service: RadarService = request.app.state.radar_service
    return service


def get_audit_service(request: Request) -> AuditService:
    service: AuditService = request.app.state.audit_service
    return service


def get_alert_service(request: Request) -> AlertService:
    service: AlertService = request.app.state.alert_service
    return service


def get_price_alert_service(request: Request) -> PriceAlertService:
    service: PriceAlertService = request.app.state.price_alert_service
    return service


def get_digest_service(request: Request) -> DigestService:
    service: DigestService = request.app.state.digest_service
    return service


def get_backup_service(request: Request) -> BackupService:
    service: BackupService = request.app.state.backup_service
    return service


def get_auth_service(request: Request) -> AuthService:
    service: AuthService = request.app.state.auth_service
    return service


def get_directory_service(request: Request) -> DirectoryService:
    service: DirectoryService = request.app.state.directory_service
    return service


def get_rates_service(request: Request) -> RatesService:
    service: RatesService = request.app.state.rates_service
    return service


def get_breaking_service(request: Request) -> BreakingService:
    service: BreakingService = request.app.state.breaking_service
    return service


def get_watchlist_summary_service(request: Request) -> WatchlistSummaryService:
    service: WatchlistSummaryService = request.app.state.watchlist_summary_service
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


_DEVICE_HEADER = Header(
    alias="X-Device-Id",
    pattern=r"^[A-Za-z0-9_-]{8,64}$",
    description=(
        "Anonymous per-install id generated by the app: identifies a guest. With a bearer token "
        "the account's data is used instead."
    ),
)
DeviceId = Annotated[str, _DEVICE_HEADER]
OptionalDeviceId = Annotated[str | None, _DEVICE_HEADER]
AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]
ClientAddress = Annotated[str, Depends(client_of)]


def auth_rate_limit(client: ClientAddress, service: AuthServiceDep) -> None:
    """Sign-in and sign-up attempts per address, before anything else is looked at."""
    service.check_address(client)


_bearer = HTTPBearer(auto_error=False, description="Access token of /auth/login (optional)")


async def optional_user(
    request: Request,
    service: AuthServiceDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> UserRow | None:
    """None = guest. A token that is not valid is a 401, never a guest: the client would otherwise
    read and change the wrong lists."""
    if credentials is None:
        if "authorization" in request.headers:
            raise UnauthorizedError("invalid_token")
        return None
    return await service.authenticate(credentials.credentials)


OptionalUser = Annotated[UserRow | None, Depends(optional_user)]


def current_user(user: OptionalUser) -> UserRow:
    if user is None:
        raise UnauthorizedError("missing_token")
    return user


def owner_key(user: OptionalUser, device_id: DeviceId) -> str:
    return user_owner(user.id) if user else device_id


def optional_owner_key(user: OptionalUser, device_id: OptionalDeviceId = None) -> str | None:
    return user_owner(user.id) if user else device_id


def quota_owner(
    user: OptionalUser, client: ClientAddress, device_id: OptionalDeviceId = None
) -> str:
    """Whose daily AI limit a new generation counts against: the account, else the device, else
    the address (a client that sends neither)."""
    if user is not None:
        return user_owner(user.id)
    return device_id or f"ip:{client}"


CurrentUser = Annotated[UserRow, Depends(current_user)]
QuotaOwner = Annotated[str, Depends(quota_owner)]
# Whose lists a request is about (app/domain/owners.py).
OwnerKey = Annotated[str, Depends(owner_key)]
OptionalOwnerKey = Annotated[str | None, Depends(optional_owner_key)]
SymbolDep = Annotated[Symbol, Depends(symbol_path)]
SettingsDep = Annotated[Settings, Depends(get_settings_dep)]
RegistryDep = Annotated[ProviderRegistry, Depends(get_registry)]
PriceServiceDep = Annotated[PriceService, Depends(get_price_service)]
IndicatorServiceDep = Annotated[IndicatorService, Depends(get_indicator_service)]
FundProfileServiceDep = Annotated[FundProfileService, Depends(get_fund_profile_service)]
FundBenchmarkServiceDep = Annotated[FundBenchmarkService, Depends(get_fund_benchmark_service)]
FundamentalsServiceDep = Annotated[FundamentalsService, Depends(get_fundamentals_service)]
NewsServiceDep = Annotated[NewsService, Depends(get_news_service)]
NewsRepositoryDep = Annotated[NewsRepository, Depends(get_news_repository)]
AnalysisServiceDep = Annotated[AnalysisService, Depends(get_analysis_service)]
WatchlistServiceDep = Annotated[WatchlistService, Depends(get_watchlist_service)]
PortfolioServiceDep = Annotated[PortfolioService, Depends(get_portfolio_service)]
TransactionServiceDep = Annotated[TransactionService, Depends(get_transaction_service)]
PerformanceServiceDep = Annotated[PerformanceService, Depends(get_performance_service)]
PortfolioHealthServiceDep = Annotated[PortfolioHealthService, Depends(get_portfolio_health_service)]
RadarServiceDep = Annotated[RadarService, Depends(get_radar_service)]
AuditServiceDep = Annotated[AuditService, Depends(get_audit_service)]
AlertServiceDep = Annotated[AlertService, Depends(get_alert_service)]
PriceAlertServiceDep = Annotated[PriceAlertService, Depends(get_price_alert_service)]
DigestServiceDep = Annotated[DigestService, Depends(get_digest_service)]
BackupServiceDep = Annotated[BackupService, Depends(get_backup_service)]
DirectoryServiceDep = Annotated[DirectoryService, Depends(get_directory_service)]
RatesServiceDep = Annotated[RatesService, Depends(get_rates_service)]
SearchServiceDep = Annotated[AssetSearchService, Depends(get_search_service)]
BreakingServiceDep = Annotated[BreakingService, Depends(get_breaking_service)]
WatchlistSummaryServiceDep = Annotated[
    WatchlistSummaryService, Depends(get_watchlist_summary_service)
]
