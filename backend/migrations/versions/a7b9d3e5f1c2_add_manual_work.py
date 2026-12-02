"""Add separate workspace-scoped manual tasks, commitments and links.

Revision ID: a7b9d3e5f1c2
Revises: f6a8c2d4e9b1
"""

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "a7b9d3e5f1c2"
down_revision: str | Sequence[str] | None = "f6a8c2d4e9b1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    for table, terminal, terminal_time in (
        ("tasks", "completed", "completed_at"),
        ("commitments", "fulfilled", "fulfilled_at"),
    ):
        specific_columns: list[sa.Column[Any]] = (
            [
                sa.Column(
                    "assigned_to",
                    postgresql.UUID(as_uuid=True),
                    sa.ForeignKey("users.id", ondelete="SET NULL"),
                    nullable=True,
                ),
                sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=True),
            ]
            if table == "tasks"
            else [
                sa.Column(
                    "owner_id",
                    postgresql.UUID(as_uuid=True),
                    sa.ForeignKey("users.id", ondelete="RESTRICT"),
                    nullable=False,
                ),
                sa.Column("committed_to", sa.String(240), nullable=True),
            ]
        )
        op.create_table(
            table,
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column(
                "organization_id",
                postgresql.UUID(as_uuid=True),
                sa.ForeignKey("organizations.id", ondelete="RESTRICT"),
                nullable=False,
            ),
            sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
            sa.Column(
                "created_by",
                postgresql.UUID(as_uuid=True),
                sa.ForeignKey("users.id", ondelete="RESTRICT"),
                nullable=False,
            ),
            sa.Column("title", sa.String(255), nullable=False),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("status", sa.String(32), nullable=False, server_default="pending"),
            sa.Column("priority", sa.String(32), nullable=False, server_default="medium"),
            sa.Column("due_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("source_type", sa.String(32), nullable=False),
            sa.Column("source_reference", sa.String(64), nullable=True),
            sa.Column("version_number", sa.Integer(), nullable=False, server_default="1"),
            sa.Column(terminal_time, sa.DateTime(timezone=True), nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.now(),
            ),
            sa.Column(
                "updated_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.now(),
            ),
            sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
            *specific_columns,
            sa.UniqueConstraint(
                "organization_id", "workspace_id", "id", name=f"uq_{table}_org_workspace_id"
            ),
            sa.ForeignKeyConstraint(
                ["workspace_id", "organization_id"],
                ["workspaces.id", "workspaces.organization_id"],
                name=f"fk_{table}_workspace_organization",
                ondelete="RESTRICT",
            ),
            sa.CheckConstraint(
                f"status IN ('pending', 'in_progress', '{terminal}', 'cancelled')",
                name=f"ck_{table}_status",
            ),
            sa.CheckConstraint(
                "priority IN ('low', 'medium', 'high', 'urgent')", name=f"ck_{table}_priority"
            ),
            sa.CheckConstraint("length(btrim(title)) BETWEEN 1 AND 255", name=f"ck_{table}_title"),
            sa.CheckConstraint("length(description) <= 4000", name=f"ck_{table}_description"),
            sa.CheckConstraint("version_number >= 1", name=f"ck_{table}_version"),
            sa.CheckConstraint(
                f"(status = '{terminal}') = ({terminal_time} IS NOT NULL)",
                name=f"ck_{table}_{terminal_time}",
            ),
            sa.CheckConstraint(
                "source_type IN ('user_input', 'conversation')", name=f"ck_{table}_source_type"
            ),
            sa.CheckConstraint(
                "source_type <> 'conversation' OR source_reference IS NOT NULL",
                name=f"ck_{table}_source_reference",
            ),
        )
        op.create_index(
            f"ix_{table}_workspace",
            table,
            ["organization_id", "workspace_id", "deleted_at", "created_at"],
        )
        responsible = "assigned_to" if table == "tasks" else "owner_id"
        op.create_index(f"ix_{table}_{responsible}", table, [responsible])
        op.create_index(f"ix_{table}_created_by", table, ["created_by"])
    op.create_table(
        "commitment_tasks",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("commitment_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("task_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("task_id", name="uq_commitment_tasks_task"),
        sa.ForeignKeyConstraint(
            ["organization_id", "workspace_id", "task_id"],
            ["tasks.organization_id", "tasks.workspace_id", "tasks.id"],
            name="fk_commitment_tasks_task_scope",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "workspace_id", "commitment_id"],
            ["commitments.organization_id", "commitments.workspace_id", "commitments.id"],
            name="fk_commitment_tasks_commitment_scope",
            ondelete="RESTRICT",
        ),
    )
    op.create_index("ix_commitment_tasks_commitment", "commitment_tasks", ["commitment_id"])


def downgrade() -> None:
    op.drop_table("commitment_tasks")
    op.drop_table("commitments")
    op.drop_table("tasks")
