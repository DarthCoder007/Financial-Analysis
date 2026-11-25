"""Closes of many assets in one request (market directory, exchange rates)."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol

from app.domain.symbols import Symbol

# Currencies in TRY; metals in USD per troy ounce.
RATE_CODES = ("USD", "EUR", "GBP", "CHF", "XAU", "XAG")


@dataclass(frozen=True, slots=True)
class BulkSeries:
    """About six months of daily closes, oldest first. The last one is the current price."""

    closes: tuple[tuple[date, float], ...]  # never empty
    at: datetime  # time of the last price
    currency: str | None
    volume: int | None
    source: str

    @property
    def price(self) -> float:
        return self.closes[-1][1]

    @property
    def change_1d(self) -> float | None:
        return self.price / self.closes[-2][1] - 1 if len(self.closes) > 1 else None


class BulkQuotes(Protocol):
    """Raises RateLimitedError or ProviderUnavailableError. What the source does not know is
    missing in the answer."""

    batch_size: int

    async def stocks(self, symbols: Sequence[Symbol]) -> dict[Symbol, BulkSeries]: ...

    async def rates(self) -> dict[str, BulkSeries]:
        """By RATE_CODES."""
        ...
