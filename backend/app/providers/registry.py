"""Resolves which provider serves a symbol, and falls back when the first choice cannot."""

from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from typing import ClassVar, Protocol, runtime_checkable

import httpx
import structlog

from app.core.config import Settings
from app.core.errors import (
    AppError,
    MarketNotSupportedError,
    ProviderUnavailableError,
    RateLimitedError,
    SymbolNotFoundError,
)
from app.domain.market_hours import is_open, local_date, session_date
from app.domain.symbols import Symbol
from app.providers.base import PriceFrame, PriceProvider
from app.providers.eodhd import EodhdClient, EodhdPriceProvider
from app.providers.tefas_provider import TefasFundProvider
from app.providers.twelve_data import TwelveDataPriceProvider
from app.providers.yfinance_provider import YFinancePriceProvider
from app.schemas.common import Interval, Market

log = structlog.get_logger(__name__)

Clock = Callable[[], datetime]

HISTORY_TOLERANCE = timedelta(days=30)
OPENING_GRACE = timedelta(minutes=45)  # delayed feeds start late
HOURLY_MAX_LAG = timedelta(hours=2, minutes=30)  # bars are stamped at their start


def utc_now() -> datetime:
    return datetime.now(UTC)


@runtime_checkable
class Pausable(Protocol):
    @property
    def available(self) -> bool: ...


@runtime_checkable
class Metered(Protocol):
    """A provider with a request quota that background scans must not use up."""

    metered: ClassVar[bool]


def is_available(provider: PriceProvider) -> bool:
    """False while a provider is paused after a quota, key or network error."""
    return provider.available if isinstance(provider, Pausable) else True


class ProviderChain:
    """A PriceProvider that asks the next provider when one fails or returns incomplete data."""

    def __init__(self, providers: list[PriceProvider], *, clock: Clock = utc_now) -> None:
        self._providers = providers
        self._clock = clock
        self.name = ">".join(p.name for p in providers)

    @property
    def markets(self) -> frozenset[Market]:
        return frozenset[Market]().union(*(p.markets for p in self._providers))

    def supports(self, symbol: Symbol, interval: Interval) -> bool:
        return any(p.supports(symbol, interval) for p in self._providers)

    def provider_symbol(self, symbol: Symbol) -> str:
        return self._providers[0].provider_symbol(symbol)

    @property
    def available(self) -> bool:
        """Whether the preferred provider can be asked (it is not paused)."""
        return is_available(self._providers[0])

    async def get_bars(
        self, symbol: Symbol, interval: Interval, start: date, end: date
    ) -> PriceFrame:
        best: tuple[int, PriceFrame] | None = None
        error: AppError | None = None
        recovers = False  # what the preferred provider lacks is a matter of minutes
        for provider in self._providers:
            preferred = provider is self._providers[0]
            try:
                frame = await provider.get_bars(symbol, interval, start, end)
            except (ProviderUnavailableError, RateLimitedError, SymbolNotFoundError) as exc:
                _log(provider, symbol, exc.message)
                error = exc
                # A refused symbol pauses only itself, and stays refused.
                recovers |= preferred and not is_available(provider)
                continue
            except AppError:
                raise  # a problem of the request itself: every provider would refuse it
            except Exception as exc:  # malformed data must not reach the user as a 500
                _log(provider, symbol, type(exc).__name__)
                error = ProviderUnavailableError(
                    f"{provider.name} returned unusable data", details={"provider": provider.name}
                )
                continue
            gaps = self._gaps(frame, interval, start, end)
            if not preferred:
                frame = replace(frame, provisional=recovers)
            if not gaps:
                return frame
            _log(provider, symbol, "incomplete: " + ", ".join(gaps))
            recovers |= preferred and gaps == ["session"]
            if best is None or len(gaps) < best[0]:  # ties: the earlier provider
                best = len(gaps), frame
        if best is not None:
            return best[1]
        raise error or ProviderUnavailableError("No price provider answered")

    def _gaps(self, frame: PriceFrame, interval: Interval, start: date, end: date) -> list[str]:
        """What the frame lacks: a plan's history limit, or the session in progress."""
        if frame.bars.empty:
            return ["bars", "history", "session"]
        gaps = []
        first, last = frame.bars.index[0], frame.bars.index[-1]
        if first.date() > start + HISTORY_TOLERANCE:
            gaps.append("history")
        now, market = self._clock(), frame.symbol.market
        today = session_date(market, now)
        if today is None or today > end:
            return gaps
        match interval:
            case Interval.M5 | Interval.M15:
                started = is_open(market, now - OPENING_GRACE)
                missing = local_date(market, last.to_pydatetime()) < today
            case Interval.H1:
                started = is_open(market, now - HOURLY_MAX_LAG)
                missing = now - last > HOURLY_MAX_LAG
            case Interval.D1:
                started = is_open(market, now - OPENING_GRACE)
                missing = last.date() < today
            case Interval.W1:
                started = is_open(market, now - OPENING_GRACE)
                missing = last.date() < today - timedelta(days=today.weekday())
        if started and missing:
            gaps.append("session")
        return gaps


def _log(provider: PriceProvider, symbol: Symbol, reason: str) -> None:
    log.info("provider_passed", provider=provider.name, symbol=symbol.canonical, reason=reason)


class ProviderRegistry:
    """`price_providers` in order of preference."""

    def __init__(self, price_providers: list[PriceProvider], *, clock: Clock = utc_now) -> None:
        self._price = price_providers
        self._clock = clock

    @property
    def price_providers(self) -> list[PriceProvider]:
        return list(self._price)

    @staticmethod
    def is_available(provider: PriceProvider) -> bool:
        return is_available(provider)

    def price_provider_for(
        self, symbol: Symbol, interval: Interval, *, bulk: bool = False
    ) -> PriceProvider:
        """`bulk`: for background scans of many symbols; skips metered providers if possible."""
        found = [p for p in self._price if p.supports(symbol, interval)]
        if bulk:
            found = [p for p in found if not isinstance(p, Metered)] or found
        if not found:
            raise MarketNotSupportedError(
                f"No price provider configured for {symbol.market.value} ({interval.value})",
                details={
                    "market": symbol.market.value,
                    "configured": {p.name: sorted(m.value for m in p.markets) for p in self._price},
                },
            )
        return found[0] if len(found) == 1 else ProviderChain(found, clock=self._clock)


def build_eodhd_client(settings: Settings, http_client: httpx.AsyncClient) -> EodhdClient | None:
    if not settings.eodhd_api_key:
        return None
    return EodhdClient(
        http_client,
        api_key=settings.eodhd_api_key.get_secret_value(),
        timeout_seconds=settings.primary_provider_timeout_seconds,
        backoff_seconds=settings.http_backoff_seconds,
        bist_exchange=settings.eodhd_bist_exchange.strip().upper(),
    )


def build_registry(
    settings: Settings,
    http_client: httpx.AsyncClient,
    *,
    eodhd: EodhdClient | None = None,
    clock: Clock = utc_now,
) -> ProviderRegistry:
    """`eodhd` is shared with the news collector, so both see the same quota pauses."""
    providers: list[PriceProvider] = []
    choice = settings.primary_market_provider
    twelve_key = settings.twelve_data_api_key
    # auto prefers Twelve Data: its US feed is real time, EODHD's is delayed.
    if choice in ("auto", "twelve_data") and twelve_key:
        providers.append(
            TwelveDataPriceProvider(
                http_client,
                api_key=twelve_key.get_secret_value(),
                timeout_seconds=settings.primary_provider_timeout_seconds,
                backoff_seconds=settings.http_backoff_seconds,
            )
        )
    elif choice in ("auto", "eodhd") and eodhd is not None:
        providers.append(EodhdPriceProvider(eodhd, clock=clock))
    elif choice in ("eodhd", "twelve_data"):
        log.warning("primary_provider_without_key", provider=choice, using="yfinance")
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
    return ProviderRegistry(providers, clock=clock)
