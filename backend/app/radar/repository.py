"""Persistence and deduplication of radar signals (table radar_signals).

A signal is one open row per symbol and direction. While the rules keep matching the row is only
touched; a changed match updates it; when the rules stop matching it is closed. A match that comes
back unchanged within REOPEN_WINDOW (an unfinished daily bar can flicker) reopens its old row, so
the same setup is never announced twice.
"""

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.language import turkish
from app.db.models import RadarSignalRow
from app.domain.symbols import Symbol
from app.news.stories import NewsFlow
from app.radar.facts import chart_lines, fact_lines, template_summary
from app.radar.rules import MEDIUM, RULES_VERSION, Candidate, TechnicalView
from app.radar.summaries import PROMPT_VERSION, SummaryRequest, render_context, render_news

REOPEN_WINDOW = timedelta(days=3)
STORED_CATALYSTS = 3
SUMMARY_ATTEMPTS = 2
SETUPS = ("technical_news", "technical", "catalyst")  # flag columns


@dataclass(frozen=True, slots=True)
class Evaluation:
    symbol: Symbol
    name: str | None
    view: TechnicalView | None  # None: prices unavailable, technical state unknown
    candidates: Sequence[Candidate]
    flow: NewsFlow | None = None


@dataclass(frozen=True, slots=True)
class ReconcileStats:
    created: int = 0
    updated: int = 0
    ended: int = 0
    open: int = 0


class RadarRepository:
    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession]) -> None:
        self._sessionmaker = sessionmaker

    @turkish
    async def reconcile(self, evaluations: Sequence[Evaluation], now: datetime) -> ReconcileStats:
        """Makes the open rows match the evaluations. Symbols that were not evaluated have left
        the universe: their rows are closed."""
        created = updated = ended = 0
        async with self._sessionmaker() as session, session.begin():
            still_open = select(RadarSignalRow).where(RadarSignalRow.ended_at.is_(None))
            rows = (await session.scalars(still_open)).all()
            open_rows = {(r.symbol, r.direction): r for r in rows}
            recent = await self._recently_ended(session, now)
            for ev in evaluations:
                symbol = ev.symbol.canonical
                for c in ev.candidates:
                    row = open_rows.pop((symbol, c.direction), None)
                    if row is not None and ev.view is None and _technical(row):
                        row.last_seen_at = now  # cannot be re-checked without prices
                        continue
                    if row is None:
                        row = recent.get((symbol, c.direction, c.fingerprint))
                        if row is not None:
                            row.ended_at = None
                    if row is None:
                        session.add(_new_row(ev, c, now))
                        created += 1
                        continue
                    changed = row.fingerprint != c.fingerprint or row.priority != c.priority
                    if changed or _details_arrived(row, c):
                        _update_row(row, ev, c, now)
                        updated += 1
                    row.name = ev.name or row.name
                    row.last_seen_at = now
                    if ev.view is not None:
                        row.technical_score = ev.view.score
                        row.data_as_of = ev.view.as_of
            unknown = {e.symbol.canonical for e in evaluations if e.view is None}
            for (symbol, _), row in open_rows.items():
                if symbol in unknown and _technical(row):
                    continue  # kept as it is; readers hide it when it gets too old
                row.ended_at = now
                ended += 1
            await session.flush()
            count = await session.scalar(
                select(func.count()).where(RadarSignalRow.ended_at.is_(None))
            )
        return ReconcileStats(created, updated, ended, int(count or 0))

    async def _recently_ended(
        self, session: AsyncSession, now: datetime
    ) -> dict[tuple[str, str, str], RadarSignalRow]:
        stmt = (
            select(RadarSignalRow)
            .where(RadarSignalRow.ended_at >= now - REOPEN_WINDOW)
            .order_by(RadarSignalRow.ended_at)
        )
        rows = (await session.scalars(stmt)).all()
        return {(r.symbol, r.direction, r.fingerprint): r for r in rows}

    # ── summaries ────────────────────────────────────────
    async def pending_summaries(self, limit: int) -> list[SummaryRequest]:
        """Signals that still show a template. A single chart event (low priority) keeps it: there
        is nothing to explain beyond the event itself."""
        stmt = (
            select(RadarSignalRow)
            .where(
                RadarSignalRow.ended_at.is_(None),
                RadarSignalRow.summary_model.is_(None),
                RadarSignalRow.priority >= MEDIUM,
                RadarSignalRow.summary_attempts < SUMMARY_ATTEMPTS,
            )
            .order_by(RadarSignalRow.priority.desc(), RadarSignalRow.id)
            .limit(limit)
        )
        async with self._sessionmaker() as session:
            rows = (await session.scalars(stmt)).all()
        return [SummaryRequest(r.id, r.summary_context) for r in rows]

    async def save_summaries(
        self, batch: Sequence[SummaryRequest], accepted: dict[int, str], model: str
    ) -> None:
        """Counts an attempt for every signal of the batch. A signal that changed while its text
        was being written keeps its template."""
        async with self._sessionmaker() as session, session.begin():
            for r in batch:
                same = (RadarSignalRow.id == r.id, RadarSignalRow.summary_context == r.context)
                text = accepted.get(r.id)
                if text is None:
                    await session.execute(
                        update(RadarSignalRow)
                        .where(*same)
                        .values(summary_attempts=RadarSignalRow.summary_attempts + 1)
                    )
                else:
                    await session.execute(
                        update(RadarSignalRow)
                        .where(*same)
                        .values(summary=text, summary_model=model, prompt_version=PROMPT_VERSION)
                    )

    # ── reads ────────────────────────────────────────────
    async def open_signals(
        self,
        *,
        seen_since: datetime,
        symbols: Collection[str] | None = None,
        setup: str | None = None,
        direction: str | None = None,
        min_priority: int = 1,
        market: Sequence[str] = (),
        limit: int | None = None,
    ) -> list[RadarSignalRow]:
        stmt = select(RadarSignalRow).where(
            RadarSignalRow.ended_at.is_(None),
            RadarSignalRow.last_seen_at >= seen_since,
            RadarSignalRow.priority >= min_priority,
        )
        if symbols is not None:
            stmt = stmt.where(RadarSignalRow.symbol.in_(symbols))
        if setup:
            stmt = stmt.where(getattr(RadarSignalRow, setup).is_(True))
        if direction:
            stmt = stmt.where(RadarSignalRow.direction == direction)
        if market:
            stmt = stmt.where(RadarSignalRow.market.in_(market))
        stmt = stmt.order_by(
            RadarSignalRow.priority.desc(), RadarSignalRow.alert_at.desc(), RadarSignalRow.id.desc()
        ).limit(limit)
        async with self._sessionmaker() as session:
            return list((await session.scalars(stmt)).all())

    async def last_seen(self) -> datetime | None:
        async with self._sessionmaker() as session:
            value: datetime | None = await session.scalar(
                select(func.max(RadarSignalRow.last_seen_at))
            )
            return value

    async def prune(self, older_than: datetime) -> int:
        async with self._sessionmaker() as session, session.begin():
            result = await session.execute(
                delete(RadarSignalRow).where(RadarSignalRow.ended_at < older_than)
            )
            return int(getattr(result, "rowcount", 0) or 0)


def _details_arrived(row: RadarSignalRow, c: Candidate) -> bool:
    """The text of a disclosure behind the signal has been read since the row was written."""
    known = {x["id"]: x.get("impact_summary") for x in row.catalysts}
    return any(
        x.impact and x.id in known and known[x.id] != x.impact
        for x in c.catalysts[:STORED_CATALYSTS]
    )


def _technical(row: RadarSignalRow) -> bool:
    return row.technical or row.technical_news


def _new_row(ev: Evaluation, c: Candidate, now: datetime) -> RadarSignalRow:
    row = RadarSignalRow(
        symbol=ev.symbol.canonical,
        market=ev.symbol.market.value,
        name=ev.name,
        direction=c.direction,
        detected_at=now,
        alert_at=now,
        last_seen_at=now,
        priority=c.priority,
    )
    _fill(row, ev, c)
    row.detected_setups = [s for s in SETUPS if getattr(row, s)]
    return row


def _update_row(row: RadarSignalRow, ev: Evaluation, c: Candidate, now: datetime) -> None:
    if c.priority > row.priority:
        row.alert_at = now
    row.priority = c.priority
    _fill(row, ev, c)


def _fill(row: RadarSignalRow, ev: Evaluation, c: Candidate) -> None:
    row.technical_news, row.technical, row.catalyst = c.technical_news, c.technical, c.catalyst
    row.triggers = [t.value for t in c.triggers]
    row.catalysts = [
        {
            "id": x.id,
            "kind": x.kind,
            "title": x.title,
            "url": x.url,
            "source_name": x.source_name,
            "published_at": x.published_at.isoformat(),
            "label": x.label,
            "score": x.score,
            "catalyst_type": x.catalyst_type,
            "impact_summary": x.impact,
        }
        for x in c.catalysts[:STORED_CATALYSTS]
    ]
    row.fingerprint = c.fingerprint
    row.rules_version = RULES_VERSION
    row.technical_score = ev.view.score if ev.view else None
    row.data_as_of = ev.view.as_of if ev.view else None
    context = render_context(
        symbol=ev.symbol.canonical,
        name=ev.name,
        direction=c.direction,
        chart=chart_lines(c, ev.view),
        facts=fact_lines(c, ev.view, ev.flow),
        news=[
            render_news(x.source_name, x.label, x.title, x.impact)
            for x in c.catalysts[:STORED_CATALYSTS]
        ],
    )
    if context == row.summary_context:
        return  # e.g. the same event on a newer bar: the text still fits
    row.summary = template_summary(c, ev.view)
    row.summary_context = context
    row.summary_model = row.prompt_version = None
    row.summary_attempts = 0
