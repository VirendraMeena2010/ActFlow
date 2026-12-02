from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.db.models import OrganizationMembership, User, Workspace, WorkspaceMembership
from app.services.access import (
    get_authorized_organization,
    get_authorized_workspace,
    require_organization_admin,
)
from app.services.audit import record_audit_event

ALLOWED_WORKSPACE_ROLES = {"member"}
ASSIGNABLE_WORKSPACE_ROLES = {"member"}


async def _require_admin(
    session: AsyncSession, organization_id: UUID, actor: OrganizationMembership
) -> None:
    if (
        actor.organization_id != organization_id
        or actor.role != "admin"
        or actor.status != "active"
        or actor.deleted_at is not None
    ):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin access required")
    await require_organization_admin(session, organization_id, actor.user_id, lock=True)


async def _require_workspace(
    session: AsyncSession, organization_id: UUID, workspace_id: UUID, *, active: bool = True
) -> Workspace:
    statement = select(Workspace).where(
        Workspace.id == workspace_id,
        Workspace.organization_id == organization_id,
        Workspace.deleted_at.is_(None),
    )
    if active:
        statement = statement.where(Workspace.status == "active")
    result = await session.execute(statement.with_for_update(read=True))
    workspace = result.scalar_one_or_none()
    if workspace is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="workspace not found")
    return workspace


async def _require_employee(
    session: AsyncSession, organization_id: UUID, user_id: UUID
) -> OrganizationMembership:
    identity = aliased(OrganizationMembership)
    incompatible_identity = (
        select(identity.id)
        .where(
            identity.user_id == user_id,
            identity.role != "member",
        )
        .exists()
    )
    result = await session.execute(
        select(OrganizationMembership)
        .join(User, User.id == OrganizationMembership.user_id)
        .where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.user_id == user_id,
            OrganizationMembership.status == "active",
            OrganizationMembership.deleted_at.is_(None),
            User.status == "active",
            User.deleted_at.is_(None),
            ~incompatible_identity,
        )
        .with_for_update(of=(OrganizationMembership, User))
        .execution_options(populate_existing=True)
    )
    employee = result.scalar_one_or_none()
    if employee is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="active employee not found"
        )
    if employee.role != "member":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="organization Admin cannot be assigned to an employee workspace",
        )
    return employee


async def _assignment_for_update(
    session: AsyncSession, organization_id: UUID, user_id: UUID
) -> WorkspaceMembership | None:
    # Including removed rows is essential: UNIQUE(org, user) applies to the entire lifecycle.
    result = await session.execute(
        select(WorkspaceMembership)
        .where(
            WorkspaceMembership.organization_id == organization_id,
            WorkspaceMembership.user_id == user_id,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return result.scalar_one_or_none()


async def assign_workspace_membership(
    session: AsyncSession,
    *,
    organization_id: UUID,
    workspace_id: UUID,
    user_id: UUID,
    role: str,
    actor: OrganizationMembership,
) -> WorkspaceMembership:
    if role not in ASSIGNABLE_WORKSPACE_ROLES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="invalid workspace role"
        )
    await _require_admin(session, organization_id, actor)
    await _require_workspace(session, organization_id, workspace_id)
    await _require_employee(session, organization_id, user_id)
    membership = await _assignment_for_update(session, organization_id, user_id)
    if membership is not None and membership.status == "active":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="employee already has a workspace assignment; use reassignment",
        )
    previous_workspace = membership.workspace_id if membership is not None else None
    previous_status = membership.status if membership is not None else None
    previous_assigned_at = membership.assigned_at if membership is not None else None
    if membership is None:
        membership = WorkspaceMembership(
            organization_id=organization_id, workspace_id=workspace_id, user_id=user_id
        )
        session.add(membership)
    membership.workspace_id = workspace_id
    membership.role = "member"
    membership.status = "active"
    membership.deleted_at = None
    membership.assigned_at = datetime.now(UTC)
    membership.assigned_by = actor.user_id
    try:
        await session.flush()
        await record_audit_event(
            session,
            organization_id=organization_id,
            actor_user_id=actor.user_id,
            event_type="workspace_membership.reactivated"
            if previous_status
            else "workspace_membership.assigned",
            target_type="workspace_membership",
            target_id=membership.id,
            details={
                "user_id": str(user_id),
                "workspace_id": str(workspace_id),
                "previous_workspace_id": str(previous_workspace) if previous_workspace else None,
                "previous_status": previous_status,
                "previous_assigned_at": previous_assigned_at.isoformat()
                if previous_assigned_at
                else None,
                "assigned_at": membership.assigned_at.isoformat(),
                "role": "member",
            },
        )
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="workspace assignment changed; refresh"
        ) from exc
    await session.refresh(membership)
    return membership


async def reassign_workspace_membership(
    session: AsyncSession,
    *,
    organization_id: UUID,
    workspace_id: UUID,
    user_id: UUID,
    actor: OrganizationMembership,
) -> WorkspaceMembership:
    await _require_admin(session, organization_id, actor)
    await _require_workspace(session, organization_id, workspace_id)
    await _require_employee(session, organization_id, user_id)
    membership = await _assignment_for_update(session, organization_id, user_id)
    if membership is None or membership.status != "active" or membership.deleted_at is not None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="active assignment not found"
        )
    if membership.workspace_id == workspace_id:
        return membership
    previous_workspace = membership.workspace_id
    previous_assigned_at = membership.assigned_at
    membership.workspace_id = workspace_id
    membership.assigned_by = actor.user_id
    membership.assigned_at = datetime.now(UTC)
    try:
        await session.flush()
        await record_audit_event(
            session,
            organization_id=organization_id,
            actor_user_id=actor.user_id,
            event_type="workspace_membership.reassigned",
            target_type="workspace_membership",
            target_id=membership.id,
            details={
                "user_id": str(user_id),
                "from_workspace_id": str(previous_workspace),
                "to_workspace_id": str(workspace_id),
                "previous_assigned_at": previous_assigned_at.isoformat(),
                "assigned_at": membership.assigned_at.isoformat(),
            },
        )
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="workspace assignment changed; refresh"
        ) from exc
    await session.refresh(membership)
    return membership


async def revoke_user_workspace_membership(
    session: AsyncSession,
    *,
    organization_id: UUID,
    user_id: UUID,
    actor_user_id: UUID,
    reason: str,
) -> WorkspaceMembership | None:
    """Revoke within an already-authorized organization lifecycle transaction; never commit."""
    membership = await _assignment_for_update(session, organization_id, user_id)
    if membership is None or membership.status == "removed":
        return membership
    previous_status = membership.status
    membership.status = "removed"
    membership.deleted_at = datetime.now(UTC)
    await record_audit_event(
        session,
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        event_type="workspace_membership.removed",
        target_type="workspace_membership",
        target_id=membership.id,
        details={
            "user_id": str(user_id),
            "workspace_id": str(membership.workspace_id),
            "previous_status": previous_status,
            "assigned_at": membership.assigned_at.isoformat(),
            "removed_at": membership.deleted_at.isoformat(),
            "reason": reason,
        },
    )
    return membership


async def remove_workspace_membership(
    session: AsyncSession,
    *,
    organization_id: UUID,
    workspace_id: UUID,
    user_id: UUID,
    actor: OrganizationMembership,
) -> WorkspaceMembership:
    await _require_admin(session, organization_id, actor)
    await _require_workspace(session, organization_id, workspace_id, active=False)
    membership = await _assignment_for_update(session, organization_id, user_id)
    if membership is None or membership.workspace_id != workspace_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="workspace membership not found"
        )
    if membership.status == "removed":
        return membership
    await revoke_user_workspace_membership(
        session,
        organization_id=organization_id,
        user_id=user_id,
        actor_user_id=actor.user_id,
        reason="explicit_removal",
    )
    await session.commit()
    await session.refresh(membership)
    return membership


async def list_workspace_memberships(
    session: AsyncSession,
    *,
    organization_id: UUID,
    workspace_id: UUID,
    actor: OrganizationMembership,
) -> list[WorkspaceMembership]:
    _, current = await get_authorized_organization(session, organization_id, actor.user_id)
    if current.role == "member":
        workspace = await get_authorized_workspace(session, workspace_id, actor.user_id)
        if workspace.organization_id != organization_id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="no workspace access")
    else:
        await _require_workspace(session, organization_id, workspace_id, active=False)
    result = await session.execute(
        select(WorkspaceMembership)
        .join(
            OrganizationMembership,
            (OrganizationMembership.organization_id == WorkspaceMembership.organization_id)
            & (OrganizationMembership.user_id == WorkspaceMembership.user_id),
        )
        .join(User, User.id == WorkspaceMembership.user_id)
        .where(
            WorkspaceMembership.organization_id == organization_id,
            WorkspaceMembership.workspace_id == workspace_id,
            WorkspaceMembership.status == "active",
            WorkspaceMembership.deleted_at.is_(None),
            OrganizationMembership.role == "member",
            OrganizationMembership.status == "active",
            OrganizationMembership.deleted_at.is_(None),
            User.status == "active",
            User.deleted_at.is_(None),
        )
        .order_by(WorkspaceMembership.assigned_at, WorkspaceMembership.id)
    )
    return list(result.scalars().all())


async def list_user_workspace_memberships(
    session: AsyncSession,
    *,
    organization_id: UUID,
    user_id: UUID,
    actor: OrganizationMembership,
) -> list[WorkspaceMembership]:
    _, current = await get_authorized_organization(session, organization_id, actor.user_id)
    if current.role != "admin" and current.user_id != user_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="no employee access")
    result = await session.execute(
        select(WorkspaceMembership).where(
            WorkspaceMembership.organization_id == organization_id,
            WorkspaceMembership.user_id == user_id,
        )
    )
    return list(result.scalars().all())
