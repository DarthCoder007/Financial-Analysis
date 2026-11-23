"""Alerts for local notifications: high-priority radar signals and negative disclosures of the
assets one device follows or holds. Read-only; the device remembers what it has already shown."""

import asyncio
from collections.abc import Callable
from datetime import datetime, timedelta

from app.core.disclaimer import get_disclaimer
from app.domain.symbols import parse_symbol
from app.news.repository import NewsRepository
from app.portfolio.repository import PortfolioRepository
from app.radar.scanner import MAX_MENTIONS_KAP
from app.radar.service import RadarService
from app.schemas.alerts import Alert, AlertPage
from app.schemas.radar import RadarPriority
from app.watchlist import WatchlistRepository

ALERT_WINDOW = timedelta(hours=24)
KAP_LOOKBACK = timedelta(days=7)  # a disclosure may be scored long after it was published


class AlertService:
    def __init__(
        self,
        *,
        watchlist: WatchlistRepository,
        portfolio: PortfolioRepository,
        radar: RadarService,
        news: NewsRepository,
        clock: Callable[[], datetime],
    ) -> None:
        self._watchlist = watchlist
        self._portfolio = portfolio
        self._radar = radar
        self._news = news
        self._clock = clock

    async def page(self, device_id: str) -> AlertPage:
        watched = {r.symbol: r.added_at for r in await self._watchlist.list_items(device_id)}
        held = {r.symbol: r.created_at for r in await self._portfolio.list_positions(device_id)}
        radar, kap = await asyncio.gather(
            self._radar_alerts(watched, held), self._kap_alerts(watched, held)
        )
        items = sorted([*radar, *kap], key=lambda a: (a.at, a.id), reverse=True)
        return AlertPage(items=items, disclaimer=get_disclaimer())

    async def _radar_alerts(
        self, watched: dict[str, datetime], held: dict[str, datetime]
    ) -> list[Alert]:
        since = self._clock() - ALERT_WINDOW
        briefs = await self._radar.briefs({*watched, *held})
        return [
            Alert(
                id=f"radar-{b.id}-{int(b.alert_at.timestamp())}",
                kind="radar",
                symbol=symbol,
                market=parse_symbol(symbol).market,
                direction=b.direction,
                triggers=b.triggers,
                title=None,
                url=None,
                at=b.alert_at,
                in_watchlist=symbol in watched,
                in_portfolio=symbol in held,
            )
            for symbol, found in briefs.items()
            for b in found
            if b.priority is RadarPriority.HIGH and b.alert_at > since
        ]

    async def _kap_alerts(
        self, watched: dict[str, datetime], held: dict[str, datetime]
    ) -> list[Alert]:
        symbols = {*watched, *held}
        if not symbols:
            return []
        now = self._clock()
        rows = await self._news.material_items(
            sorted(symbols), since=now - KAP_LOOKBACK, kind="kap_disclosure", label="bearish"
        )
        mentions = await self._news.mention_counts([r.id for _, r in rows])
        alerts = []
        for symbol, r in rows:
            followed_at = min(t for t in (watched.get(symbol), held.get(symbol)) if t)
            scored = r.sentiment_scored_at
            if scored is None or scored <= now - ALERT_WINDOW or r.published_at < followed_at:
                continue
            if mentions[r.id] > MAX_MENTIONS_KAP:
                continue  # one score for several companies says little about each
            alerts.append(
                Alert(
                    id=f"{r.id}-{symbol}",
                    kind="negative_kap",
                    symbol=symbol,
                    market=parse_symbol(symbol).market,
                    direction="bearish",
                    triggers=[],
                    title=r.title,
                    url=r.url,
                    at=scored,
                    in_watchlist=symbol in watched,
                    in_portfolio=symbol in held,
                )
            )
        return alerts
