from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect

from app.core.errors import ValidationAppError
from app.db.base import Base
from app.db.session import build_engine, build_sessionmaker, run_migrations
from app.news.repository import NewsQuery, NewsRepository
from app.news.types import RawNewsItem

T0 = datetime(2026, 11, 20, 9, 0, tzinfo=UTC)


def item(
    title: str,
    url: str,
    *,
    source: str = "bloomberght",
    at: datetime = T0,
    symbols: dict[str, str] | None = None,
    importance: str = "low",
    kind: str = "news",
    external_id: str | None = None,
    region: str = "TR",
) -> RawNewsItem:
    raw = RawNewsItem(
        kind=kind,  # type: ignore[arg-type]
        source=source,
        source_name=source,
        region=region,  # type: ignore[arg-type]
        language="tr",
        title=title,
        url=url,
        published_at=at,
        fetched_at=at,
        importance=importance,  # type: ignore[arg-type]
        external_id=external_id,
    )
    for s, m in (symbols or {}).items():
        raw.add_symbol(s, m)  # type: ignore[arg-type]
    return raw


@pytest.fixture
async def repo() -> AsyncIterator[NewsRepository]:
    engine = build_engine("sqlite+aiosqlite://")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield NewsRepository(build_sessionmaker(engine))
    await engine.dispose()


async def test_url_dedup_ignores_tracking_params(repo: NewsRepository) -> None:
    first = await repo.save([item("A", "https://x.test/a?utm_source=rss")])
    second = await repo.save([item("A", "http://x.test/a/", symbols={"BIST:THYAO": "name"})])
    assert (first.new, second.new, second.duplicates) == (1, 0, 1)
    rows, _ = await repo.query(NewsQuery())
    assert len(rows) == 1
    assert [s.symbol for s in rows[0].symbols] == ["BIST:THYAO"]  # tags merged into survivor


async def test_title_dedup_across_sources_within_window(repo: NewsRepository) -> None:
    await repo.save([item("Aselsan'dan yeni sözleşme", "https://a.test/1", source="aa")])
    stats = await repo.save(
        [
            item(
                "ASELSAN'DAN YENİ SÖZLEŞME!",
                "https://b.test/2",
                source="dunya",
                at=T0 + timedelta(hours=5),
                symbols={"BIST:ASELS": "name"},
                importance="medium",
            )
        ]
    )
    assert stats.new == 0
    rows, _ = await repo.query(NewsQuery())
    assert len(rows) == 1
    assert rows[0].source == "aa"  # first copy wins
    assert rows[0].importance == "medium"  # highest importance kept
    assert {s.symbol for s in rows[0].symbols} == {"BIST:ASELS"}


async def test_same_title_outside_window_is_new(repo: NewsRepository) -> None:
    await repo.save([item("Piyasalarda gün sonu", "https://a.test/1")])
    stats = await repo.save(
        [item("Piyasalarda gün sonu", "https://a.test/2", at=T0 + timedelta(days=3))]
    )
    assert stats.new == 1


async def test_in_batch_duplicates(repo: NewsRepository) -> None:
    stats = await repo.save(
        [
            item("X", "https://a.test/x", symbols={"NASDAQ:AAPL": "source"}),
            item("X", "https://a.test/x?utm_medium=feed", symbols={"NYSE:KO": "ticker"}),
            item("x!", "https://b.test/y"),  # same folded title, same time
        ]
    )
    assert (stats.seen, stats.new) == (3, 1)
    rows, _ = await repo.query(NewsQuery())
    assert {s.symbol for s in rows[0].symbols} == {"NASDAQ:AAPL", "NYSE:KO"}


async def test_kap_disclosures_with_same_title_are_not_merged(repo: NewsRepository) -> None:
    # Regression: recurring KAP notices share a title but are distinct disclosures.
    title = "BORSA İSTANBUL A.Ş. — SPK İşlem Yasağı Nedeniyle Pay Duyurusu"
    stats = await repo.save(
        [
            item(
                title,
                f"https://www.kap.org.tr/tr/Bildirim/{n}",
                kind="kap_disclosure",
                external_id=str(n),
                source="kap",
                at=T0 + timedelta(hours=n),
            )
            for n in (1, 2)
        ]
    )
    assert stats.new == 2


async def test_kap_ids_and_symbol_filter(repo: NewsRepository) -> None:
    await repo.save(
        [
            item(
                "KAP 1",
                "https://www.kap.org.tr/tr/Bildirim/1",
                kind="kap_disclosure",
                external_id="1",
                symbols={"BIST:THYAO": "source"},
                source="kap",
            ),
            item("Other", "https://a.test/o", symbols={"BIST:ASELS": "name"}),
        ]
    )
    rows, _ = await repo.query(NewsQuery(symbol="BIST:THYAO"))
    assert [r.id for r in rows] == ["kap-1"]
    rows, _ = await repo.query(NewsQuery(kinds=("news",)))
    assert [r.title for r in rows] == ["Other"]


async def test_keyset_pagination_is_stable(repo: NewsRepository) -> None:
    # 25 items, several sharing a timestamp, to exercise the (published_at, id) tie-break
    await repo.save(
        [item(f"N{i}", f"https://a.test/{i}", at=T0 + timedelta(minutes=i // 3)) for i in range(25)]
    )
    seen: list[str] = []
    cursor = None
    while True:
        rows, cursor = await repo.query(NewsQuery(limit=7, cursor=cursor))
        seen += [r.id for r in rows]
        if cursor is None:
            break
    assert len(seen) == len(set(seen)) == 25
    times = [r.published_at for r in (await repo.query(NewsQuery(limit=25)))[0]]
    assert times == sorted(times, reverse=True)


async def test_invalid_cursor(repo: NewsRepository) -> None:
    with pytest.raises(ValidationAppError):
        await repo.query(NewsQuery(cursor="not-a-cursor"))


async def test_timestamps_round_trip_as_utc(repo: NewsRepository) -> None:
    await repo.save([item("T", "https://a.test/t")])
    rows, _ = await repo.query(NewsQuery())
    assert rows[0].published_at == T0
    assert rows[0].published_at.tzinfo is not None


async def test_prune(repo: NewsRepository) -> None:
    await repo.save(
        [
            item("old", "https://a.test/old", at=T0 - timedelta(days=100)),
            item("new", "https://a.test/new"),
        ]
    )
    assert await repo.prune(T0 - timedelta(days=90)) == 1
    rows, _ = await repo.query(NewsQuery())
    assert [r.title for r in rows] == ["new"]


async def test_fetch_state(repo: NewsRepository) -> None:
    await repo.record_fetch("kap", at=T0, stats=None, error="KAP returned HTTP 503")
    states = await repo.fetch_states()
    assert states[0].last_error == "KAP returned HTTP 503"
    assert states[0].last_success_at is None


def test_alembic_migration_matches_models(tmp_path: Path) -> None:
    db = tmp_path / "mig.db"
    run_migrations(f"sqlite+aiosqlite:///{db.as_posix()}")
    engine = create_engine(f"sqlite:///{db.as_posix()}")
    with engine.connect() as conn:
        assert set(inspect(conn).get_table_names()) >= {
            "news_items",
            "news_item_symbols",
            "fetch_state",
            "price_alerts",
            "morning_digests",
            "signal_outcomes",
            "portfolio_transactions",
            "alembic_version",
        }
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    engine.dispose()
    assert diff == []


async def test_wire_labels_and_feed_params_do_not_split_a_story(repo: NewsRepository) -> None:
    """Live copies (2026-11-26): Investing.com prefixes Reuters' "Exclusive-", outlets append
    their name, Yahoo adds `.tsrc=rss`."""
    await repo.save([item("Fed holds rates steady", "https://a.test/1", source="investing_us")])
    stats = await repo.save(
        [
            item("Exclusive-Fed holds rates steady", "https://b.test/2", source="cnbc_economy"),
            item("Fed holds rates steady - Reuters", "https://c.test/3", source="marketwatch"),
            item("Apple immune to sell-off", "https://fool.test/a/?.tsrc=rss", source="yahoo"),
            item("Apple Immune To Sell-Off", "https://fool.test/a", source="nasdaq"),
        ]
    )
    assert stats.new == 1  # only the Apple story is new
    rows, _ = await repo.query(NewsQuery())
    assert len(rows) == 2


async def test_different_stories_with_a_label_stay_apart(repo: NewsRepository) -> None:
    stats = await repo.save(
        [
            item("SON DAKİKA | TCMB faizi sabit tuttu", "https://a.test/1"),
            item("TCMB faizi indirdi", "https://b.test/2"),
        ]
    )
    assert stats.new == 2


async def test_recent_items_leave_out_old_and_other_items(repo: NewsRepository) -> None:
    thyao = {"BIST:THYAO": "name"}
    await repo.save(
        [
            item("Yeni", "https://a.test/1", symbols=thyao),
            item("Eski", "https://a.test/2", at=T0 - timedelta(days=2), symbols=thyao),
            item("Başka", "https://a.test/3", symbols={"BIST:GARAN": "name"}),
        ]
    )
    found = await repo.recent_items(["BIST:THYAO"], since=T0 - timedelta(hours=24))
    assert [(s, r.title) for s, r in found] == [("BIST:THYAO", "Yeni")]
    assert await repo.recent_items([], since=T0) == []
