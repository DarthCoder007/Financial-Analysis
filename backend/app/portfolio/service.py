"""Positions with live profit/loss, totals per currency and alert badges."""

import asyncio
from collections.abc import Callable, Sequence
from datetime import datetime, timedelta

from app.core.disclaimer import get_disclaimer
from app.core.errors import ProviderUnavailableError, ValidationAppError
from app.db.models import NewsItemRow, PortfolioPositionRow
from app.domain.symbols import Symbol, parse_symbol
from app.news.repository import NewsRepository
from app.news.service import NewsService
from app.portfolio.repository import PortfolioRepository
from app.providers.base import CURRENCY
from app.radar.service import RadarService
from app.schemas.portfolio import (
    NegativeKap,
    Portfolio,
    PortfolioPosition,
    PortfolioTotal,
    PositionInput,
)
from app.schemas.radar import RadarBrief
from app.services.price_service import PriceService
from app.services.quotes import MarketView, QuoteBoard

ADD_BUDGET_SECONDS = 20.0
KAP_ALERT_WINDOW = timedelta(days=7)
MONEY_DECIMALS = 2
RATIO_DECIMALS = 6


class PortfolioService:
    def __init__(
        self,
        repo: PortfolioRepository,
        *,
        prices: PriceService,
        radar: RadarService,
        news: NewsService,
        news_repo: NewsRepository,
        max_items: int,
        clock: Callable[[], datetime],
    ) -> None:
        self._repo = repo
        self._prices = prices
        self._quotes = QuoteBoard(prices, clock=clock)
        self._radar = radar
        self._news = news
        self._news_repo = news_repo
        self._max_items = max_items
        self._clock = clock

    async def get(self, device_id: str) -> Portfolio:
        rows = await self._repo.list_positions(device_id)
        symbols = [r.symbol for r in rows]
        views, briefs, kap = await asyncio.gather(
            self._quotes.load([parse_symbol(s) for s in symbols]),
            self._radar.briefs(symbols),
            self._negative_kap(rows),
        )
        positions = [
            _position(r, views[r.symbol], briefs.get(r.symbol, []), kap.get(r.symbol, []))
            for r in rows
        ]
        return Portfolio(
            positions=positions,
            totals=portfolio_totals(positions),
            unpriced=sum(1 for p in positions if p.value is None),
            max_items=self._max_items,
            disclaimer=get_disclaimer(),
        )

    async def put(self, device_id: str, symbol: Symbol, body: PositionInput) -> Portfolio:
        existing = {r.symbol for r in await self._repo.list_positions(device_id)}
        if symbol.canonical not in existing:
            if len(existing) >= self._max_items:
                raise ValidationAppError(
                    f"Portfolio is full ({self._max_items} items)",
                    details={"max_items": self._max_items, "list": "portfolio"},
                )
            try:  # 404 SYMBOL_NOT_FOUND / 422 before storing
                async with asyncio.timeout(ADD_BUDGET_SECONDS):
                    await self._prices.get_recent(symbol)
            except TimeoutError:
                raise ProviderUnavailableError("Price provider is too slow") from None
        await self._repo.put(
            device_id,
            symbol.canonical,
            quantity=body.quantity,
            average_cost=body.average_cost,
            at=self._clock(),
        )
        self._news.track(symbol)
        return await self.get(device_id)

    async def remove(self, device_id: str, symbol: Symbol) -> Portfolio:
        await self._repo.remove(device_id, symbol.canonical)  # idempotent
        return await self.get(device_id)

    async def mark_alerts_seen(self, device_id: str, symbol: Symbol, until: datetime) -> None:
        """`until` comes from the copy the device displayed: later alerts are still announced."""
        at = min(until, self._clock())
        await self._repo.mark_alerts_seen(device_id, symbol.canonical, at)

    async def _negative_kap(
        self, rows: Sequence[PortfolioPositionRow]
    ) -> dict[str, list[NewsItemRow]]:
        """Negative material disclosures published since the position was added (max. 7 days), not
        opened yet. They count from the moment they were scored."""
        if not rows:
            return {}
        held = {r.symbol: r for r in rows}
        items = await self._news_repo.material_items(
            list(held),
            since=self._clock() - KAP_ALERT_WINDOW,
            kind="kap_disclosure",
            label="bearish",
        )
        found: dict[str, list[NewsItemRow]] = {}
        for symbol, item in items:
            row, scored = held[symbol], item.sentiment_scored_at
            seen = row.alerts_seen_at
            if item.published_at >= row.created_at and scored and (seen is None or scored > seen):
                found.setdefault(symbol, []).append(item)
        return found


def _position(
    row: PortfolioPositionRow,
    view: MarketView,
    briefs: Sequence[RadarBrief],
    kap: Sequence[NewsItemRow],
) -> PortfolioPosition:
    symbol = parse_symbol(row.symbol)
    cost = row.quantity * row.average_cost
    value = None if view.quote is None else row.quantity * view.quote.last_price
    pnl = None if value is None else value - cost
    seen = row.alerts_seen_at
    fresh = [b for b in briefs if seen is None or b.alert_at > seen]
    moments = [b.alert_at for b in fresh]
    moments += [k.sentiment_scored_at for k in kap if k.sentiment_scored_at]
    return PortfolioPosition(
        symbol=symbol.canonical,
        market=symbol.market,
        name=view.name,
        quantity=row.quantity,
        average_cost=row.average_cost,
        currency=view.quote.currency if view.quote else CURRENCY[symbol.market],
        quote=view.quote,
        quote_error=view.error,
        cost=round(cost, MONEY_DECIMALS),
        value=None if value is None else round(value, MONEY_DECIMALS),
        pnl=None if pnl is None else round(pnl, MONEY_DECIMALS),
        pnl_ratio=None if pnl is None else round(pnl / cost, RATIO_DECIMALS),
        new_radar=fresh[0] if fresh else None,
        negative_kap=NegativeKap(
            id=kap[0].id,
            title=kap[0].title,
            url=kap[0].url,
            published_at=kap[0].published_at,
            count=len(kap),
        )
        if kap
        else None,
        alerts_until=max(moments, default=None),
        updated_at=row.updated_at,
    )


def portfolio_totals(positions: Sequence[PortfolioPosition]) -> list[PortfolioTotal]:
    """Priced positions only, so that cost and value always describe the same assets."""
    groups: dict[str, list[PortfolioPosition]] = {}
    for p in positions:
        if p.quote is not None:
            groups.setdefault(p.currency, []).append(p)
    totals = []
    for currency, items in groups.items():
        # From the unrounded factors: rounded rows would add up to a different sum.
        cost = sum(p.quantity * p.average_cost for p in items)
        value = sum(p.quantity * p.quote.last_price for p in items if p.quote)
        totals.append(
            PortfolioTotal(
                currency=currency,
                positions=len(items),
                cost=round(cost, MONEY_DECIMALS),
                value=round(value, MONEY_DECIMALS),
                pnl=round(value - cost, MONEY_DECIMALS),
                pnl_ratio=round((value - cost) / cost, RATIO_DECIMALS),
            )
        )
    return sorted(totals, key=lambda t: (-t.positions, t.currency))
