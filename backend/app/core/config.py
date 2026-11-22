"""Application settings, loaded from environment variables and optional .env files."""

from enum import StrEnum
from functools import lru_cache

from pydantic import Field, SecretStr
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
    app_version: str = "0.1.0"
    app_env: AppEnv = AppEnv.DEVELOPMENT
    log_level: str = "INFO"
    cors_origins: str = Field(
        default="http://localhost:8081",
        description="Comma-separated list of allowed CORS origins.",
    )

    price_provider: str = "yfinance"
    price_cache_ttl_seconds: int = Field(default=900, ge=0)
    provider_timeout_seconds: float = Field(default=20.0, gt=0)

    anthropic_api_key: SecretStr | None = None
    eodhd_api_key: SecretStr | None = None

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def is_production(self) -> bool:
        return self.app_env is AppEnv.PRODUCTION


@lru_cache
def get_settings() -> Settings:
    return Settings()
