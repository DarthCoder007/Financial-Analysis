"""Stored macro agendas (table macro_digests)."""

import datetime as dt
from datetime import datetime

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.models import MacroDigestRow


class MacroRepository:
    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession]) -> None:
        self._sessionmaker = sessionmaker

    async def get(self, day: dt.date) -> MacroDigestRow | None:
        async with self._sessionmaker() as session:
            return await session.get(MacroDigestRow, day)

    async def latest(self) -> MacroDigestRow | None:
        stmt = select(MacroDigestRow).order_by(MacroDigestRow.date.desc()).limit(1)
        async with self._sessionmaker() as session:
            return (await session.scalars(stmt)).first()

    async def save(self, row: MacroDigestRow) -> None:
        async with self._sessionmaker() as session, session.begin():
            await session.merge(row)

    async def touch(self, day: dt.date, at: datetime) -> None:
        """The inputs were checked and have not changed."""
        async with self._sessionmaker() as session, session.begin():
            await session.execute(
                update(MacroDigestRow).where(MacroDigestRow.date == day).values(updated_at=at)
            )

    async def prune(self, before: dt.date) -> None:
        async with self._sessionmaker() as session, session.begin():
            await session.execute(delete(MacroDigestRow).where(MacroDigestRow.date < before))
