from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.db.models import Organization, OrganizationMembership, User, Workspace, WorkspaceMembership


async def get_authorized_organization(
    session: AsyncSession, organization_id: UUID, user_id: UUID, *, lock: bool = False
) -> tuple[Organization, OrganizationMembership]:
    """Resolve current tenant access, including identity and membership lifecycle."""
    identity_membership = aliased(OrganizationMembership)
    admin_membership, admin_user = aliased(OrganizationMembership), aliased(User)
    admin_count = (
        select(func.count(admin_membership.id))
        .join(admin_user, admin_user.id == admin_membership.user_id)
        .where(
            admin_membership.organization_id == Organization.id,
            admin_membership.role == "admin",
            admin_membership.status == "active",
            admin_membership.deleted_at.is_(None),
            admin_user.status == "active",
            admin_user.deleted_at.is_(None),
        )
        .correlate(Organization)
        .scalar_subquery()
    )
    conflicting_identity = (
        select(identity_membership.id)
        .where(
            identity_membership.user_id == user_id,
            identity_membership.role != OrganizationMembership.role,
        )
        .exists()
    )
    statement = (
        select(Organization, OrganizationMembership)
        .join(
            OrganizationMembership,
            OrganizationMembership.organization_id == Organization.id,
        )
        .join(User, User.id == OrganizationMembership.user_id)
        .where(
            Organization.id == organization_id,
            Organization.status == "active",
            Organization.deleted_at.is_(None),
            OrganizationMembership.user_id == user_id,
            OrganizationMembership.role.in_(("admin", "member")),
            OrganizationMembership.status == "active",
            OrganizationMembership.deleted_at.is_(None),
            User.status == "active",
            User.deleted_at.is_(None),
            ~conflicting_identity,
            admin_count == 1,
        )
    )
    if lock:
        statement = statement.with_for_update(
            read=True, of=(Organization, OrganizationMembership, User)
        )
    result = await session.execute(statement.execution_options(populate_existing=True))
    row = result.one_or_none()
    if row is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="no organization access")
    organization, membership = row
    if (
        organization.id != organization_id
        or membership.organization_id != organization_id
        or membership.user_id != user_id
        or membership.role not in {"admin", "member"}
        or organization.status != "active"
        or organization.deleted_at is not None
        or membership.status != "active"
        or membership.deleted_at is not None
    ):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="no organization access")
    return organization, membership


async def require_organization_admin(
    session: AsyncSession, organization_id: UUID, user_id: UUID, *, lock: bool = False
) -> OrganizationMembership:
    _, membership = await get_authorized_organization(session, organization_id, user_id, lock=lock)
    if membership.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin access required")
    return membership


async def _workspace(session: AsyncSession, workspace_id: UUID, *, lock: bool = False) -> Workspace:
    statement = select(Workspace).where(
        Workspace.id == workspace_id, Workspace.deleted_at.is_(None)
    )
    if lock:
        statement = statement.with_for_update(read=True)
    result = await session.execute(statement.execution_options(populate_existing=True))
    workspace = result.scalar_one_or_none()
    if workspace is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="workspace not found")
    return workspace


async def get_authorized_workspace(
    session: AsyncSession, workspace_id: UUID, user_id: UUID, *, lock: bool = False
) -> Workspace:
    """Authorize employee workspace access.

    Requires active WorkspaceMembership. Organization membership alone is insufficient.
    Admin users do not have WorkspaceMembership and must use get_authorized_workspace_for_admin
    for Admin Portal metadata operations.
    """
    workspace = await _workspace(session, workspace_id)
    _, organization_membership = await get_authorized_organization(
        session, workspace.organization_id, user_id, lock=lock
    )
    if organization_membership.role != "member":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="employee workspace access required"
        )
    if lock:
        workspace = await _workspace(session, workspace_id, lock=True)
    statement = select(WorkspaceMembership).where(
        WorkspaceMembership.workspace_id == workspace_id,
        WorkspaceMembership.organization_id == workspace.organization_id,
        WorkspaceMembership.user_id == user_id,
        WorkspaceMembership.status == "active",
        WorkspaceMembership.deleted_at.is_(None),
        WorkspaceMembership.role == "member",
    )
    if lock:
        statement = statement.with_for_update(read=True)
    membership_result = await session.execute(statement.execution_options(populate_existing=True))
    membership = membership_result.scalar_one_or_none()
    if (
        membership is None
        or membership.organization_id != workspace.organization_id
        or membership.workspace_id != workspace.id
        or membership.user_id != user_id
        or membership.role != "member"
        or membership.status != "active"
        or membership.deleted_at is not None
    ):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="no access")
    return workspace


async def get_authorized_workspace_for_admin(
    session: AsyncSession, workspace_id: UUID, user_id: UUID, *, lock: bool = False
) -> Workspace:
    """Authorize Admin Portal workspace metadata access.

    Requires active OrganizationMembership with role="admin" in the workspace's organization.
    Admin can manage workspace metadata but cannot access employee operational content
    through this path.
    """
    workspace = await _workspace(session, workspace_id)
    await require_organization_admin(session, workspace.organization_id, user_id, lock=lock)
    if lock:
        workspace = await _workspace(session, workspace_id, lock=True)
    return workspace
