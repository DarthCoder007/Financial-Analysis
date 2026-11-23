"""Stored digests (table morning_digests) and the assets of every device."""

import datetime as dt
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import delete, select, union
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.models import MorningDigestRow, PortfolioPositionRow, WatchlistItemRow


class DigestRepository:
    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession]) -> None:
        self._sessionmaker = sessionmaker

    async def assets_by_device(self) -> dict[str, frozenset[str]]:
        stmt = union(
            select(WatchlistItemRow.device_id, WatchlistItemRow.symbol),
            select(PortfolioPositionRow.device_id, PortfolioPositionRow.symbol),
        )
        found: dict[str, set[str]] = {}
        async with self._sessionmaker() as session:
            for device, symbol in await session.execute(stmt):
                found.setdefault(device, set()).add(symbol)
        return {device: frozenset(symbols) for device, symbols in found.items()}

    async def devices_done(self, day: dt.date) -> set[str]:
        stmt = select(MorningDigestRow.device_id).where(MorningDigestRow.date == day)
        async with self._sessionmaker() as session:
            return set((await session.scalars(stmt)).all())

    async def save(self, rows: Sequence[MorningDigestRow]) -> None:
        async with self._sessionmaker() as session, session.begin():
            session.add_all(rows)

    async def latest(self, device_id: str, *, since: datetime) -> MorningDigestRow | None:
        stmt = (
            select(MorningDigestRow)
            .where(MorningDigestRow.device_id == device_id, MorningDigestRow.created_at > since)
            .order_by(MorningDigestRow.date.desc())
            .limit(1)
        )
        async with self._sessionmaker() as session:
            return (await session.scalars(stmt)).first()

    async def prune(self, older_than: datetime) -> None:
        async with self._sessionmaker() as session, session.begin():
            await session.execute(
                delete(MorningDigestRow).where(MorningDigestRow.created_at < older_than)
            )
