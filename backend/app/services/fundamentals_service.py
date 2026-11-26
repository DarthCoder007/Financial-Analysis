"""Key figures of BIST companies: İş Yatırım's page first, Yahoo Finance when it has none."""

from datetime import datetime, timedelta
from typing import get_args

from app.core.cache import AsyncTTLCache, LastGood
from app.core.disclaimer import get_disclaimer
from app.core.errors import MarketNotSupportedError, ProviderUnavailableError
from app.domain.symbols import Symbol
from app.providers.base import CURRENCY, SOURCE_LABEL
from app.providers.isyatirim import CompanyRatios, IsYatirimClient
from app.providers.yfinance_fundamentals import YFinanceFundamentals
from app.schemas.common import Market
from app.schemas.fundamentals import Fundamentals, Ratio
from app.services.price_service import Clock

MAX_AGE = timedelta(days=3)  # later the prices behind the ratios are too old
PAGE_BUDGET_SECONDS = 15.0  # then Yahoo answers (the app gives up after 45 s)


class FundamentalsService:
    def __init__(
        self,
        page: IsYatirimClient,
        fallback: YFinanceFundamentals,
        *,
        ttl_seconds: int,
        clock: Clock,
    ) -> None:
        self._page: LastGood[dict[str, CompanyRatios]] = LastGood(
            page.companies, ttl=timedelta(seconds=ttl_seconds), max_age=MAX_AGE, clock=clock
        )
        self._fallback = fallback
        self._single: AsyncTTLCache[tuple[CompanyRatios, datetime]] = AsyncTTLCache(
            maxsize=256, ttl_seconds=ttl_seconds
        )
        self._clock = clock

    async def get(self, symbol: Symbol) -> Fundamentals:
        if symbol.market is not Market.BIST:
            raise MarketNotSupportedError("Key figures are only available for BIST companies")
        try:
            companies, at = await self._page.get(PAGE_BUDGET_SECONDS)
        except ProviderUnavailableError:
            pass
        else:
            if symbol.code in companies:
                return _fundamentals(symbol, companies[symbol.code], "isyatirim", at)

        async def load() -> tuple[CompanyRatios, datetime]:
            return await self._fallback.company(symbol), self._clock()

        ratios, at = await self._single.get_or_set(symbol.canonical, load)
        return _fundamentals(symbol, ratios, "yfinance", at)


def _fundamentals(symbol: Symbol, r: CompanyRatios, source: str, at: datetime) -> Fundamentals:
    ratios: tuple[Ratio, ...] = get_args(Ratio)
    return Fundamentals(
        symbol=symbol.canonical,
        currency=CURRENCY[symbol.market],
        price=r.close,
        market_cap=r.market_cap,
        pe=r.pe,
        pb=r.pb,
        not_meaningful=[k for k in ratios if k in r.not_meaningful],
        period=r.period,
        sector=r.sector,
        source=SOURCE_LABEL[source],
        fetched_at=at,
        disclaimer=get_disclaimer(),
    )
