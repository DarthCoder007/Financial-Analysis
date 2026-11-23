"""Per-device watchlist (table watchlist_items) with quote and stored-analysis enrichment."""

import asyncio
from collections.abc import Callable
from datetime import datetime, timedelta

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.analysis.service import AnalysisService
from app.core.disclaimer import get_disclaimer
from app.core.errors import ProviderUnavailableError, ValidationAppError
from app.db.models import NewsItemRow, WatchlistItemRow
from app.domain.symbols import Symbol, parse_symbol
from app.news.repository import NewsRepository
from app.news.service import NewsService
from app.schemas.watchlist import (
    Watchlist,
    WatchlistAnalysisBrief,
    WatchlistEntry,
    WatchlistKapAlert,
)
from app.services.price_service import PriceService
from app.services.quotes import QuoteBoard

ADD_BUDGET_SECONDS = 20.0
KAP_ALERT_WINDOW = timedelta(days=7)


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
        self._quotes = QuoteBoard(prices, clock=clock)
        self._news = news
        self._news_repo = news_repo
        self._max_items = max_items
        self._clock = clock

    async def get(self, device_id: str) -> Watchlist:
        rows = await self._repo.list_items(device_id)
        reports, alerts, views = await asyncio.gather(
            self._analysis.current_reports([r.symbol for r in rows]),
            self._kap_alerts(rows),
            self._quotes.load([parse_symbol(r.symbol) for r in rows]),
        )

        def entry(row: WatchlistItemRow) -> WatchlistEntry:
            symbol = parse_symbol(row.symbol)
            market = views[symbol.canonical]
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

        return Watchlist(
            items=[entry(r) for r in rows],
            max_items=self._max_items,
            disclaimer=get_disclaimer(),
        )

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
