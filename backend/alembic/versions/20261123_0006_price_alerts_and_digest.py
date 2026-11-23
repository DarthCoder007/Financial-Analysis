"""price alerts and morning digest

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-23

"""

from collections.abc import Sequence

import sqlalchemy as sa

import app.db.base
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0006"
down_revision: str | Sequence[str] | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "price_alerts",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("device_id", sa.String(length=64), nullable=False),
        sa.Column("symbol", sa.String(length=32), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("threshold", sa.Float(), nullable=False),
        sa.Column("created_at", app.db.base.UTCDateTime(timezone=True), nullable=False),
        sa.Column("baseline_at", app.db.base.UTCDateTime(timezone=True), nullable=False),
        sa.Column("triggered_at", app.db.base.UTCDateTime(timezone=True), nullable=True),
        sa.Column("triggered_value", sa.Float(), nullable=True),
        sa.Column("data_as_of", app.db.base.UTCDateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_price_alerts")),
        sqlite_autoincrement=True,
    )
    with op.batch_alter_table("price_alerts", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_price_alerts_device_id"), ["device_id"], unique=False)
        batch_op.create_index(
            batch_op.f("ix_price_alerts_triggered_at"), ["triggered_at"], unique=False
        )
        batch_op.create_index(
            "uq_price_alerts_waiting",
            ["device_id", "symbol", "kind", "threshold"],
            unique=True,
            sqlite_where=sa.text("triggered_at IS NULL"),
            postgresql_where=sa.text("triggered_at IS NULL"),
        )

    op.create_table(
        "morning_digests",
        sa.Column("device_id", sa.String(length=64), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("bullets", sa.JSON(), nullable=False),
        sa.Column("closes", sa.JSON(), nullable=False),
        sa.Column("disclosures", sa.JSON(), nullable=False),
        sa.Column("llm_model", sa.String(length=64), nullable=True),
        sa.Column("prompt_version", sa.String(length=32), nullable=True),
        sa.Column("created_at", app.db.base.UTCDateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("device_id", "date", name=op.f("pk_morning_digests")),
    )
    with op.batch_alter_table("morning_digests", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_morning_digests_created_at"), ["created_at"], unique=False
        )


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table("morning_digests", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_morning_digests_created_at"))

    op.drop_table("morning_digests")
    with op.batch_alter_table("price_alerts", schema=None) as batch_op:
        batch_op.drop_index(
            "uq_price_alerts_waiting",
            sqlite_where=sa.text("triggered_at IS NULL"),
            postgresql_where=sa.text("triggered_at IS NULL"),
        )
        batch_op.drop_index(batch_op.f("ix_price_alerts_triggered_at"))
        batch_op.drop_index(batch_op.f("ix_price_alerts_device_id"))

    op.drop_table("price_alerts")
