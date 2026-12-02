import uuid
from typing import TYPE_CHECKING

import sqlalchemy as sa
from sqlalchemy import CheckConstraint, Integer, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.db.models.membership import OrganizationMembership
    from app.db.models.workspace import Workspace
    from app.db.models.workspace_membership import WorkspaceMembership


class UserStatus(str):
    ACTIVE = "active"
    INACTIVE = "inactive"
    DELETED = "deleted"


class User(Base, TimestampMixin):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("token_version >= 0", name="ck_user_token_version_nonnegative"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    external_auth_id: Mapped[str | None] = mapped_column(String(255), nullable=True, unique=True)
    email: Mapped[str] = mapped_column(String(320), nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    token_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    display_name: Mapped[str] = mapped_column(String(255), nullable=False)
    avatar_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="active")
    must_change_password: Mapped[bool] = mapped_column(
        sa.Boolean, nullable=False, default=False, server_default=sa.false()
    )

    memberships: Mapped[list["OrganizationMembership"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    created_workspaces: Mapped[list["Workspace"]] = relationship(back_populates="creator")
    workspace_memberships: Mapped[list["WorkspaceMembership"]] = relationship(
        back_populates="user",
        foreign_keys="[WorkspaceMembership.user_id]",
        cascade="all, delete-orphan",
    )
    assigned_workspace_memberships: Mapped[list["WorkspaceMembership"]] = relationship(
        back_populates="assigner", foreign_keys="[WorkspaceMembership.assigned_by]"
    )
