"""Add durable, payload-free background job lifecycle records.

Revision ID: f8c2d4e6a9b1
Revises: f7b1c2d3e4a5
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "f8c2d4e6a9b1"
down_revision: str | Sequence[str] | None = "f7b1c2d3e4a5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "background_job_runs",
        sa.Column("id", sa.String(length=255), nullable=False),
        sa.Column("function_name", sa.String(length=128), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("status", sa.String(length=32), server_default="queued", nullable=False),
        sa.Column("attempt_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "enqueued_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_class", sa.String(length=128), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('queued', 'in_progress', 'succeeded', 'failed')",
            name="ck_background_job_runs_status",
        ),
        sa.CheckConstraint("attempt_count >= 0", name="ck_background_job_runs_attempt_count"),
        sa.ForeignKeyConstraint(
            ["organization_id"], ["organizations.id"],
            name="fk_background_job_runs_organization_id_organizations",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id", "organization_id"],
            ["workspaces.id", "workspaces.organization_id"],
            name="fk_background_job_runs_workspace_scope",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"],
            name="fk_background_job_runs_user_id_users",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_background_job_runs"),
    )
    op.create_index(
        "ix_background_job_runs_org_workspace_status",
        "background_job_runs",
        ["organization_id", "workspace_id", "status", "enqueued_at"],
        unique=False,
    )
    op.create_index(
        "ix_background_job_runs_status_enqueued",
        "background_job_runs",
        ["status", "enqueued_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_background_job_runs_status_enqueued", table_name="background_job_runs")
    op.drop_index("ix_background_job_runs_org_workspace_status", table_name="background_job_runs")
    op.drop_table("background_job_runs")
