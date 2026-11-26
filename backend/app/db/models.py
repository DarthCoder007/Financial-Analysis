"""ORM models. Schema changes require an Alembic migration (backend/alembic/versions)."""

import datetime as dt
from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Date,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
    true,
)
from sqlalchemy.engine.interfaces import ExecutionContext
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, UTCDateTime
from app.domain.owners import user_of


def _account(context: ExecutionContext) -> str | None:
    """Column default: the account of a new row follows from its owner key."""
    owner: str = context.get_current_parameters()["device_id"]  # type: ignore[attr-defined]
    return user_of(owner)


class UserRow(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)  # always lower case
    password_hash: Mapped[str] = mapped_column(String(255))  # Argon2id
    full_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime())
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())


class AuthSessionRow(Base):
    """One sign-in on one device; ends when it expires, on sign-out or when a used refresh token
    is presented again."""

    __tablename__ = "auth_sessions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime())
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime(), index=True)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class RefreshTokenRow(Base):
    """Only the SHA-256 of a token is stored. Used tokens stay until they expire, so that a second
    use is noticed."""

    __tablename__ = "refresh_tokens"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    session_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("auth_sessions.id", ondelete="CASCADE"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime())
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime(), index=True)
    used_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class NewsItemRow(Base):
    __tablename__ = "news_items"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    kind: Mapped[str] = mapped_column(String(32))
    source: Mapped[str] = mapped_column(String(64), index=True)
    source_name: Mapped[str] = mapped_column(String(128))
    region: Mapped[str] = mapped_column(String(8), index=True)
    language: Mapped[str] = mapped_column(String(8))
    title: Mapped[str] = mapped_column(String(500))
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    url: Mapped[str] = mapped_column(String(2048))
    url_hash: Mapped[str] = mapped_column(String(64), unique=True)
    title_hash: Mapped[str] = mapped_column(String(64), index=True)
    category: Mapped[str | None] = mapped_column(String(200), nullable=True)
    importance: Mapped[str] = mapped_column(String(8))
    external_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    published_at: Mapped[datetime] = mapped_column(UTCDateTime(), index=True)
    fetched_at: Mapped[datetime] = mapped_column(UTCDateTime())

    # Filled once per item by app/sentiment (never re-scored unless the prompt version is bumped).
    sentiment_label: Mapped[str | None] = mapped_column(String(16), nullable=True)
    sentiment_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    sentiment_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    sentiment_model: Mapped[str | None] = mapped_column(String(64), nullable=True)
    sentiment_material: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    sentiment_reason: Mapped[str | None] = mapped_column(String(300), nullable=True)
    sentiment_prompt_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    sentiment_scored_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    sentiment_attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    sentiment_error: Mapped[str | None] = mapped_column(String(300), nullable=True)

    symbols: Mapped[list["NewsItemSymbolRow"]] = relationship(
        back_populates="item", cascade="all, delete-orphan", lazy="selectin"
    )

    __table_args__ = (
        Index("ix_news_items_published_id", "published_at", "id"),
        Index("ix_news_items_sentiment_pending", "sentiment_scored_at", "published_at"),
    )


class NewsItemSymbolRow(Base):
    __tablename__ = "news_item_symbols"

    news_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("news_items.id", ondelete="CASCADE"), primary_key=True
    )
    symbol: Mapped[str] = mapped_column(String(32), primary_key=True, index=True)
    match: Mapped[str] = mapped_column(String(16))  # source | ticker | name | alias

    item: Mapped[NewsItemRow] = relationship(back_populates="symbols")


class KapDetailRow(Base):
    """Body text of a KAP disclosure and the catalyst extracted from it, each obtained once."""

    __tablename__ = "kap_details"

    news_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("news_items.id", ondelete="CASCADE"), primary_key=True
    )
    body: Mapped[str | None] = mapped_column(Text, nullable=True)
    # PDF attachment: "read", "no_text" (scanned or broken), "too_large", "failed" or "quota".
    # Any value means that the file is not requested again.
    attachment_url: Mapped[str | None] = mapped_column(String(200), nullable=True)
    attachment_status: Mapped[str | None] = mapped_column(String(16), nullable=True)
    attachment_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    attachment_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    error: Mapped[str | None] = mapped_column(String(300), nullable=True)
    catalyst_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    impact_summary: Mapped[str | None] = mapped_column(String(400), nullable=True)
    model: Mapped[str | None] = mapped_column(String(64), nullable=True)
    prompt_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    fetched_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    extracted_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class FetchStateRow(Base):
    """Health/bookkeeping per collector source (shown in /health)."""

    __tablename__ = "fetch_state"

    source: Mapped[str] = mapped_column(String(64), primary_key=True)
    last_attempt_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    last_success_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    last_error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    last_error_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    items_seen: Mapped[int] = mapped_column(Integer, default=0)
    items_new: Mapped[int] = mapped_column(Integer, default=0)


class WatchlistItemRow(Base):
    """Watchlist of one owner: `device_id` is the X-Device-Id of a guest or the key of an account
    (app/domain/owners.py)."""

    __tablename__ = "watchlist_items"

    device_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    # Set for rows of an account, null for guests (see app/domain/owners.py).
    user_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("users.id"), default=_account, index=True
    )
    symbol: Mapped[str] = mapped_column(String(32), primary_key=True, index=True)
    added_at: Mapped[datetime] = mapped_column(UTCDateTime())
    # Last time the device opened the asset with a "Yeni KAP" badge (see WatchlistService).
    kap_seen_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class PortfolioPositionRow(Base):
    """Position of one owner (see WatchlistItemRow)."""

    __tablename__ = "portfolio_positions"

    device_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    # Set for rows of an account, null for guests (see app/domain/owners.py).
    user_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("users.id"), default=_account, index=True
    )
    symbol: Mapped[str] = mapped_column(String(32), primary_key=True, index=True)
    quantity: Mapped[float] = mapped_column(Float)
    average_cost: Mapped[float] = mapped_column(Float)  # per unit, in the asset's currency
    created_at: Mapped[datetime] = mapped_column(UTCDateTime())
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime())
    # Newest alert the device has opened (radar signal or negative KAP disclosure).
    alerts_seen_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class PortfolioTransactionRow(Base):
    """What an owner bought, sold or received (append-only, the newest entry can be undone).
    The position before and after is kept: undo restores it only while it is unchanged."""

    __tablename__ = "portfolio_transactions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    device_id: Mapped[str] = mapped_column(String(64))
    # Set for rows of an account, null for guests (see app/domain/owners.py).
    user_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("users.id"), default=_account, index=True
    )
    symbol: Mapped[str] = mapped_column(String(32))
    kind: Mapped[str] = mapped_column(String(8))  # buy | sell | dividend
    executed_on: Mapped[dt.date] = mapped_column(Date)
    currency: Mapped[str] = mapped_column(String(8))
    quantity: Mapped[float | None] = mapped_column(Float, nullable=True)  # null: dividend
    price: Mapped[float | None] = mapped_column(Float, nullable=True)
    amount: Mapped[float] = mapped_column(Float)  # quantity * price, or the dividend received
    realized_pnl: Mapped[float | None] = mapped_column(Float, nullable=True)  # sell only
    # Null: no position.
    quantity_before: Mapped[float | None] = mapped_column(Float, nullable=True)
    average_cost_before: Mapped[float | None] = mapped_column(Float, nullable=True)
    quantity_after: Mapped[float | None] = mapped_column(Float, nullable=True)
    average_cost_after: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime())

    __table_args__ = (
        Index("ix_portfolio_transactions_lookup", "device_id", "symbol", "id"),
        {"sqlite_autoincrement": True},  # ids order the log: never reused after an undo
    )


class RadarSignalRow(Base):
    """One episode of a radar setup: the row stays open while the rules still match and is closed
    (`ended_at`) when they stop. At most one open row per symbol and direction."""

    __tablename__ = "radar_signals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    symbol: Mapped[str] = mapped_column(String(32))
    market: Mapped[str] = mapped_column(String(8))
    name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    direction: Mapped[str] = mapped_column(String(8))  # bullish | bearish | neutral
    priority: Mapped[int] = mapped_column(Integer)  # 3 high, 2 medium, 1 low
    # Which rules match (one signal can satisfy several).
    technical_news: Mapped[bool] = mapped_column(Boolean)
    technical: Mapped[bool] = mapped_column(Boolean)
    catalyst: Mapped[bool] = mapped_column(Boolean)
    # The same when the signal was first seen; null in rows older than the column.
    detected_setups: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    triggers: Mapped[list[str]] = mapped_column(JSON)
    catalysts: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    fingerprint: Mapped[str] = mapped_column(String(64))  # what matched, incl. bar date / news ids
    technical_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    data_as_of: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    summary: Mapped[str] = mapped_column(Text)
    summary_context: Mapped[str] = mapped_column(Text)  # computed facts the summary is based on
    summary_model: Mapped[str | None] = mapped_column(String(64), nullable=True)  # None = template
    summary_attempts: Mapped[int] = mapped_column(Integer, default=0)
    prompt_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    rules_version: Mapped[str] = mapped_column(String(32))
    detected_at: Mapped[datetime] = mapped_column(UTCDateTime())
    # detected_at, or the moment the priority last rose: "new" for notices and badges.
    alert_at: Mapped[datetime] = mapped_column(UTCDateTime())
    last_seen_at: Mapped[datetime] = mapped_column(UTCDateTime())
    ended_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

    __table_args__ = (
        Index(
            "uq_radar_signals_open",
            "symbol",
            "direction",
            unique=True,
            sqlite_where=text("ended_at IS NULL"),
            postgresql_where=text("ended_at IS NULL"),
        ),
        Index("ix_radar_signals_lookup", "symbol", "direction", "ended_at"),
        Index("ix_radar_signals_ended_at", "ended_at"),
    )


class PriceAlertRow(Base):
    """Threshold set by one owner (see WatchlistItemRow); reported once."""

    __tablename__ = "price_alerts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    device_id: Mapped[str] = mapped_column(String(64), index=True)
    # Set for rows of an account, null for guests (see app/domain/owners.py).
    user_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("users.id"), default=_account, index=True
    )
    symbol: Mapped[str] = mapped_column(String(32))
    kind: Mapped[str] = mapped_column(String(16))  # price_above | price_below | rsi_above | ...
    threshold: Mapped[float] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime())
    # Bar on which the condition was not met; older bars (fallback provider) are ignored.
    baseline_at: Mapped[datetime] = mapped_column(UTCDateTime())
    triggered_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True, index=True)
    triggered_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    data_as_of: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

    __table_args__ = (
        Index(
            "uq_price_alerts_waiting",
            "device_id",
            "symbol",
            "kind",
            "threshold",
            unique=True,
            sqlite_where=text("triggered_at IS NULL"),
            postgresql_where=text("triggered_at IS NULL"),
        ),
        {"sqlite_autoincrement": True},  # ids are never reused: phones remember shown alerts
    )


class MorningDigestRow(Base):
    """One overnight summary per owner (see WatchlistItemRow) and day (Europe/Istanbul)."""

    __tablename__ = "morning_digests"

    device_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    # Set for rows of an account, null for guests (see app/domain/owners.py).
    user_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("users.id"), default=_account, index=True
    )
    date: Mapped[dt.date] = mapped_column(Date, primary_key=True)
    bullets: Mapped[list[str]] = mapped_column(JSON)
    closes: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    disclosures: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    llm_model: Mapped[str | None] = mapped_column(String(64), nullable=True)  # None = template
    prompt_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), index=True)


class MacroDigestRow(Base):
    """Macro agenda of one day (Europe/Istanbul); rewritten when a session closes or a decision is
    reported."""

    __tablename__ = "macro_digests"

    date: Mapped[dt.date] = mapped_column(Date, primary_key=True)
    facts: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    headlines: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    bullets: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    fingerprint: Mapped[str] = mapped_column(String(64))  # inputs the bullets were written from
    llm_calls: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    llm_model: Mapped[str | None] = mapped_column(String(64), nullable=True)  # None = template
    prompt_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime())


class LLMUserUsageRow(Base):
    """New AI generations (reports, watchlist summaries) of one account or device on one Turkish
    calendar day (app/llm/budget.py, `UserQuota`)."""

    __tablename__ = "llm_user_usage"

    date: Mapped[dt.date] = mapped_column(Date, primary_key=True)
    owner: Mapped[str] = mapped_column(String(80), primary_key=True)
    calls: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime())


class LLMUsageRow(Base):
    """Calls, billed tokens and estimated cost of one model on one Turkish calendar day
    (app/llm/budget.py)."""

    __tablename__ = "llm_usage"

    date: Mapped[dt.date] = mapped_column(Date, primary_key=True)
    model: Mapped[str] = mapped_column(String(64), primary_key=True)
    calls: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    input_tokens: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    output_tokens: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    cache_read_tokens: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    cache_write_tokens: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    cost_microusd: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime())


class AnalysisReportRow(Base):
    """Every generated AnalysisReport (append-only). `payload` is the full API response; the other
    columns are copies used for lookup and for calibrating scenario probabilities later."""

    __tablename__ = "analysis_reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    symbol: Mapped[str] = mapped_column(String(32))
    horizon: Mapped[str] = mapped_column(String(16))
    lang: Mapped[str] = mapped_column(String(8), server_default="tr")  # language of the text
    generated_at: Mapped[datetime] = mapped_column(UTCDateTime(), index=True)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime())
    data_as_of: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    last_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    dominant_scenario: Mapped[str] = mapped_column(String(16))
    confidence: Mapped[str] = mapped_column(String(8))
    mode: Mapped[str] = mapped_column(String(16))
    fallback_reason: Mapped[str | None] = mapped_column(String(32), nullable=True)
    llm_model: Mapped[str | None] = mapped_column(String(64), nullable=True)
    prompt_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    scoring_version: Mapped[str] = mapped_column(String(32))
    disclaimer_version: Mapped[str] = mapped_column(String(32))
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)

    __table_args__ = (Index("ix_analysis_reports_lookup", "symbol", "horizon", "generated_at"),)


class SignalOutcomeRow(Base):
    """What happened after a radar signal or a report (app/audit). Kept when the signal itself is
    pruned: no foreign key."""

    __tablename__ = "signal_outcomes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source: Mapped[str] = mapped_column(String(8))  # radar | report
    source_id: Mapped[int] = mapped_column(Integer)
    horizon: Mapped[int] = mapped_column(Integer)  # trading days
    symbol: Mapped[str] = mapped_column(String(32))
    market: Mapped[str] = mapped_column(String(8))
    claim: Mapped[str] = mapped_column(String(8))  # direction or dominant scenario
    setups: Mapped[list[str]] = mapped_column(JSON)
    regime: Mapped[str | None] = mapped_column(String(16), nullable=True)
    rules_version: Mapped[str] = mapped_column(String(32))  # of the signal
    audit_version: Mapped[str] = mapped_column(String(32))
    signal_at: Mapped[datetime] = mapped_column(UTCDateTime())
    entry_date: Mapped[dt.date] = mapped_column(Date)
    entry_close: Mapped[float] = mapped_column(Float)
    exit_date: Mapped[dt.date] = mapped_column(Date)
    exit_close: Mapped[float] = mapped_column(Float)
    return_ratio: Mapped[float] = mapped_column(Float)
    threshold: Mapped[float | None] = mapped_column(Float, nullable=True)
    hit: Mapped[bool] = mapped_column(Boolean)
    evaluated_at: Mapped[datetime] = mapped_column(UTCDateTime())

    __table_args__ = (
        UniqueConstraint(
            "source", "source_id", "signal_at", "horizon", name="uq_signal_outcomes_signal"
        ),
    )
