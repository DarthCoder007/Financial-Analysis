"""Export and restore of one device's watchlist and positions."""

from collections.abc import Callable, Iterable
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.errors import InvalidSymbolError, ValidationAppError
from app.db.models import PortfolioPositionRow, WatchlistItemRow
from app.domain.symbols import Symbol, parse_symbol
from app.news.service import NewsService
from app.schemas.backup import Backup, BackupPosition, RestoreResult

ORDER_STEP = timedelta(milliseconds=1)  # lists are sorted by time: keeps the order of the file


class BackupService:
    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        *,
        news: NewsService,
        watchlist_max_items: int,
        portfolio_max_items: int,
        clock: Callable[[], datetime],
    ) -> None:
        self._sessionmaker = sessionmaker
        self._news = news
        self._max_watched = watchlist_max_items
        self._max_positions = portfolio_max_items
        self._clock = clock

    async def export(self, device_id: str) -> Backup:
        async with self._sessionmaker() as session:
            watched, held = await _rows(session, device_id)
        return Backup(
            format="finance-app-backup",
            version=1,
            exported_at=self._clock(),
            watchlist=[r.symbol for r in sorted(watched, key=lambda r: r.added_at, reverse=True)],
            positions=[
                BackupPosition(symbol=r.symbol, quantity=r.quantity, average_cost=r.average_cost)
                for r in sorted(held, key=lambda r: r.created_at, reverse=True)
            ],
        )

    async def restore(self, device_id: str, backup: Backup) -> RestoreResult:
        """All or nothing. Symbols are not looked up one by one (a full list would take minutes):
        an unknown one shows as an asset without a price."""
        symbols = _parse([*backup.watchlist, *(p.symbol for p in backup.positions)])
        wanted = list(dict.fromkeys(symbols[raw] for raw in backup.watchlist))
        positions = {symbols[p.symbol]: p for p in backup.positions}
        if len(positions) != len(backup.positions):
            raise ValidationAppError(
                "The backup contains an asset twice", details={"reason": "duplicate_position"}
            )
        now = self._clock()
        async with self._sessionmaker() as session, session.begin():
            watched_rows, held_rows = await _rows(session, device_id)
            watched = {r.symbol for r in watched_rows}
            held = {r.symbol: r for r in held_rows}
            new = [s for s in wanted if s.canonical not in watched]
            added = [s for s in positions if s.canonical not in held]
            _check_limit("watchlist", len(watched) + len(new), self._max_watched)
            _check_limit("portfolio", len(held) + len(added), self._max_positions)
            session.add_all(
                WatchlistItemRow(
                    device_id=device_id, symbol=s.canonical, added_at=now - i * ORDER_STEP
                )
                for i, s in enumerate(new)
            )
            for i, (symbol, position) in enumerate(positions.items()):
                row = held.get(symbol.canonical)
                if row is None:
                    row = PortfolioPositionRow(
                        device_id=device_id,
                        symbol=symbol.canonical,
                        created_at=now - i * ORDER_STEP,
                    )
                    session.add(row)
                row.quantity, row.average_cost = position.quantity, position.average_cost
                row.updated_at = now
        for symbol in {*wanted, *positions}:
            self._news.track(symbol)
        return RestoreResult(
            watchlist_added=len(new),
            watchlist_kept=len(wanted) - len(new),
            positions_added=len(added),
            positions_replaced=len(positions) - len(added),
        )


async def _rows(
    session: AsyncSession, device_id: str
) -> tuple[list[WatchlistItemRow], list[PortfolioPositionRow]]:
    watched = await session.scalars(
        select(WatchlistItemRow).where(WatchlistItemRow.device_id == device_id)
    )
    held = await session.scalars(
        select(PortfolioPositionRow).where(PortfolioPositionRow.device_id == device_id)
    )
    return list(watched.all()), list(held.all())


def _parse(raws: Iterable[str]) -> dict[str, Symbol]:
    symbols: dict[str, Symbol] = {}
    invalid: list[str] = []
    for raw in raws:
        try:
            symbols[raw] = parse_symbol(raw)
        except InvalidSymbolError:
            invalid.append(raw)
    if invalid:
        raise InvalidSymbolError(
            "The backup contains invalid symbols", details={"symbols": invalid[:10]}
        )
    return symbols


def _check_limit(name: str, count: int, limit: int) -> None:
    if count > limit:
        raise ValidationAppError(
            f"The {name} would have {count} items (max. {limit})",
            details={"max_items": limit, "list": name},
        )
