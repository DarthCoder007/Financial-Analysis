"""News orchestration: collect -> tag -> dedup/store, plus read APIs.

- General sweep (scheduler): all general RSS feeds + market-wide KAP for today/yesterday.
- Symbol refresh (scheduler for tracked symbols, and read-through on /assets/{symbol}/news):
  BIST -> KAP disclosures of that company (lookback window); NASDAQ/NYSE -> per-ticker feeds;
  plus EODHD company news when an API key is set.
"""

import asyncio
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Coroutine
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import structlog

from app.core.config import Settings
from app.core.disclaimer import get_disclaimer
from app.core.errors import AppError
from app.db.models import NewsItemRow
from app.domain.symbols import Symbol
from app.news.collectors.eodhd import EodhdNewsCollector
from app.news.collectors.kap import KapCollector
from app.news.collectors.rss import RssCollector
from app.news.directory import BistDirectory
from app.news.repository import NewsQuery, NewsRepository, SaveStats
from app.news.sources import GENERAL_FEEDS, SYMBOL_FEEDS
from app.news.tagger import SymbolTagger
from app.news.types import CollectResult
from app.schemas.common import Market
from app.schemas.news import NewsItem, NewsMarket, NewsPage, NewsSentiment

log = structlog.get_logger(__name__)

TZ_TR = ZoneInfo("Europe/Istanbul")
MAX_TRACKED = 200
_REGION_FOR_MARKET: dict[NewsMarket, str | None] = {
    NewsMarket.BIST: "TR",
    NewsMarket.US: "US",
    NewsMarket.ALL: None,
}


def utc_now() -> datetime:
    return datetime.now(UTC)


class NewsService:
    def __init__(
        self,
        repo: NewsRepository,
        rss: RssCollector,
        kap: KapCollector,
        settings: Settings,
        *,
        watched: Callable[[], Awaitable[list[Symbol]]],
        eodhd: EodhdNewsCollector | None = None,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self._repo = repo
        self._rss = rss
        self._kap = kap
        self._settings = settings
        self._load_watched = watched
        self._eodhd = eodhd
        self._clock = clock
        self._directory = BistDirectory()
        self._tagger = SymbolTagger(self._directory, settings.tracked_symbol_list)
        self._tracked: OrderedDict[str, Symbol] = OrderedDict()  # recently viewed (LRU)
        self._last_refresh: dict[str, datetime] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._background: set[asyncio.Task[Any]] = set()
        self._directory_lock = asyncio.Lock()

    # ── tracking ────────────────────────────────────────
    def track(self, symbol: Symbol) -> None:
        self._tracked[symbol.canonical] = symbol
        self._tracked.move_to_end(symbol.canonical)
        while len(self._tracked) > MAX_TRACKED:
            self._tracked.popitem(last=False)

    async def tracked(self) -> dict[str, Symbol]:
        """Every symbol the scheduler refreshes: on somebody's watchlist or recently viewed."""
        watched = {s.canonical: s for s in await self._load_watched()}
        return watched | self._tracked

    @property
    def directory(self) -> BistDirectory:
        return self._directory

    # ── collection ──────────────────────────────────────
    async def refresh_directory(self) -> None:
        async with self._directory_lock:
            now = self._clock()
            try:
                directory = await self._kap.fetch_directory()
            except AppError as exc:
                await self._repo.record_fetch(
                    "kap_directory", at=now, stats=None, error=exc.message
                )
                return
            self._directory = directory
            us = (Market.NASDAQ, Market.NYSE)
            tracked_us = [k for k, s in (await self.tracked()).items() if s.market in us]
            self._tagger = SymbolTagger(directory, self._settings.tracked_symbol_list + tracked_us)
            n = len(directory.companies)
            await self._repo.record_fetch(
                "kap_directory", at=now, stats=SaveStats(n, 0, 0), error=None
            )

    async def collect_general(self) -> dict[str, SaveStats | str]:
        today = self._clock().astimezone(TZ_TR).date()
        jobs: list[Coroutine[Any, Any, CollectResult]] = [
            self._rss.collect(feed) for feed in GENERAL_FEEDS
        ]
        jobs.append(
            self._kap.collect(
                start=today - timedelta(days=1),
                end=today,
                known_tickers=self._directory.tickers or None,
            )
        )
        results = await asyncio.gather(*jobs)
        return {r.source: await self._store(r) for r in results}

    async def refresh_symbol(self, symbol: Symbol, *, force: bool = False) -> bool:
        """Fetches symbol-specific sources if the last refresh is older than the TTL."""
        ttl = timedelta(minutes=self._settings.news_symbol_refresh_minutes)
        key = symbol.canonical
        lock = self._locks.setdefault(key, asyncio.Lock())
        async with lock:
            last = self._last_refresh.get(key)
            if not force and last and self._clock() - last < ttl:
                return False
            results = await self._collect_symbol(symbol)
            for result in results:
                await self._store(result)
            self._last_refresh[key] = self._clock()
            return True

    async def refresh_tracked(self) -> None:
        for symbol in (await self.tracked()).values():
            try:
                await self.refresh_symbol(symbol, force=True)
            except Exception:
                log.exception("symbol_refresh_failed", symbol=symbol.canonical)

    async def prune(self) -> int:
        cutoff = self._clock() - timedelta(days=self._settings.news_retention_days)
        removed = await self._repo.prune(cutoff)
        log.info("news_pruned", removed=removed)
        return removed

    async def _collect_symbol(self, symbol: Symbol) -> list[CollectResult]:
        if self._eodhd is None or not self._eodhd.due(symbol):
            return await self._collect_public(symbol)
        public, licensed = await asyncio.gather(
            self._collect_public(symbol), self._eodhd.collect(symbol)
        )
        return [*public, licensed]

    async def _collect_public(self, symbol: Symbol) -> list[CollectResult]:
        match symbol.market:
            case Market.BIST:
                if not self._directory.companies:
                    await self.refresh_directory()
                oid = self._directory.oid_for(symbol.code)
                if oid is None:
                    log.info("kap_unknown_ticker", symbol=symbol.canonical)
                    return []
                today = self._clock().astimezone(TZ_TR).date()
                start = today - timedelta(days=self._settings.news_symbol_lookback_days)
                result = await self._kap.collect(
                    start=start,
                    end=today,
                    member_oids=[oid],
                    known_tickers=self._directory.tickers,
                    source_key=f"kap:{symbol.canonical}",
                )
                for item in result.items:
                    item.add_symbol(symbol.canonical, "source")
                return [result]
            case Market.NASDAQ | Market.NYSE:
                ticker = symbol.code.replace(".", "-")
                feeds = [f for f in SYMBOL_FEEDS if symbol.market in f.markets]
                return list(
                    await asyncio.gather(
                        *(
                            self._rss.collect(f, ticker=ticker, symbol=symbol.canonical)
                            for f in feeds
                        )
                    )
                )
            case _:
                return []  # TEFAS: fund disclosures come with the KAP fund collector (later)

    async def _store(self, result: CollectResult) -> SaveStats | str:
        now = self._clock()
        if result.error:
            await self._repo.record_fetch(result.source, at=now, stats=None, error=result.error)
            return result.error
        for item in result.items:
            if item.kind != "kap_disclosure":
                self._tagger.tag(item)
        stats = await self._repo.save(result.items)
        await self._repo.record_fetch(result.source, at=now, stats=stats, error=None)
        log.info("news_stored", source=result.source, seen=stats.seen, new=stats.new)
        return stats

    # ── reads ───────────────────────────────────────────
    async def symbol_news(
        self, symbol: Symbol, *, limit: int, cursor: str | None, since: datetime | None
    ) -> NewsPage:
        if cursor is None:  # first page: read-through refresh, bounded by a timeout
            await self._refresh_with_timeout(symbol)
        rows, next_cursor = await self._repo.query(
            NewsQuery(symbol=symbol.canonical, since=since, cursor=cursor, limit=limit)
        )
        return _page(rows, next_cursor)

    async def feed(
        self,
        *,
        market: NewsMarket,
        kinds: tuple[str, ...],
        limit: int,
        cursor: str | None,
        since: datetime | None,
    ) -> NewsPage:
        rows, next_cursor = await self._repo.query(
            NewsQuery(
                region=_REGION_FOR_MARKET[market],
                kinds=kinds,
                since=since,
                cursor=cursor,
                limit=limit,
            )
        )
        return _page(rows, next_cursor)

    async def symbols_feed(
        self,
        symbols: tuple[str, ...],
        *,
        kinds: tuple[str, ...],
        limit: int,
        cursor: str | None,
        since: datetime | None,
    ) -> NewsPage:
        """News and disclosures tagged with any of `symbols` (all regions), newest first."""
        rows, next_cursor = await self._repo.query(
            NewsQuery(symbols=symbols, kinds=kinds, since=since, cursor=cursor, limit=limit)
        )
        return _page(rows, next_cursor)

    async def ensure_fresh(self, symbol: Symbol) -> None:
        """Refreshes the symbol's sources if stale, waiting at most the on-demand timeout."""
        await self._refresh_with_timeout(symbol)

    async def _refresh_with_timeout(self, symbol: Symbol) -> None:
        self.track(symbol)
        task = asyncio.create_task(self.refresh_symbol(symbol))
        self._background.add(task)
        task.add_done_callback(self._background.discard)
        try:
            # shield: on timeout the refresh keeps running and fills the DB for the next call
            await asyncio.wait_for(
                asyncio.shield(task), timeout=self._settings.news_on_demand_timeout_seconds
            )
        except TimeoutError:
            log.info("news_refresh_slow", symbol=symbol.canonical)
        except Exception:
            log.exception("news_refresh_failed", symbol=symbol.canonical)

    async def aclose(self) -> None:
        for task in list(self._background):
            task.cancel()


def _page(rows: list[NewsItemRow], next_cursor: str | None) -> NewsPage:
    return NewsPage(
        items=[to_schema(r) for r in rows], next_cursor=next_cursor, disclaimer=get_disclaimer()
    )


def to_schema(row: NewsItemRow) -> NewsItem:
    order = {"source": 0, "ticker": 1, "name": 2, "alias": 3}
    symbols = [
        s.symbol for s in sorted(row.symbols, key=lambda s: (order.get(s.match, 9), s.symbol))
    ]
    sentiment = None
    if row.sentiment_scored_at and row.sentiment_label and row.sentiment_score is not None:
        sentiment = NewsSentiment(
            label=row.sentiment_label,
            score=row.sentiment_score,
            confidence=row.sentiment_confidence or 0.0,
            is_financially_material=bool(row.sentiment_material),
            reason=row.sentiment_reason,
            model=row.sentiment_model or "unknown",
        )
    return NewsItem(
        id=row.id,
        kind=row.kind,
        title=row.title,
        summary=row.summary,
        url=row.url,
        source=row.source,
        source_name=row.source_name,
        region=row.region,
        language=row.language,
        category=row.category,
        published_at=row.published_at,
        symbols=symbols,
        importance=row.importance,
        sentiment=sentiment,
    )
