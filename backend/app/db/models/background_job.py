from __future__ import annotations

from datetime import datetime
from uuid import UUID as UUIDType

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    func,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin


class BackgroundJobRun(Base, TimestampMixin):
    """Durable, payload-free lifecycle record for one ARQ job identifier."""

    __tablename__ = "background_job_runs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('queued', 'in_progress', 'succeeded', 'failed')",
            name="ck_background_job_runs_status",
        ),
        CheckConstraint("attempt_count >= 0", name="ck_background_job_runs_attempt_count"),
        ForeignKeyConstraint(
            ["workspace_id", "organization_id"],
            ["workspaces.id", "workspaces.organization_id"],
            name="fk_background_job_runs_workspace_scope",
            ondelete="RESTRICT",
        ),
        Index(
            "ix_background_job_runs_org_workspace_status",
            "organization_id",
            "workspace_id",
            "status",
            "enqueued_at",
        ),
        Index("ix_background_job_runs_status_enqueued", "status", "enqueued_at"),
    )

    # ARQ job IDs are strings (the current extraction task happens to use UUIDs).
    id: Mapped[str] = mapped_column(String(255), primary_key=True)
    function_name: Mapped[str] = mapped_column(String(128), nullable=False)
    organization_id: Mapped[UUIDType] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(
            "organizations.id",
            ondelete="RESTRICT",
            name="fk_background_job_runs_organization_id_organizations",
        ),
        nullable=False,
    )
    workspace_id: Mapped[UUIDType | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    user_id: Mapped[UUIDType | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT", name="fk_background_job_runs_user_id_users"),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="queued", server_default="queued"
    )
    attempt_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    enqueued_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error_class: Mapped[str | None] = mapped_column(String(128), nullable=True)
