"""Provider contracts. Services depend on these Protocols, never on concrete adapters."""

from dataclasses import dataclass
from datetime import date
from typing import Protocol, runtime_checkable

import pandas as pd

from app.domain.symbols import Symbol
from app.schemas.common import Interval, Market

OHLCV_COLUMNS = ("open", "high", "low", "close", "volume")


@dataclass(frozen=True, slots=True)
class PriceFrame:
    """Normalized OHLCV data returned by every price provider.

    `bars`: DatetimeIndex in UTC, ascending, unique; float columns OHLCV_COLUMNS (volume may be
    NaN). Daily/weekly bars are stamped at 00:00 UTC of the exchange-local session date.
    """

    symbol: Symbol
    provider_symbol: str
    bars: pd.DataFrame
    currency: str | None
    exchange_timezone: str | None
    source: str
    delayed_minutes: int | None
    adjusted: bool


@runtime_checkable
class PriceProvider(Protocol):
    name: str

    @property
    def markets(self) -> frozenset[Market]: ...

    def supports(self, symbol: Symbol, interval: Interval) -> bool: ...

    def provider_symbol(self, symbol: Symbol) -> str: ...

    async def get_bars(
        self, symbol: Symbol, interval: Interval, start: date, end: date
    ) -> PriceFrame:
        """Bars with session dates in [start, end] (inclusive).

        Raises SymbolNotFoundError, ProviderUnavailableError or RateLimitedError.
        """
        ...
