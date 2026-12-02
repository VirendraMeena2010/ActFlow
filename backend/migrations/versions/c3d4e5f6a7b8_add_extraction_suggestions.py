"""Persist reviewable AI extraction suggestions for tasks and commitments.

Revision ID: c3d4e5f6a7b8
Revises: b8c1d4e6f2a3
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c3d4e5f6a7b8"
down_revision: str | None = "b8c1d4e6f2a3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "work_extraction_suggestions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("conversation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("message_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="pending"),
        sa.Column("proposed_title", sa.String(255), nullable=False),
        sa.Column("proposed_description", sa.Text(), nullable=True),
        sa.Column("proposed_priority", sa.String(32), nullable=False, server_default="medium"),
        sa.Column("proposed_due_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("proposed_assigned_to", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("proposed_owner_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("proposed_committed_to", sa.String(240), nullable=True),
        sa.Column("evidence_quote", sa.Text(), nullable=True),
        sa.Column("model_output", postgresql.JSONB(), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decided_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("version_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["workspace_id", "organization_id"],
            ["workspaces.id", "workspaces.organization_id"],
            ondelete="RESTRICT",
            name="fk_extraction_suggestions_workspace_scope",
        ),
        sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["message_id"], ["messages.id"], ondelete="CASCADE"),
        sa.CheckConstraint(
            "kind IN ('task', 'commitment')",
            name="ck_extraction_suggestions_kind",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'dismissed')",
            name="ck_extraction_suggestions_status",
        ),
        sa.CheckConstraint(
            "proposed_priority IN ('low', 'medium', 'high', 'urgent')",
            name="ck_extraction_suggestions_priority",
        ),
        sa.CheckConstraint("version_number >= 1", name="ck_extraction_suggestions_version"),
        sa.CheckConstraint(
            "(kind <> 'task') OR (proposed_owner_id IS NULL)",
            name="ck_extraction_suggestions_task_fields",
        ),
        sa.CheckConstraint(
            "(kind <> 'commitment') OR (proposed_assigned_to IS NULL)",
            name="ck_extraction_suggestions_commitment_fields",
        ),
    )
    op.create_index(
        "ix_extraction_suggestions_org_workspace_status",
        "work_extraction_suggestions",
        ["organization_id", "workspace_id", "status", "created_at"],
    )
    op.create_index(
        "ix_extraction_suggestions_conversation",
        "work_extraction_suggestions",
        ["conversation_id"],
    )
    op.create_index(
        "ix_extraction_suggestions_message",
        "work_extraction_suggestions",
        ["message_id"],
    )
    op.create_index(
        "ix_extraction_suggestions_created_by",
        "work_extraction_suggestions",
        ["created_by"],
    )


def downgrade() -> None:
    op.drop_index("ix_extraction_suggestions_created_by", table_name="work_extraction_suggestions")
    op.drop_index("ix_extraction_suggestions_message", table_name="work_extraction_suggestions")
    op.drop_index(
        "ix_extraction_suggestions_conversation", table_name="work_extraction_suggestions"
    )
    op.drop_index(
        "ix_extraction_suggestions_org_workspace_status",
        table_name="work_extraction_suggestions",
    )
    op.drop_table("work_extraction_suggestions")
