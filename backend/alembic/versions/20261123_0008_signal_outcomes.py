"""signal outcomes

Revision ID: 0008
Revises: 0007
Create Date: 2026-11-23

"""

from collections.abc import Sequence

import sqlalchemy as sa

import app.db.base
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0008"
down_revision: str | Sequence[str] | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "signal_outcomes",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("source", sa.String(length=8), nullable=False),
        sa.Column("source_id", sa.Integer(), nullable=False),
        sa.Column("horizon", sa.Integer(), nullable=False),
        sa.Column("symbol", sa.String(length=32), nullable=False),
        sa.Column("market", sa.String(length=8), nullable=False),
        sa.Column("claim", sa.String(length=8), nullable=False),
        sa.Column("setups", sa.JSON(), nullable=False),
        sa.Column("regime", sa.String(length=16), nullable=True),
        sa.Column("rules_version", sa.String(length=32), nullable=False),
        sa.Column("audit_version", sa.String(length=32), nullable=False),
        sa.Column("signal_at", app.db.base.UTCDateTime(timezone=True), nullable=False),
        sa.Column("entry_date", sa.Date(), nullable=False),
        sa.Column("entry_close", sa.Float(), nullable=False),
        sa.Column("exit_date", sa.Date(), nullable=False),
        sa.Column("exit_close", sa.Float(), nullable=False),
        sa.Column("return_ratio", sa.Float(), nullable=False),
        sa.Column("threshold", sa.Float(), nullable=True),
        sa.Column("hit", sa.Boolean(), nullable=False),
        sa.Column("evaluated_at", app.db.base.UTCDateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_signal_outcomes")),
        sa.UniqueConstraint(
            "source",
            "source_id",
            "signal_at",
            "horizon",
            name=op.f("uq_signal_outcomes_signal"),
        ),
    )
    op.add_column("radar_signals", sa.Column("detected_setups", sa.JSON(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table("radar_signals") as batch:
        batch.drop_column("detected_setups")
    op.drop_table("signal_outcomes")
