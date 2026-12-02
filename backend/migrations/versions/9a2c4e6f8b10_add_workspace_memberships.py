"""Add explicit employee assignments without assigning or backfilling any employee.

Revision ID: 9a2c4e6f8b10
Revises: 7f1a2b3c4d5e
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "9a2c4e6f8b10"
down_revision: str | None = "7f1a2b3c4d5e"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.create_table(
        "workspace_memberships",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("assigned_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("role", sa.String(32), nullable=False, server_default="member"),
        sa.Column("status", sa.String(32), nullable=False, server_default="active"),
        sa.Column(
            "assigned_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["assigned_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["workspace_id", "organization_id"],
            ["workspaces.id", "workspaces.organization_id"],
            name="fk_workspace_membership_workspace_organization",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "user_id"],
            ["organization_memberships.organization_id", "organization_memberships.user_id"],
            name="fk_workspace_membership_organization_member",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("organization_id", "user_id", name="uq_workspace_membership_org_user"),
        sa.CheckConstraint("role = 'member'", name="ck_workspace_membership_role"),
        sa.CheckConstraint(
            "status IN ('active', 'inactive', 'removed')", name="ck_workspace_membership_status"
        ),
        sa.CheckConstraint(
            "(status = 'removed') = (deleted_at IS NOT NULL)",
            name="ck_workspace_membership_removal",
        ),
    )
    op.create_index(
        "ix_workspace_memberships_organization_id", "workspace_memberships", ["organization_id"]
    )
    op.create_index(
        "ix_workspace_memberships_workspace_id", "workspace_memberships", ["workspace_id"]
    )
    op.create_index("ix_workspace_memberships_user_id", "workspace_memberships", ["user_id"])
    op.create_index(
        "ix_workspace_membership_workspace_user",
        "workspace_memberships",
        ["workspace_id", "user_id"],
    )
    op.create_index(
        "ix_workspace_membership_organization_user",
        "workspace_memberships",
        ["organization_id", "user_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_workspace_membership_organization_user", table_name="workspace_memberships")
    op.drop_index("ix_workspace_membership_workspace_user", table_name="workspace_memberships")
    op.drop_index("ix_workspace_memberships_user_id", table_name="workspace_memberships")
    op.drop_index("ix_workspace_memberships_workspace_id", table_name="workspace_memberships")
    op.drop_index("ix_workspace_memberships_organization_id", table_name="workspace_memberships")
    op.drop_table("workspace_memberships")
