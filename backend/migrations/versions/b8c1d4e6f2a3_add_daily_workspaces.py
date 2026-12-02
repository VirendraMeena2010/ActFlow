"""Persist scoped operational dates without changing existing work or conversations.

Revision ID: b8c1d4e6f2a3
Revises: a7b9d3e5f1c2
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "b8c1d4e6f2a3"
down_revision: str | None = "a7b9d3e5f1c2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_workspaces_id_organization_type",
        "workspaces",
        ["id", "organization_id", "workspace_type"],
    )
    op.create_table(
        "daily_workspaces",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("workspace_type", sa.String(32), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("operational_date", sa.Date(), nullable=False),
        sa.Column("timezone", sa.String(64), nullable=False),
        sa.Column("day_start_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("day_end_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("initialized_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["workspace_id", "organization_id", "workspace_type"],
            ["workspaces.id", "workspaces.organization_id", "workspaces.workspace_type"],
            ondelete="CASCADE",
            name="fk_daily_workspaces_workspace_scope",
        ),
        sa.UniqueConstraint(
            "workspace_id", "user_id", "operational_date", name="uq_daily_workspaces_owner_date"
        ),
        sa.CheckConstraint("workspace_type = 'daily'", name="ck_daily_workspaces_daily_type"),
        sa.CheckConstraint("day_start_at < day_end_at", name="ck_daily_workspaces_day_bounds"),
        sa.CheckConstraint("length(timezone) > 0", name="ck_daily_workspaces_timezone"),
    )
    op.create_index(
        "ix_daily_workspaces_organization_date",
        "daily_workspaces",
        ["organization_id", "operational_date"],
    )
    op.create_index("ix_daily_workspaces_user_id", "daily_workspaces", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_daily_workspaces_user_id", table_name="daily_workspaces")
    op.drop_index("ix_daily_workspaces_organization_date", table_name="daily_workspaces")
    op.drop_table("daily_workspaces")
    op.drop_constraint("uq_workspaces_id_organization_type", "workspaces", type_="unique")
