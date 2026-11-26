"""RSS/Atom collector. Parsing is pure (`parse_feed`); fetching uses the shared retrying client."""

import asyncio
import calendar
import re
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import feedparser
import httpx
import structlog

from app.core.errors import AppError, ProviderUnavailableError
from app.news.normalize import clamp_published, clean_summary, strip_html
from app.news.sources import FeedSource
from app.news.types import CollectResult, RawNewsItem
from app.providers.http import request_with_retry

log = structlog.get_logger(__name__)

MAX_ITEMS_PER_FEED = 60
MAX_TICKER_TAGS = 3  # an item naming more companies is a roundup
_TICKER_TAG = re.compile(r"^[A-Za-z]{1,5}(?:[.-][A-Za-z])?$")


def _entry_time(entry: Any) -> datetime | None:
    parsed: time.struct_time | None = entry.get("published_parsed") or entry.get("updated_parsed")
    if not parsed:
        return None
    return datetime.fromtimestamp(calendar.timegm(parsed), tz=UTC)  # feedparser gives UTC


def ticker_tags(tags: Any) -> tuple[str, ...]:
    """Tickers a feed lists as an item's categories ("nvda", "brk.b"); none for a roundup."""
    found = [str(t.get("term") or "").strip() for t in tags or []]
    codes = list(dict.fromkeys(c.upper().replace("-", ".") for c in found if _TICKER_TAG.match(c)))
    return tuple(codes) if 0 < len(codes) <= MAX_TICKER_TAGS else ()


def parse_feed(
    content: bytes, source: FeedSource, *, fetched_at: datetime, symbol: str | None = None
) -> list[RawNewsItem]:
    feed = feedparser.parse(content)
    items: list[RawNewsItem] = []
    for entry in feed.entries[:MAX_ITEMS_PER_FEED]:
        title = strip_html(entry.get("title"))
        link = (entry.get("link") or "").strip()
        if not title or not link.startswith(("http://", "https://")):
            continue
        tags = entry.get("tags") or []
        category = next((t.get("term") for t in tags if t.get("term")), None)
        item = RawNewsItem(
            kind="news",
            source=source.key,
            source_name=source.name,
            region=source.region,
            language=source.language,
            title=title[:500],
            url=link,
            published_at=clamp_published(_entry_time(entry), fetched_at),
            fetched_at=fetched_at,
            summary=clean_summary(entry.get("summary") or entry.get("description"), title=title),
            category=str(category)[:200] if category else None,
            importance="medium" if symbol else "low",
        )
        if symbol:
            item.add_symbol(symbol, "source")
        if source.ticker_tags:
            item.tickers = ticker_tags(tags)
        items.append(item)
    return items


class RssCollector:
    def __init__(
        self,
        client: httpx.AsyncClient,
        *,
        attempts: int = 3,
        backoff_seconds: float = 0.5,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._client = client
        self._attempts = attempts
        self._backoff = backoff_seconds
        self._clock = clock
        self._validators: dict[str, dict[str, str]] = {}  # url -> conditional GET headers

    async def collect(
        self, source: FeedSource, *, ticker: str | None = None, symbol: str | None = None
    ) -> CollectResult:
        url = source.url.format(ticker=ticker) if ticker else source.url
        key = f"{source.key}:{symbol}" if symbol else source.key
        try:
            response = await request_with_retry(
                self._client,
                "GET",
                url,
                provider=source.key,
                attempts=self._attempts,
                backoff_seconds=self._backoff,
                headers={
                    "Accept": "application/rss+xml, application/atom+xml, application/xml;q=0.9",
                    **self._validators.get(url, {}),
                },
            )
            if response.status_code == 304:
                return CollectResult(source=key, items=[])
            if response.status_code != 200:
                raise ProviderUnavailableError(f"{source.key} returned HTTP {response.status_code}")
            self._remember_validators(url, response)
            fetched_at = self._clock()
            items = await asyncio.to_thread(
                parse_feed, response.content, source, fetched_at=fetched_at, symbol=symbol
            )
            return CollectResult(source=key, items=items)
        except AppError as exc:
            log.warning("rss_failed", source=source.key, url=url, error=exc.message)
            return CollectResult(source=key, items=[], error=exc.message)

    def _remember_validators(self, url: str, response: httpx.Response) -> None:
        headers: dict[str, str] = {}
        if etag := response.headers.get("etag"):
            headers["If-None-Match"] = etag
        if modified := response.headers.get("last-modified"):
            headers["If-Modified-Since"] = modified
        self._validators[url] = headers
