"""Last price, daily change and one-word chart status for lists of assets."""

import asyncio
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from app.analysis.status import technical_status
from app.core.errors import AppError, ErrorCode
from app.domain.symbols import Symbol
from app.schemas.common import TechnicalStatus
from app.schemas.watchlist import WatchlistQuote
from app.services.price_service import PriceService, price_decimals

QUOTE_CONCURRENCY = 8
# A slow provider costs its own rows, never the whole list (the app gives up after 45 s).
QUOTE_BUDGET_SECONDS = 12.0
STATUS_MAX_AGE = timedelta(days=12)  # longer than any holiday: a halted asset has no trend


@dataclass(frozen=True, slots=True)
class MarketView:
    name: str | None = None
    quote: WatchlistQuote | None = None
    status: TechnicalStatus | None = None
    error: str | None = None


class QuoteBoard:
    def __init__(self, prices: PriceService, *, clock: Callable[[], datetime]) -> None:
        self._prices = prices
        self._clock = clock

    async def load(self, symbols: Sequence[Symbol]) -> dict[str, MarketView]:
        """One view per canonical symbol, within the time budget."""
        sem = asyncio.Semaphore(QUOTE_CONCURRENCY)
        deadline = asyncio.get_running_loop().time() + QUOTE_BUDGET_SECONDS

        async def view(symbol: Symbol) -> MarketView:
            try:
                async with asyncio.timeout_at(deadline), sem:
                    return await self._view(symbol)
            except TimeoutError:
                return MarketView(error=ErrorCode.PROVIDER_UNAVAILABLE.value)

        views = await asyncio.gather(*(view(s) for s in symbols))
        return {s.canonical: v for s, v in zip(symbols, views, strict=True)}

    async def _view(self, symbol: Symbol) -> MarketView:
        try:
            frame = await self._prices.get_recent(symbol)
        except AppError as exc:
            return MarketView(error=exc.code.value)
        bars = frame.bars.dropna(subset=["close"])
        if bars.empty:
            return MarketView(name=frame.name, error="NO_DATA")
        close = bars["close"]
        d = price_decimals(frame)
        last = float(close.iloc[-1])
        prev = float(close.iloc[-2]) if len(close) > 1 else math.nan
        change = last / prev - 1 if math.isfinite(prev) and prev else None
        data_as_of = close.index[-1].to_pydatetime()
        fresh = self._clock() - data_as_of <= STATUS_MAX_AGE
        return MarketView(
            name=frame.name,
            quote=WatchlistQuote(
                last_price=round(last, d),
                change_1d=None if change is None else round(change, 6),
                currency=frame.currency,
                data_as_of=data_as_of,
            ),
            status=technical_status(bars) if fresh else None,
        )
