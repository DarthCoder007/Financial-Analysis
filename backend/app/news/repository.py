"""Persistence for news: dedup on save, keyset-paginated reads, collector bookkeeping.

Dedup rules:
1. Same canonical URL (sha256) -> same item.
2. Same folded title (sha256) published within TITLE_DEDUP_WINDOW -> same item (syndicated copy
   on another outlet). The first stored copy wins; symbol tags are merged into it and the
   higher importance is kept. Applies to `kind="news"` only: KAP disclosures carry a unique
   disclosureIndex, and recurring notices legitimately share a title (e.g. daily
   "SPK İşlem Yasağı Nedeniyle Pay Duyurusu").
"""

import asyncio
import base64
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from pydantic import TypeAdapter
from sqlalchemy import and_, delete, exists, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import raiseload

from app.core.errors import ValidationAppError
from app.db.models import FetchStateRow, KapDetailRow, NewsItemRow, NewsItemSymbolRow
from app.news.normalize import canonical_url, sha256, title_hash
from app.news.types import IMPORTANCE_RANK, Importance, RawNewsItem
from app.schemas.common import Instant

TITLE_DEDUP_WINDOW = timedelta(hours=36)
TITLE_DEDUP_KINDS = ("news",)
_CHUNK = 400
_INSTANT: TypeAdapter[datetime] = TypeAdapter(Instant)


@dataclass(frozen=True, slots=True)
class SaveStats:
    seen: int
    new: int
    duplicates: int


@dataclass(frozen=True, slots=True)
class NewsQuery:
    symbol: str | None = None
    symbols: tuple[str, ...] | None = None  # any of these; empty matches nothing
    region: str | None = None
    kinds: tuple[str, ...] = ()
    since: datetime | None = None
    cursor: str | None = None
    limit: int = 20


@dataclass(frozen=True, slots=True)
class SentimentUpdate:
    news_id: str
    label: str
    score: float
    confidence: float
    material: bool
    reason: str | None
    model: str
    prompt_version: str
    scored_at: datetime


def encode_cursor(row: NewsItemRow) -> str:
    raw = f"{row.published_at.isoformat()}|{row.id}"
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


def decode_cursor(cursor: str) -> tuple[datetime, str]:
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        published, _, item_id = base64.urlsafe_b64decode(padded).decode().partition("|")
        ts = datetime.fromisoformat(published)
        if not item_id:
            raise ValueError
        return _INSTANT.validate_python(ts), item_id  # pydantic's error is a ValueError
    except (ValueError, UnicodeDecodeError):
        raise ValidationAppError("Invalid cursor") from None


def item_id(item: RawNewsItem, url_hash: str) -> str:
    if item.kind == "kap_disclosure" and item.external_id:
        return f"kap-{item.external_id}"
    return f"news-{url_hash[:24]}"


class NewsRepository:
    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession]) -> None:
        self._sessionmaker = sessionmaker
        # SQLite has a single writer; serializing writes also makes dedup race-free in-process.
        self._write_lock = asyncio.Lock()

    async def save(self, items: list[RawNewsItem]) -> SaveStats:
        if not items:
            return SaveStats(0, 0, 0)
        prepared: dict[str, tuple[RawNewsItem, str]] = {}  # url_hash -> (item, title_hash)
        for item in items:
            uh = sha256(canonical_url(item.url))
            if uh in prepared:
                _merge_raw(prepared[uh][0], item)
            else:
                prepared[uh] = (item, title_hash(item.title))

        async with self._write_lock, self._sessionmaker() as session, session.begin():
            by_url = await self._load_by_url(session, list(prepared))
            by_title = await self._load_by_title(session, prepared)
            new = 0
            for uh, (item, th) in prepared.items():
                row = by_url.get(uh)
                if row is None and item.kind in TITLE_DEDUP_KINDS:
                    row = _title_match(by_title.get(th, []), item.published_at)
                if row is not None:
                    _merge_into_row(row, item)
                    continue
                row = _to_row(item, uh, th)
                session.add(row)
                by_url[uh] = row
                if item.kind in TITLE_DEDUP_KINDS:
                    by_title.setdefault(th, []).append(row)
                new += 1
        return SaveStats(seen=len(items), new=new, duplicates=len(items) - new)

    async def _load_by_url(
        self, session: AsyncSession, hashes: list[str]
    ) -> dict[str, NewsItemRow]:
        found: dict[str, NewsItemRow] = {}
        for i in range(0, len(hashes), _CHUNK):
            stmt = select(NewsItemRow).where(NewsItemRow.url_hash.in_(hashes[i : i + _CHUNK]))
            for row in (await session.scalars(stmt)).all():
                found[row.url_hash] = row
        return found

    async def _load_by_title(
        self, session: AsyncSession, prepared: dict[str, tuple[RawNewsItem, str]]
    ) -> dict[str, list[NewsItemRow]]:
        hashes = list({th for _, th in prepared.values()})
        times = [item.published_at for item, _ in prepared.values()]
        lo, hi = min(times) - TITLE_DEDUP_WINDOW, max(times) + TITLE_DEDUP_WINDOW
        found: dict[str, list[NewsItemRow]] = {}
        for i in range(0, len(hashes), _CHUNK):
            stmt = select(NewsItemRow).where(
                NewsItemRow.title_hash.in_(hashes[i : i + _CHUNK]),
                NewsItemRow.published_at.between(lo, hi),
                NewsItemRow.kind.in_(TITLE_DEDUP_KINDS),
            )
            for row in (await session.scalars(stmt)).all():
                found.setdefault(row.title_hash, []).append(row)
        return found

    async def query(self, q: NewsQuery) -> tuple[list[NewsItemRow], str | None]:
        if q.symbols is not None and not q.symbols:
            return [], None
        stmt = select(NewsItemRow)
        if q.symbols:
            stmt = stmt.where(
                exists().where(
                    NewsItemSymbolRow.news_id == NewsItemRow.id,
                    NewsItemSymbolRow.symbol.in_(q.symbols),
                )
            )
        if q.symbol:
            stmt = stmt.where(
                exists().where(
                    NewsItemSymbolRow.news_id == NewsItemRow.id,
                    NewsItemSymbolRow.symbol == q.symbol,
                )
            )
        if q.region:
            stmt = stmt.where(NewsItemRow.region == q.region)
        if q.kinds:
            stmt = stmt.where(NewsItemRow.kind.in_(q.kinds))
        if q.since:
            stmt = stmt.where(NewsItemRow.published_at >= q.since)
        if q.cursor:
            ts, cid = decode_cursor(q.cursor)
            stmt = stmt.where(
                or_(
                    NewsItemRow.published_at < ts,
                    and_(NewsItemRow.published_at == ts, NewsItemRow.id < cid),
                )
            )
        stmt = stmt.order_by(NewsItemRow.published_at.desc(), NewsItemRow.id.desc()).limit(
            q.limit + 1
        )
        async with self._sessionmaker() as session:
            rows = list((await session.scalars(stmt)).all())
        next_cursor = encode_cursor(rows[q.limit - 1]) if len(rows) > q.limit else None
        return rows[: q.limit], next_cursor

    async def record_fetch(
        self, source: str, *, at: datetime, stats: SaveStats | None, error: str | None
    ) -> None:
        async with self._write_lock, self._sessionmaker() as session, session.begin():
            row = await session.get(FetchStateRow, source)
            if row is None:
                row = FetchStateRow(source=source, items_seen=0, items_new=0)
                session.add(row)
            row.last_attempt_at = at
            if error:
                row.last_error, row.last_error_at = error[:500], at
            else:
                row.last_success_at = at
                row.items_seen = stats.seen if stats else 0
                row.items_new = stats.new if stats else 0

    async def fetch_states(self) -> list[FetchStateRow]:
        async with self._sessionmaker() as session:
            return list(
                (await session.scalars(select(FetchStateRow).order_by(FetchStateRow.source))).all()
            )

    # ── sentiment ────────────────────────────────────────
    async def pending_sentiment(
        self,
        *,
        limit: int,
        max_attempts: int,
        symbol: str | None = None,
        since: datetime | None = None,
        tagged_only: bool = False,
    ) -> list[NewsItemRow]:
        """Unscored items, newest first (each item is scored once; failures retry up to N)."""
        tagged = exists().where(NewsItemSymbolRow.news_id == NewsItemRow.id)
        stmt = select(NewsItemRow).where(
            NewsItemRow.sentiment_scored_at.is_(None),
            NewsItemRow.sentiment_attempts < max_attempts,
        )
        if symbol:
            stmt = stmt.where(tagged.where(NewsItemSymbolRow.symbol == symbol))
        elif tagged_only:
            stmt = stmt.where(tagged)
        if since:
            stmt = stmt.where(NewsItemRow.published_at >= since)
        stmt = stmt.order_by(NewsItemRow.published_at.desc(), NewsItemRow.id.desc()).limit(limit)
        async with self._sessionmaker() as session:
            return list((await session.scalars(stmt)).all())

    async def save_sentiment(self, updates: list[SentimentUpdate]) -> int:
        if not updates:
            return 0
        async with self._write_lock, self._sessionmaker() as session, session.begin():
            for u in updates:
                await session.execute(
                    update(NewsItemRow)
                    .where(NewsItemRow.id == u.news_id, NewsItemRow.sentiment_scored_at.is_(None))
                    .values(
                        sentiment_label=u.label,
                        sentiment_score=u.score,
                        sentiment_confidence=u.confidence,
                        sentiment_material=u.material,
                        sentiment_reason=u.reason,
                        sentiment_model=u.model,
                        sentiment_prompt_version=u.prompt_version,
                        sentiment_scored_at=u.scored_at,
                        sentiment_error=None,
                    )
                )
        return len(updates)

    async def mark_sentiment_failed(self, ids: list[str], error: str) -> None:
        if not ids:
            return
        async with self._write_lock, self._sessionmaker() as session, session.begin():
            await session.execute(
                update(NewsItemRow)
                .where(NewsItemRow.id.in_(ids))
                .values(
                    sentiment_attempts=NewsItemRow.sentiment_attempts + 1,
                    sentiment_error=error[:300],
                )
            )

    async def items_for_symbol(
        self, symbol: str, *, since: datetime, limit: int = 300
    ) -> list[NewsItemRow]:
        stmt = (
            select(NewsItemRow)
            .where(
                exists().where(
                    NewsItemSymbolRow.news_id == NewsItemRow.id,
                    NewsItemSymbolRow.symbol == symbol,
                ),
                NewsItemRow.published_at >= since,
            )
            .order_by(NewsItemRow.published_at.desc(), NewsItemRow.id.desc())
            .limit(limit)
        )
        async with self._sessionmaker() as session:
            return list((await session.scalars(stmt)).all())

    async def material_disclosures(
        self, symbols: list[str], *, since: datetime
    ) -> list[tuple[str, NewsItemRow]]:
        """(symbol, item) pairs: high-importance KAP disclosures scored as financially material,
        newest first. The items' `symbols` are not loaded."""
        stmt = (
            select(NewsItemSymbolRow.symbol, NewsItemRow)
            .options(raiseload(NewsItemRow.symbols))
            .join(NewsItemRow, NewsItemRow.id == NewsItemSymbolRow.news_id)
            .where(
                NewsItemSymbolRow.symbol.in_(symbols),
                NewsItemRow.kind == "kap_disclosure",
                NewsItemRow.importance == "high",
                NewsItemRow.sentiment_material.is_(True),
                NewsItemRow.sentiment_scored_at.is_not(None),
                NewsItemRow.published_at >= since,
            )
            .order_by(NewsItemRow.published_at.desc(), NewsItemRow.id.desc())
        )
        async with self._sessionmaker() as session:
            return [(symbol, row) for symbol, row in (await session.execute(stmt)).all()]

    async def material_items(
        self,
        symbols: Sequence[str],
        *,
        since: datetime,
        until: datetime | None = None,
        kind: str | None = None,
        label: str | None = None,
    ) -> list[tuple[str, NewsItemRow]]:
        """(symbol, item) pairs of items scored as financially material, newest first. The items'
        `symbols` are not loaded."""
        stmt = (
            select(NewsItemSymbolRow.symbol, NewsItemRow)
            .options(raiseload(NewsItemRow.symbols))
            .join(NewsItemRow, NewsItemRow.id == NewsItemSymbolRow.news_id)
            .where(
                NewsItemSymbolRow.symbol.in_(symbols),
                NewsItemRow.sentiment_material.is_(True),
                NewsItemRow.sentiment_scored_at.is_not(None),
                NewsItemRow.sentiment_score.is_not(None),
                NewsItemRow.published_at >= since,
            )
            .order_by(NewsItemRow.published_at.desc(), NewsItemRow.id.desc())
        )
        if until:
            stmt = stmt.where(NewsItemRow.published_at <= until)
        if kind:
            stmt = stmt.where(NewsItemRow.kind == kind)
        if label:
            stmt = stmt.where(NewsItemRow.sentiment_label == label)
        async with self._sessionmaker() as session:
            return [(symbol, row) for symbol, row in (await session.execute(stmt)).all()]

    async def general_items(
        self, sources: Collection[str], *, since: datetime, until: datetime
    ) -> list[NewsItemRow]:
        """Items of the given general feeds, newest first. Their `symbols` are not loaded."""
        stmt = (
            select(NewsItemRow)
            .options(raiseload(NewsItemRow.symbols))
            .where(
                NewsItemRow.source.in_(sorted(sources)),
                NewsItemRow.published_at >= since,
                NewsItemRow.published_at <= until,
            )
            .order_by(NewsItemRow.published_at.desc(), NewsItemRow.id.desc())
        )
        async with self._sessionmaker() as session:
            return list((await session.scalars(stmt)).all())

    async def new_disclosures(
        self, symbols: Sequence[str], *, since: datetime, until: datetime
    ) -> list[tuple[str, NewsItemRow]]:
        """(symbol, disclosure) pairs that are important by type or scored as financially material,
        newest first. The items' `symbols` are not loaded."""
        stmt = (
            select(NewsItemSymbolRow.symbol, NewsItemRow)
            .options(raiseload(NewsItemRow.symbols))
            .join(NewsItemRow, NewsItemRow.id == NewsItemSymbolRow.news_id)
            .where(
                NewsItemSymbolRow.symbol.in_(symbols),
                NewsItemRow.kind == "kap_disclosure",
                or_(NewsItemRow.importance == "high", NewsItemRow.sentiment_material.is_(True)),
                NewsItemRow.published_at > since,
                NewsItemRow.published_at <= until,
            )
            .order_by(NewsItemRow.published_at.desc(), NewsItemRow.id.desc())
        )
        async with self._sessionmaker() as session:
            return [(symbol, row) for symbol, row in (await session.execute(stmt)).all()]

    async def recent_items(
        self, symbols: Sequence[str], *, since: datetime
    ) -> list[tuple[str, NewsItemRow]]:
        """(symbol, item) pairs of news and disclosures published since `since`, newest first.
        Items scored as noise are left out. The items' `symbols` are not loaded."""
        if not symbols:
            return []
        stmt = (
            select(NewsItemSymbolRow.symbol, NewsItemRow)
            .options(raiseload(NewsItemRow.symbols))
            .join(NewsItemRow, NewsItemRow.id == NewsItemSymbolRow.news_id)
            .where(
                NewsItemSymbolRow.symbol.in_(sorted(set(symbols))),
                NewsItemRow.kind.in_(("news", "kap_disclosure")),
                or_(
                    NewsItemRow.sentiment_material.is_(None),
                    NewsItemRow.sentiment_material.is_(True),
                ),
                NewsItemRow.published_at >= since,
            )
            .order_by(NewsItemRow.published_at.desc(), NewsItemRow.id.desc())
        )
        async with self._sessionmaker() as session:
            return [(symbol, row) for symbol, row in (await session.execute(stmt)).all()]

    async def mention_counts(self, news_ids: Collection[str]) -> dict[str, int]:
        """Number of assets each item is tagged with."""
        ids = sorted(set(news_ids))
        counts: dict[str, int] = {}
        async with self._sessionmaker() as session:
            for i in range(0, len(ids), _CHUNK):
                stmt = (
                    select(NewsItemSymbolRow.news_id, func.count())
                    .where(NewsItemSymbolRow.news_id.in_(ids[i : i + _CHUNK]))
                    .group_by(NewsItemSymbolRow.news_id)
                )
                counts.update((row[0], row[1]) for row in await session.execute(stmt))
        return counts

    # ── disclosure bodies ────────────────────────────────
    async def pending_details(
        self,
        symbols: Collection[str],
        *,
        since: datetime,
        max_attempts: int,
        limit: int,
        material: bool = False,
    ) -> list[tuple[NewsItemRow, KapDetailRow | None]]:
        """(disclosure, what is already known) without an extracted catalyst, newest first.
        `material`: only those scored as financially material, or important and not scored yet."""
        stmt = (
            select(NewsItemRow, KapDetailRow)
            .outerjoin(KapDetailRow, KapDetailRow.news_id == NewsItemRow.id)
            .where(
                exists().where(
                    NewsItemSymbolRow.news_id == NewsItemRow.id,
                    NewsItemSymbolRow.symbol.in_(symbols),
                ),
                NewsItemRow.kind == "kap_disclosure",
                NewsItemRow.importance.in_(("high", "medium")),
                NewsItemRow.external_id.is_not(None),
                NewsItemRow.published_at >= since,
                KapDetailRow.extracted_at.is_(None),
                func.coalesce(KapDetailRow.attempts, 0) < max_attempts,
            )
            .order_by(NewsItemRow.published_at.desc(), NewsItemRow.id.desc())
            .limit(limit)
        )
        if material:
            stmt = stmt.where(
                or_(
                    NewsItemRow.sentiment_material.is_(True),
                    and_(
                        NewsItemRow.sentiment_material.is_(None),
                        NewsItemRow.importance == "high",
                    ),
                )
            )
        async with self._sessionmaker() as session:
            return [(row, detail) for row, detail in (await session.execute(stmt)).all()]

    async def detail_requests(self, since: datetime) -> tuple[int, int]:
        """(disclosure pages, attachments) requested from KAP since then."""
        stmt = select(
            func.count().filter(KapDetailRow.fetched_at >= since),
            func.count().filter(KapDetailRow.attachment_at >= since),
        )
        async with self._sessionmaker() as session:
            pages, files = (await session.execute(stmt)).one()
        return int(pages), int(files)

    async def save_detail(self, news_id: str, **values: object) -> None:
        """Creates or updates the detail row of a disclosure."""
        async with self._write_lock, self._sessionmaker() as session, session.begin():
            row = await session.get(KapDetailRow, news_id)
            if row is None:
                row = KapDetailRow(news_id=news_id, attempts=0)
                session.add(row)
            for name, value in values.items():
                setattr(row, name, value)

    async def detail_failed(self, news_id: str, error: str) -> None:
        async with self._write_lock, self._sessionmaker() as session, session.begin():
            row = await session.get(KapDetailRow, news_id)
            if row is None:
                row = KapDetailRow(news_id=news_id, attempts=0)
                session.add(row)
            row.attempts += 1
            row.error = error[:300]

    async def details(self, news_ids: Collection[str]) -> dict[str, KapDetailRow]:
        """Extracted catalysts by news id."""
        ids = sorted(set(news_ids))
        found: dict[str, KapDetailRow] = {}
        async with self._sessionmaker() as session:
            for i in range(0, len(ids), _CHUNK):
                stmt = select(KapDetailRow).where(
                    KapDetailRow.news_id.in_(ids[i : i + _CHUNK]),
                    KapDetailRow.extracted_at.is_not(None),
                )
                found.update((r.news_id, r) for r in (await session.scalars(stmt)).all())
        return found

    async def latest_impacts(
        self, symbols: Collection[str], *, since: datetime, max_mentions: int
    ) -> dict[str, tuple[NewsItemRow, KapDetailRow]]:
        """Newest disclosure with an impact sentence by symbol. One that names more than
        `max_mentions` symbols does not say whom its sentence is about."""
        mentions = (
            select(func.count())
            .where(NewsItemSymbolRow.news_id == NewsItemRow.id)
            .correlate(NewsItemRow)
            .scalar_subquery()
        )
        tagged = NewsItemSymbolRow.__table__.alias()
        stmt = (
            select(tagged.c.symbol, NewsItemRow, KapDetailRow)
            .join(tagged, tagged.c.news_id == NewsItemRow.id)
            .join(KapDetailRow, KapDetailRow.news_id == NewsItemRow.id)
            .options(raiseload(NewsItemRow.symbols))
            .where(
                tagged.c.symbol.in_(symbols),
                NewsItemRow.published_at >= since,
                KapDetailRow.catalyst_type.is_not(None),
                KapDetailRow.impact_summary.is_not(None),
                mentions <= max_mentions,
            )
            .order_by(NewsItemRow.published_at.desc(), NewsItemRow.id.desc())
        )
        found: dict[str, tuple[NewsItemRow, KapDetailRow]] = {}
        async with self._sessionmaker() as session:
            for symbol, item, detail in (await session.execute(stmt)).all():
                found.setdefault(symbol, (item, detail))
        return found

    async def prune(self, older_than: datetime) -> int:
        async with self._write_lock, self._sessionmaker() as session, session.begin():
            result = await session.execute(
                delete(NewsItemRow).where(NewsItemRow.published_at < older_than)
            )
            return int(getattr(result, "rowcount", 0) or 0)


def _title_match(candidates: list[NewsItemRow], published_at: datetime) -> NewsItemRow | None:
    for row in candidates:
        if abs(row.published_at - published_at) <= TITLE_DEDUP_WINDOW:
            return row
    return None


def _max_importance(a: str, b: str) -> Importance:
    ra, rb = IMPORTANCE_RANK.get(a, 0), IMPORTANCE_RANK.get(b, 0)  # type: ignore[call-overload]
    return a if ra >= rb else b  # type: ignore[return-value]


def _merge_raw(target: RawNewsItem, other: RawNewsItem) -> None:
    for symbol, match in other.symbols.items():
        target.add_symbol(symbol, match)
    target.importance = _max_importance(target.importance, other.importance)


def _merge_into_row(row: NewsItemRow, item: RawNewsItem) -> None:
    existing = {s.symbol: s for s in row.symbols}
    for symbol, match in item.symbols.items():
        current = existing.get(symbol)
        if current is None:
            row.symbols.append(NewsItemSymbolRow(symbol=symbol, match=match))
        elif match == "source" and current.match != "source":
            current.match = "source"
    row.importance = _max_importance(row.importance, item.importance)
    if row.summary is None and item.summary:
        row.summary = item.summary


def _to_row(item: RawNewsItem, url_hash: str, t_hash: str) -> NewsItemRow:
    return NewsItemRow(
        id=item_id(item, url_hash),
        kind=item.kind,
        source=item.source,
        source_name=item.source_name,
        region=item.region,
        language=item.language,
        title=item.title,
        summary=item.summary,
        url=item.url,
        url_hash=url_hash,
        title_hash=t_hash,
        category=item.category,
        importance=item.importance,
        external_id=item.external_id,
        published_at=item.published_at,
        fetched_at=item.fetched_at,
        symbols=[NewsItemSymbolRow(symbol=s, match=m) for s, m in item.symbols.items()],
    )
