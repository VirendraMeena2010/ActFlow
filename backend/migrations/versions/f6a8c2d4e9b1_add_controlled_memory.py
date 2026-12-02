"""Add controlled memory records, version history and lexical retrieval.

Revision ID: f6a8c2d4e9b1
Revises: e4c7b1d5f6a8
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "f6a8c2d4e9b1"
down_revision: str | Sequence[str] | None = "e4c7b1d5f6a8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_workspaces_id_organization", "workspaces", ["id", "organization_id"]
    )
    op.create_table(
        "memory_records",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "owner_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column(
            "created_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("scope", sa.String(32), nullable=False),
        sa.Column("memory_type", sa.String(32), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("summary", sa.String(240), nullable=True),
        sa.Column("fact_key", sa.String(100), nullable=True),
        sa.Column("source_type", sa.String(32), nullable=False),
        sa.Column("source_reference", sa.String(64), nullable=True),
        sa.Column(
            "verification_status", sa.String(32), server_default="user_confirmed", nullable=False
        ),
        sa.Column("status", sa.String(32), server_default="active", nullable=False),
        sa.Column("version_number", sa.Integer(), server_default="1", nullable=False),
        sa.Column(
            "valid_from", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "supersedes_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("memory_records.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "search_document",
            postgresql.TSVECTOR(),
            sa.Computed(
                "to_tsvector('english'::regconfig, coalesce(summary, '') || ' ' || content)",
                persisted=True,
            ),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id", "organization_id"],
            ["workspaces.id", "workspaces.organization_id"],
            name="fk_memory_workspace_organization",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "(scope = 'private' AND owner_user_id IS NOT NULL AND workspace_id IS NULL) OR "
            "(scope = 'workspace' AND owner_user_id IS NULL AND workspace_id IS NOT NULL) OR "
            "(scope = 'organization' AND owner_user_id IS NULL AND workspace_id IS NULL)",
            name="ck_memory_scope_ownership",
        ),
        sa.CheckConstraint(
            "memory_type IN ('founder_profile', 'business_knowledge', 'recent_operations')",
            name="ck_memory_type",
        ),
        sa.CheckConstraint(
            "status IN ('active', 'excluded', 'superseded')", name="ck_memory_status"
        ),
        sa.CheckConstraint("version_number > 0", name="ck_memory_version_positive"),
        sa.CheckConstraint("length(btrim(content)) BETWEEN 1 AND 4000", name="ck_memory_content"),
        sa.CheckConstraint(
            "valid_until IS NULL OR valid_until > valid_from", name="ck_memory_validity"
        ),
        sa.CheckConstraint(
            "memory_type <> 'recent_operations' OR valid_until IS NOT NULL",
            name="ck_memory_recent_expiry",
        ),
        sa.CheckConstraint(
            "source_type IN ('user_input', 'conversation')", name="ck_memory_source_type"
        ),
        sa.CheckConstraint("verification_status = 'user_confirmed'", name="ck_memory_verification"),
    )
    op.create_index(
        "ix_memory_access",
        "memory_records",
        [
            "organization_id",
            "scope",
            "workspace_id",
            "owner_user_id",
        ],
    )
    op.create_index(
        "ix_memory_search_document", "memory_records", ["search_document"], postgresql_using="gin"
    )
    for name, column, predicate in (
        ("uq_memory_active_content", "content_hash", "status = 'active'"),
        ("uq_memory_active_topic", "fact_key", "status = 'active' AND fact_key IS NOT NULL"),
    ):
        op.create_index(
            name,
            "memory_records",
            [
                "organization_id",
                "scope",
                "workspace_id",
                "owner_user_id",
                "memory_type",
                column,
            ],
            unique=True,
            postgresql_nulls_not_distinct=True,
            postgresql_where=sa.text(predicate),
        )
    op.create_table(
        "memory_versions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "memory_record_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("memory_records.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("content_snapshot", sa.Text(), nullable=False),
        sa.Column("summary_snapshot", sa.String(240), nullable=True),
        sa.Column("change_type", sa.String(32), nullable=False),
        sa.Column("change_reason", sa.String(500), nullable=True),
        sa.Column(
            "changed_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("memory_record_id", "version_number", name="uq_memory_version_number"),
        sa.CheckConstraint("version_number > 0", name="ck_memory_history_version_positive"),
    )


def downgrade() -> None:
    op.drop_table("memory_versions")
    op.drop_table("memory_records")
    op.drop_constraint("uq_workspaces_id_organization", "workspaces", type_="unique")
