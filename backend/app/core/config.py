"""Application settings, loaded from environment variables and optional .env files."""

from enum import StrEnum
from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class AppEnv(StrEnum):
    DEVELOPMENT = "development"
    TEST = "test"
    PRODUCTION = "production"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=("../.env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "finance-backend"
    app_version: str = "0.2.0"
    app_env: AppEnv = AppEnv.DEVELOPMENT
    log_level: str = "INFO"
    cors_origins: str = Field(
        default="http://localhost:8081",
        description="Comma-separated list of allowed CORS origins.",
    )

    # ── Inbound rate limits (per client address) ────────
    rate_limit_per_minute: int = Field(default=300, ge=1)
    rate_limit_analysis_per_minute: int = Field(
        default=20, ge=1, description="Analysis requests (each may call the LLM)."
    )

    # ── Accounts (optional: guests use X-Device-Id) ──────
    auth_jwt_secret: SecretStr | None = Field(
        default=None,
        description="Signs access tokens (min. 32 characters). Empty: a new one at every start.",
    )
    auth_access_token_minutes: int = Field(default=15, ge=1, le=60)
    auth_refresh_token_days: int = Field(
        default=30, ge=1, le=365, description="A session ends when it is unused for so long."
    )
    auth_refresh_grace_seconds: int = Field(
        default=30,
        ge=0,
        le=120,
        description="A refresh token may be repeated for so long: its answer can get lost.",
    )
    auth_argon2_memory_kib: int = Field(default=65_536, ge=1_024, le=1_048_576)
    auth_rate_limit_ip_per_minute: int = Field(
        default=20, ge=1, description="Sign-in and sign-up attempts per client address."
    )
    auth_rate_limit_register_per_hour: int = Field(
        default=30, ge=1, description="Sign-ups per client address (mobile networks share one)."
    )
    auth_rate_limit_email_attempts: int = Field(
        default=10, ge=1, description="Failed attempts per e-mail and address in 15 minutes."
    )

    # ── Market data ──────────────────────────────────────
    primary_market_provider: Literal["auto", "eodhd", "twelve_data", "yfinance"] = Field(
        default="auto",
        description="First price source for US equities; without its key yfinance is used.",
    )
    fund_provider: str = "tefas"
    price_cache_ttl_seconds: int = Field(default=900, ge=0)
    price_realtime_ttl_seconds: int = Field(
        default=60, ge=10, description="Cache time of a real-time feed while its market is open."
    )
    primary_provider_timeout_seconds: float = Field(
        default=6.0, gt=0, description="Per request; afterwards the fallback provider answers."
    )
    eodhd_bist_exchange: str = Field(
        default="", description="EODHD exchange code of Borsa Istanbul, if the account has one."
    )
    price_refresh_minutes: int = Field(
        default=10, ge=1, description="Background refresh of watched symbols (market hours)."
    )
    provider_timeout_seconds: float = Field(default=20.0, gt=0)
    fx_cache_ttl_seconds: int = Field(
        default=3600, ge=60, description="TCMB publishes one rate per working day (15:30)."
    )
    fx_rates_cache_ttl_seconds: int = Field(
        default=60, ge=15, description="Live rates and metals of /fx/rates."
    )
    directory_price_ttl_seconds: int = Field(
        default=900, ge=60, description="Directory prices while a market trades."
    )
    directory_refresh_minutes: int = Field(
        default=30, ge=0, description="Background refresh of the directory; 0: on demand only."
    )
    fundamentals_cache_ttl_seconds: int = Field(
        default=6 * 3600, ge=600, description="Key figures of BIST companies (previous close)."
    )
    fund_profile_cache_ttl_seconds: int = Field(
        default=6 * 3600, ge=600, description="TEFAS fund pages (allocation, size, risk value)."
    )

    # ── Outbound HTTP (TEFAS, KAP, RSS, TCMB, İş Yatırım) ─
    http_user_agent: str = "Mozilla/5.0 (compatible; finance-app/0.2; +research)"
    http_timeout_seconds: float = Field(default=15.0, gt=0)
    http_retry_attempts: int = Field(default=3, ge=1, le=6)
    http_backoff_seconds: float = Field(default=0.5, ge=0)
    kap_min_interval_seconds: float = Field(default=1.0, ge=0)

    # ── Database ─────────────────────────────────────────
    database_url: str = "sqlite+aiosqlite:///./dev.db"
    db_init: Literal["alembic", "create_all", "off"] = Field(
        default="alembic",
        description="Schema setup at startup: migrations, create_all (tests) or nothing.",
    )

    # ── News pipeline ────────────────────────────────────
    scheduler_enabled: bool = True
    news_poll_minutes: int = Field(default=10, ge=1)
    news_symbol_refresh_minutes: int = Field(default=15, ge=1)
    news_tracked_symbols: str = Field(
        default="BIST:THYAO,NASDAQ:AAPL",
        description="Symbols refreshed by the scheduler (plus symbols requested via the API).",
    )
    eodhd_news_minutes: int = Field(
        default=60, ge=5, description="EODHD news refresh per symbol (10 API calls each)."
    )
    news_symbol_lookback_days: int = Field(default=30, ge=1, le=90)
    news_retention_days: int = Field(default=90, ge=7)
    news_on_demand_timeout_seconds: float = Field(default=10.0, gt=0)

    # ── KAP disclosure bodies and PDF attachments ────────
    # Followed, held or requested BIST stocks first, then important disclosures of BIST 30 and of
    # stocks with an open high-priority radar signal.
    kap_detail_enabled: bool = True
    kap_detail_poll_minutes: int = Field(default=10, ge=1)
    kap_detail_max_per_run: int = Field(
        default=20, ge=1, le=200, description="Disclosure pages read per scheduler run."
    )
    kap_detail_on_demand: int = Field(
        default=4, ge=0, le=20, description="Disclosure pages read before an analysis."
    )
    kap_detail_lookback_days: int = Field(default=14, ge=1, le=90)
    kap_detail_max_attempts: int = Field(default=3, ge=1, le=10)
    kap_detail_radar_universe: bool = True
    kap_detail_max_per_hour: int = Field(
        default=60, ge=1, description="Disclosure pages the scheduler may request per hour."
    )
    kap_detail_max_per_day: int = Field(
        default=400, ge=1, description="Disclosure pages the scheduler may request in 24 hours."
    )
    kap_attachment_enabled: bool = True
    kap_attachment_max_bytes: int = Field(default=5_000_000, ge=10_000)
    kap_attachment_max_pages: int = Field(default=4, ge=1, le=20)
    kap_attachment_timeout_seconds: float = Field(
        default=20.0, gt=0, description="Download of one PDF; the same limit applies to parsing it."
    )
    kap_attachment_max_per_hour: int = Field(default=20, ge=0)
    kap_attachment_max_per_day: int = Field(default=120, ge=0)

    # ── LLM (sentiment + analysis narrative) ─────────────
    llm_model_sentiment: str = "claude-haiku-5-5"
    llm_model_analysis: str = "claude-sonnet-5-5"
    llm_timeout_seconds: float = Field(default=60.0, gt=0)
    llm_max_retries: int = Field(default=2, ge=0, le=5)
    llm_daily_budget_usd: float = Field(
        default=2.0, ge=0, description="Estimated cost per Turkish calendar day; 0 = no calls."
    )
    llm_daily_max_calls: int = Field(
        default=600, ge=0, description="LLM calls per Turkish calendar day; 0 = no calls."
    )
    llm_per_user_daily_limit: int = Field(
        default=12,
        ge=0,
        description="New AI reports and summaries per account/device and Turkish calendar day; "
        "0 = no personal limit.",
    )
    sentiment_enabled: bool = True
    sentiment_batch_size: int = Field(default=12, ge=1, le=40)
    sentiment_max_items_per_run: int = Field(default=120, ge=1, le=2000)
    sentiment_max_attempts: int = Field(default=3, ge=1, le=10)
    sentiment_poll_minutes: int = Field(default=5, ge=1)

    # ── Analysis ─────────────────────────────────────────
    analysis_cache_ttl_seconds: int = Field(default=1800, ge=0)
    analysis_fallback_cache_ttl_seconds: int = Field(
        default=300, ge=0, description="Shorter TTL when the LLM failed temporarily."
    )
    analysis_retention_days: int = Field(
        default=365, ge=7, description="Stored analysis reports older than this are deleted."
    )
    analysis_llm_enabled: bool = True
    analysis_on_demand_timeout_seconds: float = Field(
        default=30.0, gt=0, description="Budget for news refresh + sentiment before analysis."
    )
    watchlist_max_items: int = Field(default=50, ge=1, le=500)
    portfolio_max_items: int = Field(default=100, ge=1, le=500)

    price_alerts_max_items: int = Field(
        default=50, ge=1, le=500, description="Alerts one device can have waiting."
    )

    # ── Morning digest (working days 09:30 Europe/Istanbul) ─
    digest_enabled: bool = True
    digest_llm_enabled: bool = True
    digest_llm_max_per_run: int = Field(
        default=20, ge=0, le=200, description="LLM texts per run (one per distinct asset list)."
    )

    # ── Watchlist news summary (floating button on the home screen) ─
    watchlist_summary_llm_enabled: bool = True
    watchlist_summary_cache_ttl_seconds: int = Field(default=1200, ge=60, le=7200)
    watchlist_summary_llm_max_per_day: int = Field(
        default=150, ge=0, le=5000, description="Haiku texts per day for all lists together."
    )

    # ── Macro agenda (context of analysis reports) ───────
    macro_enabled: bool = True
    macro_llm_enabled: bool = True
    macro_refresh_minutes: int = Field(default=30, ge=5)
    macro_llm_max_per_day: int = Field(
        default=6, ge=0, le=48, description="Texts per day: on new closes and new decisions."
    )
    macro_retention_days: int = Field(default=90, ge=7)

    # ── Signal radar ─────────────────────────────────────
    radar_enabled: bool = True
    radar_scan_minutes: int = Field(
        default=15, ge=5, description="Scan interval; prices are only loaded while a market trades."
    )
    radar_llm_enabled: bool = True
    radar_llm_max_per_run: int = Field(
        default=24, ge=0, le=200, description="Summaries written by the LLM per scan."
    )
    radar_retention_days: int = Field(
        default=365, ge=7, description="Ended radar signals older than this are deleted."
    )

    # ── Secrets ──────────────────────────────────────────
    anthropic_api_key: SecretStr | None = None
    eodhd_api_key: SecretStr | None = None
    twelve_data_api_key: SecretStr | None = None

    @field_validator("auth_jwt_secret")
    @classmethod
    def _strong_secret(cls, value: SecretStr | None) -> SecretStr | None:
        if value is None or not value.get_secret_value().strip():
            return None
        if len(value.get_secret_value()) < 32:
            raise ValueError("AUTH_JWT_SECRET needs at least 32 characters")
        return value

    @field_validator("primary_market_provider", mode="before")
    @classmethod
    def _blank_is_auto(cls, value: object) -> object:
        return (value.strip().lower() or "auto") if isinstance(value, str) else value

    @property
    def cors_origin_list(self) -> list[str]:
        return _split_csv(self.cors_origins)

    @property
    def tracked_symbol_list(self) -> list[str]:
        return _split_csv(self.news_tracked_symbols)

    @property
    def is_production(self) -> bool:
        return self.app_env is AppEnv.PRODUCTION


def _split_csv(value: str) -> list[str]:
    return [v.strip() for v in value.split(",") if v.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
