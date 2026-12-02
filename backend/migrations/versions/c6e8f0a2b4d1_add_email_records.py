"""Add durable Gmail email records.

Revision ID: c6e8f0a2b4d1
Revises: a3c5e7f9b1d2

Stores bounded metadata plus the deterministic classification so the Daily
Workspace can serve categorized email that survives a provider outage. Message
bodies and attachments are intentionally absent.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c6e8f0a2b4d1"
down_revision: str | Sequence[str] | None = "a3c5e7f9b1d2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "email_records"


def upgrade() -> None:
    op.create_table(
        TABLE,
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("gmail_id", sa.String(length=255), nullable=False),
        sa.Column("thread_id", sa.String(length=255), nullable=True),
        sa.Column("sender", sa.String(length=320), nullable=True),
        sa.Column("subject", sa.String(length=500), nullable=True),
        sa.Column("snippet", sa.String(length=1000), nullable=True),
        sa.Column("date_header", sa.String(length=1000), nullable=True),
        sa.Column("internal_date", sa.String(length=50), nullable=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("category", sa.String(length=32), nullable=False),
        sa.Column(
            "classification",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="{}",
            nullable=False,
        ),
        sa.Column("content_fingerprint", sa.String(length=64), nullable=False),
        sa.Column(
            "classified_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "synced_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "category IN ('awaiting_founders_action', 'awaiting_external_action', "
            "'informational')",
            name="ck_email_records_category",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name="fk_email_records_organization_id_organizations",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_email_records_user_id_users",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_email_records"),
        sa.UniqueConstraint("organization_id", "gmail_id", name="uq_email_records_org_gmail"),
    )
    op.create_index(
        "ix_email_records_org_user_synced",
        TABLE,
        ["organization_id", "user_id", "synced_at"],
        unique=False,
    )
    op.create_index(
        "ix_email_records_org_received",
        TABLE,
        ["organization_id", "received_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_email_records_org_received", table_name=TABLE)
    op.drop_index("ix_email_records_org_user_synced", table_name=TABLE)
    op.drop_table(TABLE)
