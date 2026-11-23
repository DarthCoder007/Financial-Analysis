"""Per-device watchlist (table watchlist_items) with quote and stored-analysis enrichment."""

import asyncio
import math
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.analysis.service import AnalysisService
from app.analysis.status import technical_status
from app.core.disclaimer import get_disclaimer
from app.core.errors import AppError, ErrorCode, ProviderUnavailableError, ValidationAppError
from app.db.models import NewsItemRow, WatchlistItemRow
from app.domain.symbols import Symbol, parse_symbol
from app.news.repository import NewsRepository
from app.news.service import NewsService
from app.schemas.common import TechnicalStatus
from app.schemas.watchlist import (
    Watchlist,
    WatchlistAnalysisBrief,
    WatchlistEntry,
    WatchlistKapAlert,
    WatchlistQuote,
)
from app.services.price_service import PriceService, price_decimals

QUOTE_CONCURRENCY = 8
# A slow provider costs its own rows, never the whole list (the app gives up after 45 s).
QUOTE_BUDGET_SECONDS = 12.0
ADD_BUDGET_SECONDS = 20.0
KAP_ALERT_WINDOW = timedelta(days=7)
STATUS_MAX_AGE = timedelta(days=12)  # longer than any holiday: a halted asset has no trend


class WatchlistRepository:
    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession]) -> None:
        self._sessionmaker = sessionmaker

    async def list_items(self, device_id: str) -> list[WatchlistItemRow]:
        stmt = (
            select(WatchlistItemRow)
            .where(WatchlistItemRow.device_id == device_id)
            .order_by(WatchlistItemRow.added_at.desc(), WatchlistItemRow.symbol)
        )
        async with self._sessionmaker() as session:
            return list((await session.scalars(stmt)).all())

    async def count(self, device_id: str) -> int:
        stmt = select(func.count()).where(WatchlistItemRow.device_id == device_id)
        async with self._sessionmaker() as session:
            return int((await session.execute(stmt)).scalar_one())

    async def add(self, device_id: str, symbol: str, at: datetime) -> bool:
        async with self._sessionmaker() as session, session.begin():
            if await session.get(WatchlistItemRow, (device_id, symbol)) is not None:
                return False
            session.add(WatchlistItemRow(device_id=device_id, symbol=symbol, added_at=at))
            return True

    async def remove(self, device_id: str, symbol: str) -> None:
        async with self._sessionmaker() as session, session.begin():
            await session.execute(
                delete(WatchlistItemRow).where(
                    WatchlistItemRow.device_id == device_id, WatchlistItemRow.symbol == symbol
                )
            )

    async def mark_kap_seen(self, device_id: str, symbol: str, at: datetime) -> None:
        async with self._sessionmaker() as session, session.begin():
            await session.execute(
                update(WatchlistItemRow)
                .where(
                    WatchlistItemRow.device_id == device_id,
                    WatchlistItemRow.symbol == symbol,
                    or_(WatchlistItemRow.kap_seen_at.is_(None), WatchlistItemRow.kap_seen_at < at),
                )
                .values(kap_seen_at=at)
            )

    async def all_symbols(self) -> list[Symbol]:
        async with self._sessionmaker() as session:
            rows = await session.scalars(select(WatchlistItemRow.symbol).distinct())
            return [parse_symbol(raw) for raw in sorted(rows.all())]


@dataclass(frozen=True, slots=True)
class _MarketView:
    name: str | None = None
    quote: WatchlistQuote | None = None
    status: TechnicalStatus | None = None
    error: str | None = None


class WatchlistService:
    def __init__(
        self,
        repo: WatchlistRepository,
        *,
        prices: PriceService,
        analysis: AnalysisService,
        news: NewsService,
        news_repo: NewsRepository,
        max_items: int,
        clock: Callable[[], datetime],
    ) -> None:
        self._repo = repo
        self._prices = prices
        self._analysis = analysis
        self._news = news
        self._news_repo = news_repo
        self._max_items = max_items
        self._clock = clock

    async def get(self, device_id: str) -> Watchlist:
        rows = await self._repo.list_items(device_id)
        reports, alerts = await asyncio.gather(
            self._analysis.current_reports([r.symbol for r in rows]), self._kap_alerts(rows)
        )
        sem = asyncio.Semaphore(QUOTE_CONCURRENCY)
        deadline = asyncio.get_running_loop().time() + QUOTE_BUDGET_SECONDS

        async def entry(row: WatchlistItemRow) -> WatchlistEntry:
            symbol = parse_symbol(row.symbol)
            try:
                async with asyncio.timeout_at(deadline), sem:
                    market = await self._market_view(symbol)
            except TimeoutError:
                market = _MarketView(error=ErrorCode.PROVIDER_UNAVAILABLE.value)
            name = market.name
            report = reports.get(symbol.canonical)
            brief = None
            if report is not None:
                top = max(report.scenarios, key=lambda s: s.probability)
                brief = WatchlistAnalysisBrief(
                    dominant_scenario=report.dominant_scenario,
                    probability=top.probability,
                    confidence=report.confidence,
                    generated_at=report.generated_at,
                )
                name = name or report.name
            return WatchlistEntry(
                symbol=symbol.canonical,
                market=symbol.market,
                name=name,
                added_at=row.added_at,
                quote=market.quote,
                quote_error=market.error,
                technical_status=market.status,
                analysis=brief,
                new_kap=alerts.get(row.symbol),
            )

        items = await asyncio.gather(*(entry(r) for r in rows))
        return Watchlist(items=list(items), max_items=self._max_items, disclaimer=get_disclaimer())

    async def add(self, device_id: str, raw_symbol: str) -> Watchlist:
        symbol = parse_symbol(raw_symbol)
        existing = {r.symbol for r in await self._repo.list_items(device_id)}
        if symbol.canonical not in existing:
            if len(existing) >= self._max_items:
                raise ValidationAppError(
                    f"Watchlist is full ({self._max_items} items)",
                    details={"max_items": self._max_items},
                )
            try:  # 404 SYMBOL_NOT_FOUND / 422 before storing
                async with asyncio.timeout(ADD_BUDGET_SECONDS):
                    await self._prices.get_recent(symbol)
            except TimeoutError:
                raise ProviderUnavailableError("Price provider is too slow") from None
            await self._repo.add(device_id, symbol.canonical, self._clock())
        self._news.track(symbol)
        return await self.get(device_id)

    async def remove(self, device_id: str, symbol: Symbol) -> Watchlist:
        await self._repo.remove(device_id, symbol.canonical)  # idempotent
        return await self.get(device_id)

    async def mark_kap_seen(self, device_id: str, symbol: Symbol, scored_until: datetime) -> None:
        """`scored_until` comes from the alert the device displayed, so a disclosure that arrived
        after that copy of the list is still announced."""
        at = min(scored_until, self._clock())
        await self._repo.mark_kap_seen(device_id, symbol.canonical, at)

    async def _kap_alerts(self, rows: list[WatchlistItemRow]) -> dict[str, WatchlistKapAlert]:
        """Important, financially material KAP disclosures the device has not opened yet. An item
        counts from the moment it was scored: before that its materiality is unknown."""
        if not rows:
            return {}
        watched = {r.symbol: r for r in rows}
        fresh: dict[str, list[tuple[datetime, NewsItemRow]]] = {}
        since = self._clock() - KAP_ALERT_WINDOW
        for symbol, item in await self._news_repo.material_disclosures(list(watched), since=since):
            row = watched[symbol]
            seen = row.kap_seen_at
            scored = item.sentiment_scored_at
            if item.published_at >= row.added_at and scored and (seen is None or scored > seen):
                fresh.setdefault(symbol, []).append((scored, item))
        return {symbol: _kap_alert(found) for symbol, found in fresh.items()}

    async def _market_view(self, symbol: Symbol) -> _MarketView:
        try:
            frame = await self._prices.get_recent(symbol)
        except AppError as exc:
            return _MarketView(error=exc.code.value)
        bars = frame.bars.dropna(subset=["close"])
        if bars.empty:
            return _MarketView(name=frame.name, error="NO_DATA")
        close = bars["close"]
        d = price_decimals(frame)
        last = float(close.iloc[-1])
        prev = float(close.iloc[-2]) if len(close) > 1 else math.nan
        change = last / prev - 1 if math.isfinite(prev) and prev else None
        data_as_of = close.index[-1].to_pydatetime()
        fresh = self._clock() - data_as_of <= STATUS_MAX_AGE
        return _MarketView(
            name=frame.name,
            quote=WatchlistQuote(
                last_price=round(last, d),
                change_1d=None if change is None else round(change, 6),
                currency=frame.currency,
                data_as_of=data_as_of,
            ),
            status=technical_status(bars) if fresh else None,
        )


def _kap_alert(found: list[tuple[datetime, NewsItemRow]]) -> WatchlistKapAlert:
    newest = found[0][1]
    return WatchlistKapAlert(
        id=newest.id,
        title=newest.title,
        url=newest.url,
        published_at=newest.published_at,
        count=len(found),
        scored_until=max(scored for scored, _ in found),
    )
