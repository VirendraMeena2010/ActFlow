import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    Computed,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import TSVECTOR, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin

SEARCH_DOCUMENT_SQL = "to_tsvector('english'::regconfig, coalesce(summary, '') || ' ' || content)"


class MemoryRecord(Base, TimestampMixin):
    __tablename__ = "memory_records"
    __mapper_args__ = {"eager_defaults": True}
    __table_args__ = (
        ForeignKeyConstraint(
            ["workspace_id", "organization_id"],
            ["workspaces.id", "workspaces.organization_id"],
            name="fk_memory_workspace_organization",
            ondelete="CASCADE",
        ),
        CheckConstraint(
            "(scope IN ('private', 'admin_private') AND owner_user_id IS NOT NULL "
            "AND workspace_id IS NULL) OR "
            "(scope = 'workspace' AND owner_user_id IS NULL AND workspace_id IS NOT NULL) OR "
            "(scope = 'organization' AND owner_user_id IS NULL AND workspace_id IS NULL)",
            name="ck_memory_scope_ownership",
        ),
        CheckConstraint(
            "memory_type IN ('founder_profile', 'business_knowledge', 'recent_operations')",
            name="ck_memory_type",
        ),
        CheckConstraint("status IN ('active', 'excluded', 'superseded')", name="ck_memory_status"),
        CheckConstraint("version_number > 0", name="ck_memory_version_positive"),
        CheckConstraint("length(btrim(content)) BETWEEN 1 AND 4000", name="ck_memory_content"),
        CheckConstraint(
            "valid_until IS NULL OR valid_until > valid_from", name="ck_memory_validity"
        ),
        CheckConstraint(
            "memory_type <> 'recent_operations' OR valid_until IS NOT NULL",
            name="ck_memory_recent_expiry",
        ),
        CheckConstraint(
            "source_type IN ('user_input', 'conversation')", name="ck_memory_source_type"
        ),
        CheckConstraint("verification_status = 'user_confirmed'", name="ck_memory_verification"),
        Index("ix_memory_access", "organization_id", "scope", "workspace_id", "owner_user_id"),
        Index("ix_memory_search_document", "search_document", postgresql_using="gin"),
        Index(
            "uq_memory_active_content",
            "organization_id",
            "scope",
            "workspace_id",
            "owner_user_id",
            "memory_type",
            "content_hash",
            unique=True,
            postgresql_nulls_not_distinct=True,
            postgresql_where=text("status = 'active'"),
        ),
        Index(
            "uq_memory_active_topic",
            "organization_id",
            "scope",
            "workspace_id",
            "owner_user_id",
            "memory_type",
            "fact_key",
            unique=True,
            postgresql_nulls_not_distinct=True,
            postgresql_where=text("status = 'active' AND fact_key IS NOT NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    workspace_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=True
    )
    created_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    scope: Mapped[str] = mapped_column(String(32), nullable=False)
    memory_type: Mapped[str] = mapped_column(String(32), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    summary: Mapped[str | None] = mapped_column(String(240), nullable=True)
    fact_key: Mapped[str | None] = mapped_column(String(100), nullable=True)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    source_reference: Mapped[str | None] = mapped_column(String(64), nullable=True)
    verification_status: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default="user_confirmed"
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, server_default="active")
    version_number: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    valid_from: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    valid_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    supersedes_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("memory_records.id", ondelete="SET NULL"), nullable=True
    )
    search_document: Mapped[str] = mapped_column(
        TSVECTOR, Computed(SEARCH_DOCUMENT_SQL, persisted=True), nullable=False
    )


class MemoryVersion(Base):
    __tablename__ = "memory_versions"
    __table_args__ = (
        UniqueConstraint("memory_record_id", "version_number", name="uq_memory_version_number"),
        CheckConstraint("version_number > 0", name="ck_memory_history_version_positive"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    memory_record_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("memory_records.id", ondelete="CASCADE"), nullable=False
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    content_snapshot: Mapped[str] = mapped_column(Text, nullable=False)
    summary_snapshot: Mapped[str | None] = mapped_column(String(240), nullable=True)
    change_type: Mapped[str] = mapped_column(String(32), nullable=False)
    change_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    changed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
