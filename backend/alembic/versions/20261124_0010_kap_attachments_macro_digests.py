"""kap attachments and macro digests

Revision ID: 0010
Revises: 0009
Create Date: 2026-11-24

"""

from collections.abc import Sequence

import sqlalchemy as sa

import app.db.base
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0010"
down_revision: str | Sequence[str] | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "macro_digests",
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("facts", sa.JSON(), nullable=False),
        sa.Column("headlines", sa.JSON(), nullable=False),
        sa.Column("bullets", sa.JSON(), nullable=False),
        sa.Column("fingerprint", sa.String(length=64), nullable=False),
        sa.Column("llm_calls", sa.Integer(), server_default="0", nullable=False),
        sa.Column("llm_model", sa.String(length=64), nullable=True),
        sa.Column("prompt_version", sa.String(length=32), nullable=True),
        sa.Column("updated_at", app.db.base.UTCDateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("date", name=op.f("pk_macro_digests")),
    )
    with op.batch_alter_table("kap_details", schema=None) as batch_op:
        batch_op.add_column(sa.Column("attachment_url", sa.String(length=200), nullable=True))
        batch_op.add_column(sa.Column("attachment_status", sa.String(length=16), nullable=True))
        batch_op.add_column(sa.Column("attachment_text", sa.Text(), nullable=True))
        batch_op.add_column(
            sa.Column("attachment_at", app.db.base.UTCDateTime(timezone=True), nullable=True)
        )


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table("kap_details", schema=None) as batch_op:
        batch_op.drop_column("attachment_at")
        batch_op.drop_column("attachment_text")
        batch_op.drop_column("attachment_status")
        batch_op.drop_column("attachment_url")
    op.drop_table("macro_digests")
