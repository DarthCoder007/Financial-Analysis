"""new AI generations per account or device and day

Revision ID: 0014
Revises: 0013
Create Date: 2026-11-26

"""

from collections.abc import Sequence

import sqlalchemy as sa

import app.db.base
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0014"
down_revision: str | Sequence[str] | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "llm_user_usage",
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("owner", sa.String(length=80), nullable=False),
        sa.Column("calls", sa.Integer(), server_default="0", nullable=False),
        sa.Column("updated_at", app.db.base.UTCDateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("date", "owner"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("llm_user_usage")
