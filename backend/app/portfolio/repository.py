"""Per-device positions (table portfolio_positions)."""

from datetime import datetime

from sqlalchemy import delete, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.models import PortfolioPositionRow
from app.domain.symbols import Symbol, parse_symbol


class PortfolioRepository:
    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession]) -> None:
        self._sessionmaker = sessionmaker

    async def list_positions(self, device_id: str) -> list[PortfolioPositionRow]:
        stmt = (
            select(PortfolioPositionRow)
            .where(PortfolioPositionRow.device_id == device_id)
            .order_by(PortfolioPositionRow.created_at.desc(), PortfolioPositionRow.symbol)
        )
        async with self._sessionmaker() as session:
            return list((await session.scalars(stmt)).all())

    async def put(
        self, device_id: str, symbol: str, *, quantity: float, average_cost: float, at: datetime
    ) -> None:
        async with self._sessionmaker() as session, session.begin():
            row = await session.get(PortfolioPositionRow, (device_id, symbol))
            if row is None:
                row = PortfolioPositionRow(device_id=device_id, symbol=symbol, created_at=at)
                session.add(row)
            row.quantity, row.average_cost, row.updated_at = quantity, average_cost, at

    async def remove(self, device_id: str, symbol: str) -> None:
        async with self._sessionmaker() as session, session.begin():
            await session.execute(
                delete(PortfolioPositionRow).where(
                    PortfolioPositionRow.device_id == device_id,
                    PortfolioPositionRow.symbol == symbol,
                )
            )

    async def mark_alerts_seen(self, device_id: str, symbol: str, at: datetime) -> None:
        seen = PortfolioPositionRow.alerts_seen_at
        async with self._sessionmaker() as session, session.begin():
            await session.execute(
                update(PortfolioPositionRow)
                .where(
                    PortfolioPositionRow.device_id == device_id,
                    PortfolioPositionRow.symbol == symbol,
                    or_(seen.is_(None), seen < at),
                )
                .values(alerts_seen_at=at)
            )

    async def all_symbols(self) -> list[Symbol]:
        async with self._sessionmaker() as session:
            rows = await session.scalars(select(PortfolioPositionRow.symbol).distinct())
            return [parse_symbol(raw) for raw in sorted(rows.all())]
