"""Alerts for local notifications: high-priority radar signals and negative disclosures of the
assets one device follows or holds, its own price alerts and the morning digest. Read-only; the
device remembers what it has already shown."""

import asyncio
from collections.abc import Callable
from datetime import datetime, timedelta

from app.core.disclaimer import get_disclaimer
from app.digest.service import DigestService
from app.domain.symbols import parse_symbol
from app.news.repository import NewsRepository
from app.portfolio.repository import PortfolioRepository
from app.price_alerts import PriceAlertRepository, to_schema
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
        price_alerts: PriceAlertRepository,
        digests: DigestService,
        clock: Callable[[], datetime],
    ) -> None:
        self._watchlist = watchlist
        self._portfolio = portfolio
        self._radar = radar
        self._news = news
        self._price_alerts = price_alerts
        self._digests = digests
        self._clock = clock

    async def page(self, device_id: str) -> AlertPage:
        watched = {r.symbol: r.added_at for r in await self._watchlist.list_items(device_id)}
        held = {r.symbol: r.created_at for r in await self._portfolio.list_positions(device_id)}
        radar, kap, own, digest = await asyncio.gather(
            self._radar_alerts(watched, held),
            self._kap_alerts(watched, held),
            self._own_alerts(device_id, watched, held),
            self._digests.fresh(device_id),
        )
        items = sorted([*radar, *kap, *own], key=lambda a: (a.at, a.id), reverse=True)
        return AlertPage(items=items, digest=digest, disclaimer=get_disclaimer())

    async def _own_alerts(
        self, device_id: str, watched: dict[str, datetime], held: dict[str, datetime]
    ) -> list[Alert]:
        since = self._clock() - ALERT_WINDOW
        alerts = []
        for row in await self._price_alerts.triggered(device_id, since=since):
            alert = to_schema(row)
            alerts.append(
                Alert(
                    id=f"price-alert-{alert.id}",
                    kind="price_alert",
                    symbol=alert.symbol,
                    market=alert.market,
                    direction="neutral",  # the user's threshold, not a judgement
                    triggers=[],
                    title=None,
                    url=None,
                    at=alert.triggered_at or since,
                    in_watchlist=alert.symbol in watched,
                    in_portfolio=alert.symbol in held,
                    price_alert=alert,
                )
            )
        return alerts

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
