"""Per-device watchlist (table watchlist_items) with quote and stored-analysis enrichment."""

import asyncio
import math
from collections.abc import Callable
from datetime import datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.analysis.service import AnalysisService
from app.core.errors import AppError, ValidationAppError
from app.db.models import WatchlistItemRow
from app.domain.symbols import Symbol, parse_symbol
from app.news.service import NewsService
from app.providers.base import PriceFrame
from app.schemas.common import Interval
from app.schemas.watchlist import (
    Watchlist,
    WatchlistAnalysisBrief,
    WatchlistEntry,
    WatchlistQuote,
)
from app.services.price_service import PriceService, price_decimals

QUOTE_LOOKBACK_DAYS = 14
QUOTE_CONCURRENCY = 8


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

    async def all_symbols(self) -> list[str]:
        async with self._sessionmaker() as session:
            rows = await session.scalars(select(WatchlistItemRow.symbol).distinct())
            return sorted(rows.all())


class WatchlistService:
    def __init__(
        self,
        repo: WatchlistRepository,
        *,
        prices: PriceService,
        analysis: AnalysisService,
        news: NewsService,
        max_items: int,
        clock: Callable[[], datetime],
    ) -> None:
        self._repo = repo
        self._prices = prices
        self._analysis = analysis
        self._news = news
        self._max_items = max_items
        self._clock = clock

    async def get(self, device_id: str) -> Watchlist:
        rows = await self._repo.list_items(device_id)
        reports = await self._analysis.current_reports([r.symbol for r in rows])
        sem = asyncio.Semaphore(QUOTE_CONCURRENCY)

        async def entry(row: WatchlistItemRow) -> WatchlistEntry:
            symbol = parse_symbol(row.symbol)
            async with sem:
                name, quote, error = await self._quote(symbol)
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
                quote=quote,
                quote_error=error,
                analysis=brief,
            )

        items = await asyncio.gather(*(entry(r) for r in rows))
        return Watchlist(items=list(items), max_items=self._max_items)

    async def add(self, device_id: str, raw_symbol: str) -> Watchlist:
        symbol = parse_symbol(raw_symbol)
        existing = {r.symbol for r in await self._repo.list_items(device_id)}
        if symbol.canonical not in existing:
            if len(existing) >= self._max_items:
                raise ValidationAppError(
                    f"Watchlist is full ({self._max_items} items)",
                    details={"max_items": self._max_items},
                )
            await self._load_frame(symbol)  # 404 SYMBOL_NOT_FOUND / 422 before storing
            await self._repo.add(device_id, symbol.canonical, self._clock())
        self._news.track(symbol)
        return await self.get(device_id)

    async def remove(self, device_id: str, raw_symbol: str) -> Watchlist:
        symbol = parse_symbol(raw_symbol)
        await self._repo.remove(device_id, symbol.canonical)  # idempotent
        return await self.get(device_id)

    async def _load_frame(self, symbol: Symbol) -> PriceFrame:
        today = self._prices.today()
        frame, _ = await self._prices.get_frame(
            symbol, Interval.D1, today - timedelta(days=QUOTE_LOOKBACK_DAYS), today
        )
        return frame

    async def _quote(self, symbol: Symbol) -> tuple[str | None, WatchlistQuote | None, str | None]:
        try:
            frame = await self._load_frame(symbol)
        except AppError as exc:
            return None, None, exc.code.value
        close = frame.bars["close"].dropna()
        if close.empty:
            return frame.name, None, "NO_DATA"
        d = price_decimals(frame)
        last = float(close.iloc[-1])
        prev = float(close.iloc[-2]) if len(close) > 1 else math.nan
        change = last / prev - 1 if math.isfinite(prev) and prev else None
        return (
            frame.name,
            WatchlistQuote(
                last_price=round(last, d),
                change_1d=None if change is None else round(change, 6),
                currency=frame.currency,
                data_as_of=close.index[-1].to_pydatetime(),
            ),
            None,
        )
