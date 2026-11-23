"""Read side of the radar."""

from collections.abc import Awaitable, Callable, Collection
from datetime import datetime, timedelta

from app.core.disclaimer import get_disclaimer
from app.core.errors import ValidationAppError
from app.db.models import RadarSignalRow
from app.domain.symbols import Symbol
from app.radar.repository import RadarRepository
from app.radar.rules import HIGH, LOW, MEDIUM
from app.radar.scanner import RadarScanner
from app.schemas.common import Market
from app.schemas.radar import (
    RadarBrief,
    RadarCatalyst,
    RadarDirection,
    RadarPage,
    RadarPriority,
    RadarSetup,
    RadarSignal,
    RadarTrigger,
)
from app.schemas.search import SearchMarket

OPEN_MAX_AGE = timedelta(hours=24)  # hidden when scans have stopped confirming it
_PRIORITY = {HIGH: RadarPriority.HIGH, MEDIUM: RadarPriority.MEDIUM, LOW: RadarPriority.LOW}
_RANK = {p: rank for rank, p in _PRIORITY.items()}
_MARKETS: dict[str, tuple[str, ...]] = {
    "ALL": (),
    "GLOBAL": (Market.NASDAQ.value, Market.NYSE.value),
}

Holdings = Callable[[str], Awaitable[Collection[str]]]  # device id -> canonical symbols


class RadarService:
    def __init__(
        self,
        repo: RadarRepository,
        scanner: RadarScanner,
        *,
        watched: Holdings,
        held: Holdings,
        clock: Callable[[], datetime],
    ) -> None:
        self._repo = repo
        self._scanner = scanner
        self._watched = watched
        self._held = held
        self._clock = clock

    async def page(
        self,
        *,
        device_id: str | None,
        mine: bool,
        symbol: Symbol | None,
        setup: RadarSetup | None,
        direction: RadarDirection | None,
        min_priority: RadarPriority,
        market: SearchMarket,
        limit: int,
    ) -> RadarPage:
        if mine and device_id is None:
            raise ValidationAppError("mine=true requires the X-Device-Id header")
        watched = set(await self._watched(device_id)) if device_id else set()
        held = set(await self._held(device_id)) if device_id else set()
        symbols: set[str] | None = {symbol.canonical} if symbol else None
        if mine:
            symbols = (watched | held) & (symbols if symbols is not None else watched | held)
        rows = await self._repo.open_signals(
            seen_since=self._clock() - OPEN_MAX_AGE,
            symbols=symbols,
            setup=setup.value if setup else None,
            direction=direction,
            min_priority=_RANK[min_priority],
            market=_MARKETS.get(market, (market,)),
            limit=limit,
        )
        return RadarPage(
            items=[_signal(r, watched, held) for r in rows],
            scanned_at=self._scanner.scanned_at or await self._repo.last_seen(),
            universe_size=self._scanner.universe_size,
            disclaimer=get_disclaimer(),
        )

    async def briefs(self, symbols: Collection[str]) -> dict[str, list[RadarBrief]]:
        """Open signals by symbol, most important first."""
        if not symbols:
            return {}
        rows = await self._repo.open_signals(
            seen_since=self._clock() - OPEN_MAX_AGE, symbols=symbols
        )
        found: dict[str, list[RadarBrief]] = {}
        for r in rows:
            brief = RadarBrief(
                id=r.id,
                direction=r.direction,
                priority=_PRIORITY[r.priority],
                triggers=[RadarTrigger(t) for t in r.triggers],
                alert_at=r.alert_at,
            )
            found.setdefault(r.symbol, []).append(brief)
        return found


def _signal(row: RadarSignalRow, watched: set[str], held: set[str]) -> RadarSignal:
    setups = [s for s in RadarSetup if getattr(row, s.value)]
    return RadarSignal(
        id=row.id,
        symbol=row.symbol,
        market=Market(row.market),
        name=row.name,
        direction=row.direction,
        priority=_PRIORITY[row.priority],
        setups=setups,
        triggers=[RadarTrigger(t) for t in row.triggers],
        technical_score=row.technical_score,
        summary=row.summary,
        mode="llm" if row.summary_model else "template",
        catalysts=[RadarCatalyst.model_validate(c) for c in row.catalysts],
        detected_at=row.detected_at,
        alert_at=row.alert_at,
        data_as_of=row.data_as_of,
        in_watchlist=row.symbol in watched,
        in_portfolio=row.symbol in held,
    )
