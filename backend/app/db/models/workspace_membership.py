import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.db.models.organization import Organization
    from app.db.models.user import User
    from app.db.models.workspace import Workspace


class WorkspaceMembershipRole(str):
    MEMBER = "member"


class WorkspaceMembershipStatus(str):
    ACTIVE = "active"
    INACTIVE = "inactive"
    REMOVED = "removed"


class WorkspaceMembership(Base, TimestampMixin):
    __tablename__ = "workspace_memberships"
    __table_args__ = (
        # Retain one assignment row; reactivation/reassignment preserves its audit identity.
        UniqueConstraint("organization_id", "user_id", name="uq_workspace_membership_org_user"),
        # Composite foreign key: workspace must belong to the same organization.
        ForeignKeyConstraint(
            ["workspace_id", "organization_id"],
            ["workspaces.id", "workspaces.organization_id"],
            name="fk_workspace_membership_workspace_organization",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["organization_id", "user_id"],
            ["organization_memberships.organization_id", "organization_memberships.user_id"],
            name="fk_workspace_membership_organization_member",
            ondelete="CASCADE",
        ),
        CheckConstraint("role = 'member'", name="ck_workspace_membership_role"),
        CheckConstraint(
            "status IN ('active', 'inactive', 'removed')", name="ck_workspace_membership_status"
        ),
        CheckConstraint(
            "(status = 'removed') = (deleted_at IS NOT NULL)",
            name="ck_workspace_membership_removal",
        ),
        Index("ix_workspace_membership_workspace_user", "workspace_id", "user_id"),
        Index("ix_workspace_membership_organization_user", "organization_id", "user_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    role: Mapped[str] = mapped_column(
        String(32), nullable=False, default=WorkspaceMembershipRole.MEMBER, server_default="member"
    )
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=WorkspaceMembershipStatus.ACTIVE,
        server_default="active",
    )
    assigned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    assigned_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    organization: Mapped["Organization"] = relationship(
        foreign_keys=[organization_id], back_populates="workspace_memberships"
    )
    workspace: Mapped["Workspace"] = relationship(
        foreign_keys=[workspace_id], back_populates="workspace_memberships"
    )
    user: Mapped["User"] = relationship(
        foreign_keys=[user_id],
        back_populates="workspace_memberships",
    )
    assigner: Mapped["User | None"] = relationship(
        foreign_keys=[assigned_by], back_populates="assigned_workspace_memberships"
    )
