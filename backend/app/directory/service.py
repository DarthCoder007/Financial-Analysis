"""Paged market directory. Prices come from batches and caches; no language model is involved."""

import asyncio
import math
import time
from collections.abc import Sequence
from datetime import datetime, timedelta

import structlog

from app.core.cache import AsyncTTLCache, LastGood
from app.core.disclaimer import get_disclaimer
from app.core.errors import AppError, ProviderUnavailableError, ValidationAppError
from app.core.language import Localized
from app.directory import text
from app.directory.board import SnapshotBoard
from app.directory.leveraged import BIST_LEVERAGE_INFO, LEVERAGED, RISK_WARNING
from app.directory.universe import Listing, bist_stocks, funds, leveraged_etfs, us_stocks
from app.domain.trend import from_fund_returns
from app.news.directory import BistDirectory
from app.news.normalize import fold
from app.news.service import NewsService
from app.providers.base import CURRENCY
from app.providers.bulk import BulkQuotes
from app.providers.tefas_provider import FundListing, FundPage, TefasFundList, TefasFundPages
from app.schemas.common import AssetType, Trend
from app.schemas.directory import (
    DirectoryCategory,
    DirectoryCoverage,
    DirectoryItem,
    DirectoryMarket,
    DirectoryNotice,
    DirectoryPage,
    DirectoryState,
    LeverageInfo,
    TrendFilter,
)
from app.schemas.fx import FxRateItem
from app.search import DIRECTORY_RETRY_SECONDS, score
from app.services.price_service import Clock
from app.services.rates_service import RatesService

log = structlog.get_logger(__name__)

PAGE_BUDGET_SECONDS = 6.0  # the rows of one page
SCAN_BUDGET_SECONDS = 9.0  # a trend filter needs all rows
FUND_LIST_TTL = timedelta(hours=6)
FUND_LIST_MAX_AGE = timedelta(days=3)
FUND_LIST_BUDGET_SECONDS = 12.0
FUND_PRICE_TTL = timedelta(hours=6)
FUND_PRICE_MAX_AGE = timedelta(days=3)
FUND_CONCURRENCY = 4

_STATE_TEXT = {"pending": text.PENDING, "unavailable": text.UNAVAILABLE}
RISK_TITLE = Localized("Yüksek risk", "High risk")
BIST_TITLE = Localized("BIST tarafında: VİOP ve varantlar", "On BIST: VİOP and warrants")


class DirectoryService:
    def __init__(
        self,
        *,
        news: NewsService,
        bulk: BulkQuotes,
        rates: RatesService,
        fund_list: TefasFundList,
        fund_pages: TefasFundPages,
        ttl_seconds: int,
        clock: Clock,
    ) -> None:
        self._news = news
        self._rates = rates
        self._fund_pages = fund_pages
        self._clock = clock
        self._board = SnapshotBoard(bulk, ttl=timedelta(seconds=ttl_seconds), clock=clock)
        self._fund_list: LastGood[list[FundListing]] = LastGood(
            fund_list.fetch, ttl=FUND_LIST_TTL, max_age=FUND_LIST_MAX_AGE, clock=clock
        )
        self._fund_prices: AsyncTTLCache[tuple[FundPage, datetime]] = AsyncTTLCache(
            maxsize=2048, ttl_seconds=FUND_PRICE_MAX_AGE.total_seconds()
        )
        self._fund_slots = asyncio.Semaphore(FUND_CONCURRENCY)
        self._fund_retry: dict[str, datetime] = {}
        self._fund_loads: set[asyncio.Task[None]] = set()
        self._bist: tuple[BistDirectory, tuple[Listing, ...]] | None = None
        self._dir_attempt = -math.inf
        self._dir_lock = asyncio.Lock()

    async def page(
        self,
        category: DirectoryCategory,
        *,
        market: DirectoryMarket | None = None,
        trend: TrendFilter = "all",
        q: str = "",
        page: int = 1,
        page_size: int = 25,
    ) -> DirectoryPage:
        if market is not None and category not in ("stocks", "leveraged"):
            raise ValidationAppError(
                "market only applies to the categories stocks and leveraged",
                details={"category": category},
            )
        wanted = None if trend == "all" else Trend(trend)
        start = (page - 1) * page_size
        if category == "fx":
            return await self._fx_page(wanted, q, page, page_size)
        if category == "funds":
            listings = search(funds((await self._fund_list.get(FUND_LIST_BUDGET_SECONDS))[0]), q)
            matching = [x for x in listings if wanted is None or fund_trend(x) is wanted]
            shown = matching[start : start + page_size]
            await self._load_fund_prices(shown)
            items = [self._fund_item(x) for x in shown]
            coverage = DirectoryCoverage(known=len(listings), total=len(listings))
        else:
            listings = search(await self._priced_listings(category, market), q)
            matching = await self._settle(listings, wanted, start, page_size)
            items = [self._priced_item(x) for x in matching[start : start + page_size]]
            traded = [x for x in listings if not self._board.untraded(x.symbol)]
            coverage = DirectoryCoverage(
                known=sum(self._board.get(x.symbol) is not None for x in traded), total=len(traded)
            )
        return DirectoryPage(
            category=category,
            items=items,
            page=page,
            page_size=page_size,
            total_items=len(matching),
            has_next=len(matching) > start + page_size,
            coverage=coverage,
            notices=notices(category, market),
            disclaimer=get_disclaimer(),
        )

    async def warm(self) -> None:
        """Loads everything that is due, so that lists and trend filters answer at once."""
        listings = [
            *await self._priced_listings("stocks", None),
            *await self._priced_listings("leveraged", None),
        ]
        await self._board.refresh([x.symbol for x in listings], None)
        try:
            await self._fund_list.get()
        except ProviderUnavailableError:
            log.warning("directory_funds_unavailable")
        known = sum(self._board.get(x.symbol) is not None for x in listings)
        log.info("directory_warmed", listed=len(listings), priced=known)

    async def aclose(self) -> None:
        await self._board.aclose()
        for task in self._fund_loads:
            task.cancel()
        await asyncio.gather(*self._fund_loads, return_exceptions=True)

    # ── Stocks and leveraged products ───────────────────

    async def _priced_listings(
        self, category: DirectoryCategory, market: DirectoryMarket | None
    ) -> tuple[Listing, ...]:
        if category == "leveraged":
            return () if market == "bist" else leveraged_etfs()
        bist = () if market == "us" else await self._bist_listings()
        return (*bist, *(() if market == "bist" else us_stocks()))

    async def _bist_listings(self) -> tuple[Listing, ...]:
        if not self._news.directory.companies:
            async with self._dir_lock:  # a second request waits for the download of the first
                waited = time.monotonic() - self._dir_attempt
                if not self._news.directory.companies and waited > DIRECTORY_RETRY_SECONDS:
                    # Best effort: a KAP outage leaves it empty.
                    await self._news.refresh_directory()
                    self._dir_attempt = time.monotonic()
        directory = self._news.directory
        if self._bist is None or self._bist[0] is not directory:
            self._bist = (directory, bist_stocks(directory))
        return self._bist[1]

    async def _settle(
        self, listings: Sequence[Listing], trend: Trend | None, start: int, size: int
    ) -> list[Listing]:
        """The matches, after the prices this page needs were loaded."""

        def matches() -> list[Listing]:
            return [
                x
                for x in listings
                if not self._board.untraded(x.symbol) and (trend is None or self._trend(x) is trend)
            ]

        if trend is not None:
            # Known rows that only have to be refreshed do not hold up the answer.
            complete = all(self._board.known(x.symbol) for x in listings)
            await self._board.refresh(
                [x.symbol for x in listings], 0 if complete else SCAN_BUDGET_SECONDS
            )
            return matches()
        deadline = time.monotonic() + PAGE_BUDGET_SECONDS
        while True:
            found = matches()
            shown = found[start : start + size]
            unknown = [x for x in shown if not self._board.known(x.symbol)]
            left = deadline - time.monotonic()
            if not unknown or left <= 0 or self._board.paused():
                # Prices already on the board are shown as they are, renewed in the background.
                await self._board.refresh([x.symbol for x in shown], 0)
                return found
            # Loading may show that some are not traded: their places are filled, and loaded too.
            await self._board.refresh([x.symbol for x in shown], left)

    def _trend(self, listing: Listing) -> Trend | None:
        row = self._board.get(listing.symbol)
        return row.trend if row else None

    def _priced_item(self, listing: Listing) -> DirectoryItem:
        row = self._board.get(listing.symbol)
        symbol = listing.symbol
        etf = LEVERAGED.get(symbol.canonical) if listing.asset_type is AssetType.ETF else None
        state: DirectoryState = "ready"
        if row is None:
            state = "unavailable" if self._board.paused() else "pending"
        currency = row.currency if row else None
        return DirectoryItem(
            symbol=symbol.canonical,
            market=symbol.market.value,
            code=symbol.code,
            name=listing.name,
            asset_type=listing.asset_type,
            price=round(row.price, 4 if row.price < 1 else 2) if row else None,
            currency=currency or CURRENCY[symbol.market],
            change_1d=_ratio(row.change_1d) if row else None,
            volume=row.volume if row else None,
            data_as_of=row.at if row else None,
            trend=row.trend if row else None,
            summary=(row.summary if row else _STATE_TEXT[state]).get(),
            leverage=LeverageInfo(
                factor=etf.factor, side=etf.side, label=etf.label, description=etf.description
            )
            if etf
            else None,
            detail_available=True,
            state=state,
        )

    # ── Funds ───────────────────────────────────────────

    async def _load_fund_prices(self, listings: Sequence[Listing]) -> None:
        now = self._clock()
        due = [
            x
            for x in listings
            if not self._fresh(self._fund_prices.peek(x.code))
            and self._fund_retry.get(x.code, now) <= now
        ]
        if not due:
            return
        tasks = [asyncio.create_task(self._load_fund_price(x)) for x in due]
        for task in tasks:
            self._fund_loads.add(task)
            task.add_done_callback(self._fund_loads.discard)
        missing = any(self._fund_prices.peek(x.code) is None for x in due)
        await asyncio.wait(tasks, timeout=PAGE_BUDGET_SECONDS if missing else 0)

    def _fresh(self, value: tuple[FundPage, datetime] | None) -> bool:
        return value is not None and self._clock() - value[1] < FUND_PRICE_TTL

    async def _load_fund_price(self, listing: Listing) -> None:
        async def load() -> tuple[FundPage, datetime]:
            async with self._fund_slots:
                return await self._fund_pages.fetch(listing.symbol), self._clock()

        try:
            await self._fund_prices.refresh(listing.code, load)
            self._fund_retry.pop(listing.code, None)
        except AppError as exc:
            self._fund_retry[listing.code] = self._clock() + timedelta(minutes=10)
            log.info("directory_fund_failed", code=listing.code, error=exc.code.value)

    def _fund_item(self, listing: Listing) -> DirectoryItem:
        assert listing.fund is not None  # noqa: S101 - listed by `funds`
        fund, entry = listing.fund, self._fund_prices.peek(listing.code)
        trend = fund_trend(listing)
        price = entry[0].price if entry else None
        failed = self._fund_retry.get(listing.code)
        state: DirectoryState
        if price is not None:
            state = "ready"
        elif entry is not None or (failed is not None and failed > self._clock()):
            state = "unavailable"
        else:
            state = "pending"
        return DirectoryItem(
            symbol=listing.symbol.canonical,
            market="TEFAS",
            code=listing.code,
            name=listing.name,
            asset_type=AssetType.FUND,
            price=price,
            currency="TRY",
            change_1d=_ratio(entry[0].change_1d) if entry else None,
            volume=None,
            data_as_of=None,
            trend=trend,
            summary=text.for_fund(trend, fund.return_1m, fund.return_3m, fund.return_1y),
            leverage=None,
            detail_available=True,
            state=state,
        )

    # ── Rates ───────────────────────────────────────────

    async def _fx_page(
        self, trend: Trend | None, q: str, page: int, page_size: int
    ) -> DirectoryPage:
        rates = (await self._rates.get()).items
        wanted = fold(q)
        found = [
            r
            for r in rates
            if (trend is None or r.trend is trend)
            and (not wanted.strip() or wanted.strip() in fold(f"{r.label} {r.name} {r.code}"))
        ]
        start = (page - 1) * page_size
        return DirectoryPage(
            category="fx",
            items=[_rate_item(r) for r in found[start : start + page_size]],
            page=page,
            page_size=page_size,
            total_items=len(found),
            has_next=len(found) > start + page_size,
            coverage=DirectoryCoverage(known=len(rates), total=len(rates)),
            notices=[],
            disclaimer=get_disclaimer(),
        )


def search(listings: Sequence[Listing], q: str) -> list[Listing]:
    """Best match first; the default order among equals, and without a query."""
    wanted = " ".join(fold(q).split())
    if not wanted:
        return list(listings)
    code = q.strip().upper()
    hits = [(hit[0], x) for x in listings if (hit := score(x, wanted, code))]
    return [x for _, x in sorted(hits, key=lambda h: -h[0])]


def fund_trend(listing: Listing) -> Trend | None:
    fund = listing.fund
    return from_fund_returns(fund.return_1m, fund.return_3m) if fund else None


def notices(category: DirectoryCategory, market: DirectoryMarket | None) -> list[DirectoryNotice]:
    if category != "leveraged":
        return []
    found = [DirectoryNotice(kind="risk", title=RISK_TITLE.get(), text=RISK_WARNING.get())]
    if market != "us":
        found.append(
            DirectoryNotice(kind="info", title=BIST_TITLE.get(), text=BIST_LEVERAGE_INFO.get())
        )
    return found


def _ratio(value: float | None) -> float | None:
    return None if value is None else round(value, 6)


def _rate_item(rate: FxRateItem) -> DirectoryItem:
    return DirectoryItem(
        symbol=f"FX:{rate.code}",
        market="FX",
        code=rate.label,
        name=rate.name,
        asset_type=AssetType.FX,
        price=rate.value,
        currency=rate.currency,
        change_1d=rate.change_1d,
        volume=None,
        data_as_of=rate.as_of,
        trend=rate.trend,
        summary=rate.summary,
        leverage=None,
        detail_available=False,
        state="ready",
    )
