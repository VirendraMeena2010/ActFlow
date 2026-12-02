import uuid
from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class DailyWorkspace(Base):
    __tablename__ = "daily_workspaces"
    __table_args__ = (
        UniqueConstraint(
            "workspace_id", "user_id", "operational_date", name="uq_daily_workspaces_owner_date"
        ),
        UniqueConstraint(
            "id",
            "organization_id",
            "workspace_id",
            "user_id",
            name="uq_daily_workspaces_id_owner_scope",
        ),
        UniqueConstraint(
            "id", "organization_id", "workspace_id", name="uq_daily_workspaces_id_scope"
        ),
        ForeignKeyConstraint(
            ["workspace_id", "organization_id"],
            ["workspaces.id", "workspaces.organization_id"],
            ondelete="CASCADE",
            name="fk_daily_workspaces_workspace_scope",
        ),
        CheckConstraint("workspace_type = 'daily'", name="ck_daily_workspaces_daily_type"),
        CheckConstraint("day_start_at < day_end_at", name="ck_daily_workspaces_day_bounds"),
        CheckConstraint("length(timezone) > 0", name="ck_daily_workspaces_timezone"),
        Index("ix_daily_workspaces_organization_date", "organization_id", "operational_date"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    workspace_type: Mapped[str] = mapped_column(String(32), nullable=False, default="daily")
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    operational_date: Mapped[date] = mapped_column(Date, nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False)
    day_start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    day_end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    initialized_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
