"""Scheduler job: keeps prices of every followed symbol (watchlists, portfolios) warm."""

import asyncio
from collections.abc import Awaitable, Callable
from datetime import datetime

import structlog

from app.core.errors import AppError, RateLimitedError
from app.domain.market_hours import price_refresh_due
from app.domain.symbols import Symbol
from app.schemas.common import Interval
from app.services.price_service import PriceService

log = structlog.get_logger(__name__)

REFRESH_CONCURRENCY = 4


class WatchlistRefresher:
    def __init__(
        self,
        followed: Callable[[], Awaitable[list[Symbol]]],
        *,
        prices: PriceService,
        clock: Callable[[], datetime],
    ) -> None:
        self._followed = followed
        self._prices = prices
        self._clock = clock
        self._refreshed_at: dict[str, datetime] = {}

    async def run(self) -> int:
        """Refreshes due prices; returns how many succeeded. Stops when a provider throttles us."""
        symbols = await self._followed()
        watched = {s.canonical for s in symbols}
        self._refreshed_at = {k: v for k, v in self._refreshed_at.items() if k in watched}
        now = self._clock()
        due = [
            s
            for s in symbols
            if price_refresh_due(s.market, now, self._refreshed_at.get(s.canonical))
        ]
        sem = asyncio.Semaphore(REFRESH_CONCURRENCY)
        throttled: set[str] = set()  # providers that asked us to slow down

        async def refresh(symbol: Symbol) -> bool:
            async with sem:
                try:
                    provider = self._prices.provider_name(symbol, Interval.D1)
                    if provider in throttled:
                        return False
                    await self._prices.get_recent(symbol, refresh=True)
                except RateLimitedError:
                    throttled.add(provider)
                    return False
                except AppError as exc:
                    log.info("price_refresh_failed", symbol=symbol.canonical, code=exc.code)
                    return False
            self._refreshed_at[symbol.canonical] = self._clock()
            return True

        done = sum(await asyncio.gather(*(refresh(s) for s in due)))
        log.info(
            "watchlist_refreshed",
            watched=len(symbols),
            due=len(due),
            refreshed=done,
            throttled=sorted(throttled),
        )
        return done
