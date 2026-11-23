"""radar and portfolio

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-23

"""

from collections.abc import Sequence

import sqlalchemy as sa

import app.db.base
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0005"
down_revision: str | Sequence[str] | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "portfolio_positions",
        sa.Column("device_id", sa.String(length=64), nullable=False),
        sa.Column("symbol", sa.String(length=32), nullable=False),
        sa.Column("quantity", sa.Float(), nullable=False),
        sa.Column("average_cost", sa.Float(), nullable=False),
        sa.Column("created_at", app.db.base.UTCDateTime(timezone=True), nullable=False),
        sa.Column("updated_at", app.db.base.UTCDateTime(timezone=True), nullable=False),
        sa.Column("alerts_seen_at", app.db.base.UTCDateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("device_id", "symbol", name=op.f("pk_portfolio_positions")),
    )
    with op.batch_alter_table("portfolio_positions", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_portfolio_positions_symbol"), ["symbol"], unique=False)

    op.create_table(
        "radar_signals",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("symbol", sa.String(length=32), nullable=False),
        sa.Column("market", sa.String(length=8), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=True),
        sa.Column("direction", sa.String(length=8), nullable=False),
        sa.Column("priority", sa.Integer(), nullable=False),
        sa.Column("technical_news", sa.Boolean(), nullable=False),
        sa.Column("technical", sa.Boolean(), nullable=False),
        sa.Column("catalyst", sa.Boolean(), nullable=False),
        sa.Column("triggers", sa.JSON(), nullable=False),
        sa.Column("catalysts", sa.JSON(), nullable=False),
        sa.Column("fingerprint", sa.String(length=64), nullable=False),
        sa.Column("technical_score", sa.Float(), nullable=True),
        sa.Column("data_as_of", app.db.base.UTCDateTime(timezone=True), nullable=True),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("summary_context", sa.Text(), nullable=False),
        sa.Column("summary_model", sa.String(length=64), nullable=True),
        sa.Column("summary_attempts", sa.Integer(), nullable=False),
        sa.Column("prompt_version", sa.String(length=32), nullable=True),
        sa.Column("rules_version", sa.String(length=32), nullable=False),
        sa.Column("detected_at", app.db.base.UTCDateTime(timezone=True), nullable=False),
        sa.Column("alert_at", app.db.base.UTCDateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", app.db.base.UTCDateTime(timezone=True), nullable=False),
        sa.Column("ended_at", app.db.base.UTCDateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_radar_signals")),
    )
    with op.batch_alter_table("radar_signals", schema=None) as batch_op:
        batch_op.create_index("ix_radar_signals_ended_at", ["ended_at"], unique=False)
        batch_op.create_index(
            "ix_radar_signals_lookup", ["symbol", "direction", "ended_at"], unique=False
        )
        batch_op.create_index(
            "uq_radar_signals_open",
            ["symbol", "direction"],
            unique=True,
            sqlite_where=sa.text("ended_at IS NULL"),
            postgresql_where=sa.text("ended_at IS NULL"),
        )


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table("radar_signals", schema=None) as batch_op:
        batch_op.drop_index(
            "uq_radar_signals_open",
            sqlite_where=sa.text("ended_at IS NULL"),
            postgresql_where=sa.text("ended_at IS NULL"),
        )
        batch_op.drop_index("ix_radar_signals_lookup")
        batch_op.drop_index("ix_radar_signals_ended_at")

    op.drop_table("radar_signals")
    with op.batch_alter_table("portfolio_positions", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_portfolio_positions_symbol"))

    op.drop_table("portfolio_positions")
