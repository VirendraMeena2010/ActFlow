"""Add employee mandatory password change state and position field.

Revision ID: e5f6a7b8c9d0
Revises: c1a4f9b2d3e4
Create Date: 2026-11-10 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e5f6a7b8c9d0"
down_revision: str | Sequence[str] | None = "c1a4f9b2d3e4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("must_change_password", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "organization_memberships",
        sa.Column("position", sa.String(length=255), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("organization_memberships", "position")
    op.drop_column("users", "must_change_password")
