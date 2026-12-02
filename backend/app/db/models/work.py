import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin


class WorkFieldsMixin(TimestampMixin):
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    created_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="pending", server_default="pending"
    )
    priority: Mapped[str] = mapped_column(
        String(32), nullable=False, default="medium", server_default="medium"
    )
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    source_reference: Mapped[str | None] = mapped_column(String(64), nullable=True)
    version_number: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1"
    )


class Task(Base, WorkFieldsMixin):
    __tablename__ = "tasks"
    __table_args__ = (
        UniqueConstraint("organization_id", "workspace_id", "id", name="uq_tasks_org_workspace_id"),
        ForeignKeyConstraint(
            ["workspace_id", "organization_id"],
            ["workspaces.id", "workspaces.organization_id"],
            name="fk_tasks_workspace_organization",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "status IN ('pending', 'in_progress', 'completed', 'cancelled')", name="ck_tasks_status"
        ),
        CheckConstraint(
            "priority IN ('low', 'medium', 'high', 'urgent')", name="ck_tasks_priority"
        ),
        CheckConstraint("length(btrim(title)) BETWEEN 1 AND 255", name="ck_tasks_title"),
        CheckConstraint("length(description) <= 4000", name="ck_tasks_description"),
        CheckConstraint("version_number >= 1", name="ck_tasks_version"),
        CheckConstraint(
            "(status = 'completed') = (completed_at IS NOT NULL)", name="ck_tasks_completed_at"
        ),
        CheckConstraint(
            "source_type IN ('user_input', 'conversation')", name="ck_tasks_source_type"
        ),
        CheckConstraint(
            "source_type <> 'conversation' OR source_reference IS NOT NULL",
            name="ck_tasks_source_reference",
        ),
        Index("ix_tasks_workspace", "organization_id", "workspace_id", "deleted_at", "created_at"),
        Index("ix_tasks_assigned_to", "assigned_to"),
        Index("ix_tasks_created_by", "created_by"),
    )

    assigned_to: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Commitment(Base, WorkFieldsMixin):
    __tablename__ = "commitments"
    __table_args__ = (
        UniqueConstraint(
            "organization_id", "workspace_id", "id", name="uq_commitments_org_workspace_id"
        ),
        ForeignKeyConstraint(
            ["workspace_id", "organization_id"],
            ["workspaces.id", "workspaces.organization_id"],
            name="fk_commitments_workspace_organization",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "status IN ('pending', 'in_progress', 'fulfilled', 'cancelled')",
            name="ck_commitments_status",
        ),
        CheckConstraint(
            "priority IN ('low', 'medium', 'high', 'urgent')", name="ck_commitments_priority"
        ),
        CheckConstraint("length(btrim(title)) BETWEEN 1 AND 255", name="ck_commitments_title"),
        CheckConstraint("length(description) <= 4000", name="ck_commitments_description"),
        CheckConstraint("version_number >= 1", name="ck_commitments_version"),
        CheckConstraint(
            "(status = 'fulfilled') = (fulfilled_at IS NOT NULL)",
            name="ck_commitments_fulfilled_at",
        ),
        CheckConstraint(
            "source_type IN ('user_input', 'conversation')", name="ck_commitments_source_type"
        ),
        CheckConstraint(
            "source_type <> 'conversation' OR source_reference IS NOT NULL",
            name="ck_commitments_source_reference",
        ),
        Index(
            "ix_commitments_workspace",
            "organization_id",
            "workspace_id",
            "deleted_at",
            "created_at",
        ),
        Index("ix_commitments_owner_id", "owner_id"),
        Index("ix_commitments_created_by", "created_by"),
    )

    owner_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    committed_to: Mapped[str | None] = mapped_column(String(240), nullable=True)
    fulfilled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CommitmentTask(Base):
    __tablename__ = "commitment_tasks"
    __table_args__ = (
        UniqueConstraint("task_id", name="uq_commitment_tasks_task"),
        ForeignKeyConstraint(
            ["organization_id", "workspace_id", "task_id"],
            ["tasks.organization_id", "tasks.workspace_id", "tasks.id"],
            name="fk_commitment_tasks_task_scope",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "workspace_id", "commitment_id"],
            ["commitments.organization_id", "commitments.workspace_id", "commitments.id"],
            name="fk_commitment_tasks_commitment_scope",
            ondelete="RESTRICT",
        ),
        Index("ix_commitment_tasks_commitment", "commitment_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    workspace_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    commitment_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    task_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
