"""ORM models. Schema changes require an Alembic migration (backend/alembic/versions)."""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, UTCDateTime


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
    """Per-device watchlist (MVP: anonymous device id from the X-Device-Id header)."""

    __tablename__ = "watchlist_items"

    device_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    symbol: Mapped[str] = mapped_column(String(32), primary_key=True, index=True)
    added_at: Mapped[datetime] = mapped_column(UTCDateTime())
    # Last time the device opened the asset with a "Yeni KAP" badge (see WatchlistService).
    kap_seen_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class AnalysisReportRow(Base):
    """Every generated AnalysisReport (append-only). `payload` is the full API response; the other
    columns are copies used for lookup and for calibrating scenario probabilities later."""

    __tablename__ = "analysis_reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    symbol: Mapped[str] = mapped_column(String(32))
    horizon: Mapped[str] = mapped_column(String(16))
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
