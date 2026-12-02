"""Add action proposals and executions for controlled action lifecycle.

Implements AC-ACTION-001 through AC-ACTION-008: approval-gated external
action execution with proposal, approval, execution, and audit tracking.

No data backfill. Existing data is unaffected.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d4e5f6a7b8c9"
down_revision: str | None = "b2c4d6e8f0a1"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.create_table(
        "action_proposals",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("action_type", sa.String(100), nullable=False),
        sa.Column(
            "action_parameters",
            sa.Text(),
            nullable=False,
            server_default="{}",
        ),
        sa.Column(
            "status",
            sa.String(32),
            nullable=False,
            server_default="pending",
        ),
        sa.Column(
            "approval_required",
            sa.Boolean(),
            nullable=False,
            server_default="true",
        ),
        sa.Column("approved_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approval_parameters", sa.Text(), nullable=True),
        sa.Column("execution_result", sa.Text(), nullable=True),
        sa.Column("executed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "version_number",
            sa.Integer(),
            nullable=False,
            server_default="1",
        ),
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
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["approved_by"],
            ["users.id"],
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'executing', "
            "'completed', 'failed', 'expired')",
            name="ck_action_proposals_status",
        ),
        sa.CheckConstraint(
            "(status = 'approved') = (approved_by IS NOT NULL AND approved_at IS NOT NULL)",
            name="ck_action_proposals_approval",
        ),
        sa.CheckConstraint(
            "(status IN ('completed', 'failed')) = (executed_at IS NOT NULL)",
            name="ck_action_proposals_execution",
        ),
        sa.CheckConstraint(
            "(status = 'executing') = (executed_at IS NULL AND approved_by IS NOT NULL)",
            name="ck_action_proposals_executing",
        ),
    )
    op.create_index(
        "ix_action_proposals_org_status",
        "action_proposals",
        ["organization_id", "status", "created_at"],
    )
    op.create_index(
        "ix_action_proposals_user",
        "action_proposals",
        ["user_id", "status", "created_at"],
    )
    op.create_index(
        "ix_action_proposals_action_type",
        "action_proposals",
        ["action_type", "status"],
    )

    op.create_table(
        "action_executions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "action_proposal_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column(
            "execution_attempt",
            sa.Integer(),
            nullable=False,
            server_default="1",
        ),
        sa.Column(
            "status",
            sa.String(32),
            nullable=False,
            server_default="started",
        ),
        sa.Column("execution_result", sa.Text(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("idempotency_key", sa.String(255), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["action_proposal_id"],
            ["action_proposals.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint(
            "status IN ('started', 'completed', 'failed', 'timeout', 'uncertain')",
            name="ck_action_executions_status",
        ),
    )
    op.create_index(
        "ix_action_executions_proposal",
        "action_executions",
        ["action_proposal_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_action_executions_proposal", table_name="action_executions")
    op.drop_table("action_executions")
    op.drop_index("ix_action_proposals_action_type", table_name="action_proposals")
    op.drop_index("ix_action_proposals_user", table_name="action_proposals")
    op.drop_index("ix_action_proposals_org_status", table_name="action_proposals")
    op.drop_table("action_proposals")
