"""Resolves which provider serves a symbol. Swapping to EODHD/licensed data happens here."""

import httpx

from app.core.config import Settings
from app.core.errors import MarketNotSupportedError
from app.domain.symbols import Symbol
from app.providers.base import PriceProvider
from app.providers.tefas_provider import TefasFundProvider
from app.providers.yfinance_provider import YFinancePriceProvider
from app.schemas.common import Interval


class ProviderRegistry:
    def __init__(self, price_providers: list[PriceProvider]) -> None:
        self._price = price_providers

    @property
    def price_providers(self) -> list[PriceProvider]:
        return list(self._price)

    def price_provider_for(self, symbol: Symbol, interval: Interval) -> PriceProvider:
        for provider in self._price:
            if provider.supports(symbol, interval):
                return provider
        raise MarketNotSupportedError(
            f"No price provider configured for {symbol.market.value} ({interval.value})",
            details={
                "market": symbol.market.value,
                "configured": {p.name: sorted(m.value for m in p.markets) for p in self._price},
            },
        )


def build_registry(settings: Settings, http_client: httpx.AsyncClient) -> ProviderRegistry:
    providers: list[PriceProvider] = []
    if settings.price_provider == "yfinance":
        providers.append(
            YFinancePriceProvider(
                timeout_seconds=settings.provider_timeout_seconds,
                attempts=settings.http_retry_attempts,
            )
        )
    if settings.fund_provider == "tefas":
        providers.append(
            TefasFundProvider(
                http_client,
                attempts=settings.http_retry_attempts,
                backoff_seconds=settings.http_backoff_seconds,
            )
        )
    # EODHD / licensed adapters are appended here.
    return ProviderRegistry(providers)
