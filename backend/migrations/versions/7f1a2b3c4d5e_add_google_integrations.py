"""Add Google integration tables for Gmail and Calendar OAuth.

Revision ID: 7f1a2b3c4d5e
Revises: c3d4e5f6a7b8
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "7f1a2b3c4d5e"
down_revision: str | None = "c3d4e5f6a7b8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "google_integrations",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("google_subject", sa.String(255), nullable=False),
        sa.Column("google_email", sa.String(320), nullable=False),
        sa.Column("google_picture_url", sa.String(2048), nullable=True),
        sa.Column("access_token_encrypted", sa.String(4096), nullable=False),
        sa.Column("refresh_token_encrypted", sa.String(4096), nullable=True),
        sa.Column("token_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "scopes",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default="[]",
        ),
        sa.Column("status", sa.String(32), nullable=False, default="active", index=True),
        sa.Column(
            "connected_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            onupdate=sa.func.now(),
            nullable=False,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "organization_id", "user_id", name="uq_google_integration_org_user"
        ),
    )
    op.create_index(
        "ix_google_integrations_organization_id",
        "google_integrations",
        ["organization_id"],
    )
    op.create_index("ix_google_integrations_user_id", "google_integrations", ["user_id"])
    op.create_index(
        "ix_google_integrations_token_expires_at",
        "google_integrations",
        ["token_expires_at"],
    )

    op.create_table(
        "gmail_sync_states",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("integration_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("history_id", sa.String(128), nullable=True),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sync_errors_count", sa.Integer(), nullable=False, default=0),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            onupdate=sa.func.now(),
            nullable=False,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["integration_id"], ["google_integrations.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("integration_id", name="uq_gmail_sync_integration"),
    )
    op.create_index(
        "ix_gmail_sync_states_integration_id",
        "gmail_sync_states",
        ["integration_id"],
        unique=True,
    )

    op.create_table(
        "calendar_sync_states",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("integration_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("sync_token", sa.String(1024), nullable=True),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sync_errors_count", sa.Integer(), nullable=False, default=0),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            onupdate=sa.func.now(),
            nullable=False,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["integration_id"], ["google_integrations.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("integration_id", name="uq_calendar_sync_integration"),
    )
    op.create_index(
        "ix_calendar_sync_states_integration_id",
        "calendar_sync_states",
        ["integration_id"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("ix_calendar_sync_states_integration_id", table_name="calendar_sync_states")
    op.drop_table("calendar_sync_states")
    op.drop_index("ix_gmail_sync_states_integration_id", table_name="gmail_sync_states")
    op.drop_table("gmail_sync_states")
    op.drop_index("ix_google_integrations_token_expires_at", table_name="google_integrations")
    op.drop_index("ix_google_integrations_user_id", table_name="google_integrations")
    op.drop_index("ix_google_integrations_organization_id", table_name="google_integrations")
    op.drop_table("google_integrations")
