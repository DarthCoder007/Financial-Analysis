"""Engine/session factory and schema initialization."""

import asyncio
from pathlib import Path

import structlog
from sqlalchemy import event
from sqlalchemy.engine.interfaces import DBAPIConnection
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine
from sqlalchemy.pool import ConnectionPoolEntry, StaticPool

from app.core.config import Settings
from app.db.base import Base

log = structlog.get_logger(__name__)

BACKEND_DIR = Path(__file__).resolve().parents[2]


def build_engine(database_url: str) -> AsyncEngine:
    is_sqlite = database_url.startswith("sqlite")
    in_memory = is_sqlite and (":memory:" in database_url or database_url.endswith("://"))
    # Statement parameters (e-mail, password hash) must not end up in error messages and logs.
    kwargs: dict[str, object] = {"hide_parameters": True}
    if in_memory:
        # One shared connection so every session sees the same in-memory database.
        kwargs |= {"poolclass": StaticPool, "connect_args": {"check_same_thread": False}}
    engine = create_async_engine(database_url, **kwargs)

    if is_sqlite:

        @event.listens_for(engine.sync_engine, "connect")
        def _sqlite_pragmas(dbapi_conn: DBAPIConnection, _: ConnectionPoolEntry) -> None:
            cursor = dbapi_conn.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            if not in_memory:
                cursor.execute("PRAGMA journal_mode=WAL")
            cursor.close()

    return engine


def build_sessionmaker(engine: AsyncEngine) -> async_sessionmaker:  # type: ignore[type-arg]
    return async_sessionmaker(engine, expire_on_commit=False)


async def init_schema(engine: AsyncEngine, settings: Settings) -> None:
    match settings.db_init:
        case "create_all":
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
        case "alembic":
            # env.py runs its own event loop, so run it off the server loop.
            await asyncio.to_thread(run_migrations, settings.database_url)
        case "off":
            return
    log.info("db_ready", mode=settings.db_init)


def run_migrations(database_url: str) -> None:
    from alembic.config import Config

    from alembic import command

    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", database_url)
    cfg.attributes["configure_logger"] = False
    command.upgrade(cfg, "head")
