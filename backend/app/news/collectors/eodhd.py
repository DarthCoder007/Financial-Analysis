"""EODHD company news. Parsing is pure (`parse_news`); the client is shared with the prices."""

from collections.abc import Callable, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlsplit

import structlog

from app.core.errors import AppError
from app.domain.symbols import Symbol
from app.news.normalize import clamp_published, clean_summary, strip_html
from app.news.types import CollectResult, RawNewsItem, Region
from app.providers.eodhd import EodhdClient
from app.schemas.common import Market

log = structlog.get_logger(__name__)

SOURCE = "eodhd"
MAX_ITEMS = 50
# Market round-ups name many companies; they are not news about each of them. Only listings on the
# asked exchange are counted: one company often appears with ten foreign listings.
MAX_COMPANIES = 6


def _published(value: object) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def parse_news(
    rows: Sequence[dict[str, Any]], *, symbol: Symbol, ticker: str, fetched_at: datetime
) -> list[RawNewsItem]:
    region: Region = "TR" if symbol.market is Market.BIST else "US"
    suffix = ticker[ticker.rindex(".") :]
    items: list[RawNewsItem] = []
    for row in rows:
        title = strip_html(str(row.get("title") or ""))
        link = str(row.get("link") or "").strip()
        tickers = row.get("symbols")
        if not title or not link.startswith(("http://", "https://")):
            continue
        if not isinstance(tickers, list) or ticker not in tickers:
            continue
        if sum(str(t).endswith(suffix) for t in tickers) > MAX_COMPANIES:
            continue
        host = urlsplit(link).netloc.lower().removeprefix("www.")
        tags = row.get("tags")
        item = RawNewsItem(
            kind="news",
            source=SOURCE,
            source_name=host[:100] or "EODHD",
            region=region,
            language="en",
            title=title[:500],
            url=link,
            published_at=clamp_published(_published(row.get("date")), fetched_at),
            fetched_at=fetched_at,
            summary=clean_summary(str(row.get("content") or ""), title=title),
            category=str(tags[0])[:200] if isinstance(tags, list) and tags else None,
            importance="medium",
        )
        item.add_symbol(symbol.canonical, "source")
        items.append(item)
    return items


class EodhdNewsCollector:
    def __init__(
        self,
        client: EodhdClient,
        *,
        min_interval: timedelta,
        lookback: timedelta,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._client = client
        self._min_interval = min_interval
        self._lookback = lookback
        self._clock = clock
        self._fetched: dict[str, datetime] = {}

    def due(self, symbol: Symbol) -> bool:
        """Each request costs 10 API calls, so a symbol is asked rarely (and not while paused)."""
        if symbol.market not in self._client.markets or not self._client.http.available:
            return False
        last = self._fetched.get(symbol.canonical)
        return last is None or self._clock() - last >= self._min_interval

    async def collect(self, symbol: Symbol) -> CollectResult:
        key = f"{SOURCE}:{symbol.canonical}"
        ticker = self._client.ticker(symbol)
        now = self._clock()
        try:
            rows = await self._client.rows(
                "news",
                s=ticker,
                limit=MAX_ITEMS,
                **{"from": (now - self._lookback).date().isoformat()},
            )
        except AppError as exc:
            log.warning("eodhd_news_failed", symbol=symbol.canonical, error=exc.message)
            return CollectResult(source=key, items=[], error=exc.message)
        self._fetched[symbol.canonical] = now
        items = parse_news(rows, symbol=symbol, ticker=ticker, fetched_at=now)
        return CollectResult(source=key, items=items)
