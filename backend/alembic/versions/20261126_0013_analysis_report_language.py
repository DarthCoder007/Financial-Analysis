"""language of a stored analysis report

Revision ID: 0013
Revises: 0012
Create Date: 2026-11-26

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0013"
down_revision: str | Sequence[str] | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table("analysis_reports") as batch:
        batch.add_column(
            sa.Column("lang", sa.String(length=8), server_default="tr", nullable=False)
        )


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table("analysis_reports") as batch:
        batch.drop_column("lang")
