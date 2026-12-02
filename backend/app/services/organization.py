from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.db.models import Organization, OrganizationMembership, User, Workspace, WorkspaceMembership
from app.db.models.invitation import InvitationStatus, OrganizationInvitation
from app.services.access import (
    get_authorized_organization,
    get_authorized_workspace,
    get_authorized_workspace_for_admin,
    require_organization_admin,
)
from app.services.audit import (
    expire_pending_invitations,
    generate_invitation_token,
    hash_invitation_token,
    invitation_expiry,
    normalize_email,
    record_audit_event,
)
from app.services.auth import hash_password
from app.services.workspace_membership import revoke_user_workspace_membership

ALLOWED_ROLES = {"admin", "member"}
ASSIGNABLE_ROLES = {"member"}


async def _save(session: AsyncSession, *, commit: bool = True) -> None:
    try:
        await session.flush()
        if commit:
            await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail="organization state changed; refresh") from exc
    except SQLAlchemyError:
        await session.rollback()
        raise


async def _lock_organization(session: AsyncSession, organization_id: UUID) -> Organization:
    result = await session.execute(
        select(Organization)
        .where(
            Organization.id == organization_id,
            Organization.status == "active",
            Organization.deleted_at.is_(None),
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    organization = result.scalar_one_or_none()
    if organization is None:
        raise HTTPException(status_code=404, detail="active organization not found")
    return organization


async def _admin(
    session: AsyncSession, organization_id: UUID, actor: OrganizationMembership
) -> tuple[Organization, OrganizationMembership]:
    if (
        actor.organization_id != organization_id
        or actor.role != "admin"
        or actor.status != "active"
        or actor.deleted_at is not None
    ):
        raise HTTPException(status_code=403, detail="Admin access required")
    # Serialize membership/authority transitions per organization, before target-user locks.
    organization = await _lock_organization(session, organization_id)
    current = await require_organization_admin(session, organization_id, actor.user_id, lock=True)
    return organization, current


async def _identity_user(session: AsyncSession, user_id: UUID, role: str) -> User:
    result = await session.execute(
        select(User)
        .where(User.id == user_id, User.status == "active", User.deleted_at.is_(None))
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    user = result.scalar_one_or_none()
    if user is None:
        raise HTTPException(status_code=404, detail="active user not found")
    other_role = await session.execute(
        select(OrganizationMembership.id)
        .where(
            OrganizationMembership.user_id == user_id,
            OrganizationMembership.role != role,
        )
        .limit(1)
    )
    if other_role.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=409, detail="a separate Admin and employee login identity is required"
        )
    return user


async def _get_membership_for_update(
    session: AsyncSession, *, organization_id: UUID, user_id: UUID
) -> OrganizationMembership | None:
    result = await session.execute(
        select(OrganizationMembership)
        .where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.user_id == user_id,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return result.scalar_one_or_none()


async def create_organization(
    session: AsyncSession, *, name: str, slug: str, timezone: str, admin_id: UUID
) -> Organization:
    await _identity_user(session, admin_id, "admin")
    existing = await session.execute(select(Organization.id).where(Organization.slug == slug))
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(status_code=409, detail="slug already exists")
    organization = Organization(
        id=uuid4(), name=name, slug=slug, timezone=timezone, status="active"
    )
    membership = OrganizationMembership(
        id=uuid4(),
        organization_id=organization.id,
        user_id=admin_id,
        role="admin",
        status="active",
        can_create_workspaces=False,
    )
    session.add_all([organization, membership])
    await record_audit_event(
        session,
        organization_id=organization.id,
        actor_user_id=admin_id,
        event_type="organization.created",
        target_type="organization",
        target_id=organization.id,
        details={"slug": slug},
    )
    await record_audit_event(
        session,
        organization_id=organization.id,
        actor_user_id=admin_id,
        event_type="membership.admin_assigned",
        target_type="membership",
        target_id=membership.id,
        details={"user_id": str(admin_id), "role": "admin"},
    )
    await _save(session)
    await session.refresh(organization)
    return organization


async def list_organizations(session: AsyncSession, user_id: UUID) -> list[Organization]:
    identity = aliased(OrganizationMembership)
    conflicting_identity = (
        select(identity.id)
        .where(
            identity.user_id == user_id,
            identity.role != OrganizationMembership.role,
        )
        .exists()
    )
    result = await session.execute(
        select(Organization)
        .join(OrganizationMembership, OrganizationMembership.organization_id == Organization.id)
        .join(User, User.id == OrganizationMembership.user_id)
        .where(
            OrganizationMembership.user_id == user_id,
            OrganizationMembership.status == "active",
            OrganizationMembership.deleted_at.is_(None),
            OrganizationMembership.role.in_(("admin", "member")),
            Organization.status == "active",
            Organization.deleted_at.is_(None),
            User.status == "active",
            User.deleted_at.is_(None),
            ~conflicting_identity,
        )
        .order_by(Organization.created_at, Organization.id)
    )
    return list(result.scalars().all())


async def get_organization(
    session: AsyncSession, organization_id: UUID, *, user_id: UUID
) -> Organization:
    organization, _ = await get_authorized_organization(session, organization_id, user_id)
    return organization


async def get_organization_access(
    session: AsyncSession, organization_id: UUID, user_id: UUID
) -> dict[str, Any]:
    _, membership = await get_authorized_organization(session, organization_id, user_id)
    workspace_id = None
    if membership.role == "member":
        result = await session.execute(
            select(Workspace.id)
            .join(
                WorkspaceMembership,
                WorkspaceMembership.workspace_id == Workspace.id,
            )
            .where(
                Workspace.organization_id == organization_id,
                Workspace.deleted_at.is_(None),
                WorkspaceMembership.organization_id == organization_id,
                WorkspaceMembership.user_id == user_id,
                WorkspaceMembership.status == "active",
                WorkspaceMembership.deleted_at.is_(None),
                WorkspaceMembership.role == "member",
            )
        )
        workspace_id = result.scalar_one_or_none()
    return {
        "organization_id": str(organization_id),
        "role": membership.role,
        "environment": "admin" if membership.role == "admin" else "employee",
        "workspace_id": str(workspace_id) if workspace_id else None,
        "can_create_workspaces": membership.role == "admin"
        or bool(membership.can_create_workspaces),
    }


async def update_organization(
    session: AsyncSession,
    *,
    organization: Organization,
    name: str | None,
    timezone: str | None,
    actor: OrganizationMembership,
) -> Organization:
    organization, current = await _admin(session, organization.id, actor)
    changed = []
    for key, value in (("name", name), ("timezone", timezone)):
        if value is not None and value != getattr(organization, key):
            setattr(organization, key, value)
            changed.append(key)
    if changed:
        await record_audit_event(
            session,
            organization_id=organization.id,
            actor_user_id=current.user_id,
            event_type="organization.updated",
            target_type="organization",
            target_id=organization.id,
            details={"changed_fields": changed},
        )
    await _save(session)
    await session.refresh(organization)
    return organization


async def list_members(
    session: AsyncSession,
    organization_id: UUID,
    *,
    actor: OrganizationMembership,
    include_removed: bool = False,
) -> list[OrganizationMembership]:
    await require_organization_admin(session, organization_id, actor.user_id)
    statement = select(OrganizationMembership).where(
        OrganizationMembership.organization_id == organization_id
    )
    if not include_removed:
        statement = statement.where(
            OrganizationMembership.status != "removed", OrganizationMembership.deleted_at.is_(None)
        )
    result = await session.execute(
        statement.order_by(OrganizationMembership.created_at, OrganizationMembership.id)
    )
    return list(result.scalars().all())


async def add_member(
    session: AsyncSession,
    *,
    organization_id: UUID,
    user_id: UUID,
    role: str,
    actor: OrganizationMembership,
) -> OrganizationMembership:
    if role != "member":
        raise HTTPException(status_code=400, detail="only member role can be assigned")
    _, current = await _admin(session, organization_id, actor)
    await _identity_user(session, user_id, "member")
    membership = await _get_membership_for_update(
        session, organization_id=organization_id, user_id=user_id
    )
    previous_status = membership.status if membership is not None else None
    if membership is not None and membership.role != "member":
        raise HTTPException(status_code=409, detail="Admin identity cannot become an employee")
    if membership is not None and membership.status == "active" and membership.deleted_at is None:
        raise HTTPException(status_code=409, detail="already a member")
    await revoke_user_workspace_membership(
        session,
        organization_id=organization_id,
        user_id=user_id,
        actor_user_id=current.user_id,
        reason="organization_membership_rejoined_requires_assignment",
    )
    if membership is None:
        membership = OrganizationMembership(
            id=uuid4(), organization_id=organization_id, user_id=user_id, role="member"
        )
        session.add(membership)
    membership.status = "active"
    membership.deleted_at = None
    membership.can_create_workspaces = False
    await record_audit_event(
        session,
        organization_id=organization_id,
        actor_user_id=current.user_id,
        event_type="membership.reactivated" if previous_status else "membership.added",
        target_type="membership",
        target_id=membership.id,
        details={"user_id": str(user_id), "role": "member", "previous_status": previous_status},
    )
    await _save(session)
    await session.refresh(membership)
    return membership


async def create_employee(
    session: AsyncSession,
    *,
    organization_id: UUID,
    email: str,
    display_name: str,
    position: str | None,
    temporary_password: str,
    workspace_id: UUID,
    actor: OrganizationMembership,
) -> tuple[User, OrganizationMembership, WorkspaceMembership]:
    _, current = await _admin(session, organization_id, actor)
    normalized_email = normalize_email(email)
    existing = await session.execute(select(User).where(User.email == normalized_email))
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(status_code=409, detail="email already registered")
    workspace_result = await session.execute(
        select(Workspace).where(
            Workspace.id == workspace_id,
            Workspace.organization_id == organization_id,
            Workspace.deleted_at.is_(None),
            Workspace.status == "active",
        )
    )
    workspace = workspace_result.scalar_one_or_none()
    if workspace is None:
        raise HTTPException(
            status_code=404, detail="active workspace not found in this organization"
        )
    user = User(
        email=normalized_email,
        password_hash=await asyncio.to_thread(hash_password, temporary_password),
        display_name=display_name,
        token_version=0,
        must_change_password=True,
    )
    session.add(user)
    await session.flush()
    await session.refresh(user)
    membership = OrganizationMembership(
        id=uuid4(),
        organization_id=organization_id,
        user_id=user.id,
        role="member",
        status="active",
        can_create_workspaces=False,
        position=position,
    )
    session.add(membership)
    await session.flush()
    await session.refresh(membership)
    ws_membership = WorkspaceMembership(
        id=uuid4(),
        organization_id=organization_id,
        workspace_id=workspace_id,
        user_id=user.id,
        role="member",
        status="active",
        assigned_by=current.user_id,
    )
    session.add(ws_membership)
    await record_audit_event(
        session,
        organization_id=organization_id,
        actor_user_id=current.user_id,
        event_type="employee.created",
        target_type="user",
        target_id=user.id,
        details={
            "user_id": str(user.id),
            "email": normalized_email,
            "role": "member",
            "workspace_id": str(workspace_id),
            "position": position,
        },
    )
    await _save(session)
    await session.refresh(user)
    await session.refresh(membership)
    await session.refresh(ws_membership)
    return user, membership, ws_membership


async def update_member_role(
    session: AsyncSession,
    *,
    organization_id: UUID,
    target_user_id: UUID,
    role: str | None,
    actor: OrganizationMembership,
    can_create_workspaces: bool | None = None,
    status_value: str | None = None,
) -> OrganizationMembership:
    _, current = await _admin(session, organization_id, actor)
    if role is not None and role not in ALLOWED_ROLES:
        raise HTTPException(status_code=400, detail="invalid role")
    if status_value is not None and status_value not in {"active", "inactive"}:
        raise HTTPException(status_code=400, detail="invalid membership status")
    target = await _get_membership_for_update(
        session, organization_id=organization_id, user_id=target_user_id
    )
    if target is None or target.status == "removed" or target.deleted_at is not None:
        raise HTTPException(status_code=404, detail="member not found; rejoin explicitly")
    if role is not None and role != target.role:
        raise HTTPException(
            status_code=409,
            detail="identity roles cannot change; use separate identities and Admin transfer",
        )
    if target.role == "admin":
        if status_value is not None or can_create_workspaces is not None:
            raise HTTPException(
                status_code=409, detail="Admin authority changes require Admin transfer"
            )
        return target
    if can_create_workspaces and (status_value or target.status) != "active":
        raise HTTPException(
            status_code=409,
            detail="only active employees can receive workspace creation permission",
        )
    old_status, old_permission = target.status, bool(target.can_create_workspaces)
    if status_value is not None and status_value != target.status:
        if status_value == "active":
            await _identity_user(session, target_user_id, "member")
            await revoke_user_workspace_membership(
                session,
                organization_id=organization_id,
                user_id=target_user_id,
                actor_user_id=current.user_id,
                reason="organization_membership_rejoined_requires_assignment",
            )
        else:
            await revoke_user_workspace_membership(
                session,
                organization_id=organization_id,
                user_id=target_user_id,
                actor_user_id=current.user_id,
                reason="organization_membership_deactivated",
            )
        target.status = status_value
        target.can_create_workspaces = False
    if can_create_workspaces is not None:
        if target.status != "active" and can_create_workspaces:
            raise HTTPException(
                status_code=409,
                detail="only active employees can receive workspace creation permission",
            )
        target.can_create_workspaces = can_create_workspaces
    if target.status != old_status or bool(target.can_create_workspaces) != old_permission:
        await record_audit_event(
            session,
            organization_id=organization_id,
            actor_user_id=current.user_id,
            event_type="membership.permissions_changed",
            target_type="membership",
            target_id=target.id,
            details={
                "user_id": str(target_user_id),
                "previous_status": old_status,
                "status": target.status,
                "previous_can_create_workspaces": old_permission,
                "can_create_workspaces": bool(target.can_create_workspaces),
            },
        )
    await _save(session)
    await session.refresh(target)
    return target


async def transfer_admin(
    session: AsyncSession,
    *,
    organization_id: UUID,
    target_user_id: UUID,
    actor: OrganizationMembership,
) -> tuple[OrganizationMembership, OrganizationMembership]:
    _, current = await _admin(session, organization_id, actor)
    if current.user_id == target_user_id:
        raise HTTPException(status_code=400, detail="already Admin")
    await _identity_user(session, target_user_id, "admin")
    target = await _get_membership_for_update(
        session, organization_id=organization_id, user_id=target_user_id
    )
    if target is not None and (target.role != "admin" or target.status == "active"):
        raise HTTPException(
            status_code=409, detail="Admin transfer requires a separate non-employee identity"
        )
    current.status, current.deleted_at, current.can_create_workspaces = (
        "removed",
        datetime.now(UTC),
        False,
    )
    # Release the partial unique slot before inserting/reactivating the successor.
    # Deferred database validation checks exactly one Admin at transaction end.
    await _save(session, commit=False)
    if target is None:
        target = OrganizationMembership(
            id=uuid4(), organization_id=organization_id, user_id=target_user_id, role="admin"
        )
        session.add(target)
    target.status, target.deleted_at, target.can_create_workspaces = "active", None, False
    await record_audit_event(
        session,
        organization_id=organization_id,
        actor_user_id=current.user_id,
        event_type="membership.admin_transferred",
        target_type="membership",
        target_id=target.id,
        details={
            "from_user_id": str(current.user_id),
            "to_user_id": str(target_user_id),
            "previous_admin_status": "removed",
            "previous_admin_role": "admin",
        },
    )
    await _save(session)
    await session.refresh(current)
    await session.refresh(target)
    return current, target


async def remove_member(
    session: AsyncSession,
    *,
    organization_id: UUID,
    target_user_id: UUID,
    actor: OrganizationMembership,
) -> OrganizationMembership:
    _, current = await _admin(session, organization_id, actor)
    target = await _get_membership_for_update(
        session, organization_id=organization_id, user_id=target_user_id
    )
    if target is None:
        raise HTTPException(status_code=404, detail="member not found")
    if target.role == "admin":
        raise HTTPException(
            status_code=409, detail="cannot remove the Admin; transfer authority first"
        )
    await revoke_user_workspace_membership(
        session,
        organization_id=organization_id,
        user_id=target_user_id,
        actor_user_id=current.user_id,
        reason="organization_membership_removed",
    )
    if target.status == "removed":
        await _save(session)
        return target
    target.status, target.deleted_at, target.can_create_workspaces = (
        "removed",
        datetime.now(UTC),
        False,
    )
    await record_audit_event(
        session,
        organization_id=organization_id,
        actor_user_id=current.user_id,
        event_type="membership.removed",
        target_type="membership",
        target_id=target.id,
        details={"user_id": str(target_user_id), "previous_role": target.role},
    )
    await _save(session)
    await session.refresh(target)
    return target


async def create_invitation(
    session: AsyncSession,
    *,
    organization_id: UUID,
    invited_email: str,
    invited_role: str,
    actor: OrganizationMembership,
    expires_in_days: int = 7,
) -> tuple[OrganizationInvitation, str]:
    _, current = await _admin(session, organization_id, actor)
    if invited_role != "member":
        raise HTTPException(status_code=400, detail="only member role can be invited")
    if not 1 <= expires_in_days <= 30:
        raise HTTPException(status_code=400, detail="invalid invitation lifetime")
    email = normalize_email(invited_email)
    await expire_pending_invitations(
        session, organization_id=organization_id, invited_email=email, actor_user_id=current.user_id
    )
    existing = await session.execute(
        select(OrganizationInvitation).where(
            OrganizationInvitation.organization_id == organization_id,
            OrganizationInvitation.invited_email == email,
            OrganizationInvitation.status == InvitationStatus.PENDING,
            OrganizationInvitation.deleted_at.is_(None),
        )
    )
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(status_code=409, detail="pending invitation exists")
    user_result = await session.execute(select(User).where(func.lower(User.email) == email))
    invited_user = user_result.scalar_one_or_none()
    if invited_user is not None:
        await _identity_user(session, invited_user.id, "member")
        member = await _get_membership_for_update(
            session, organization_id=organization_id, user_id=invited_user.id
        )
        if member is not None and member.status == "active" and member.deleted_at is None:
            raise HTTPException(status_code=409, detail="already a member")
    raw_token, token_hash = generate_invitation_token()
    invitation = OrganizationInvitation(
        id=uuid4(),
        organization_id=organization_id,
        invited_email=email,
        invited_user_id=invited_user.id if invited_user else None,
        invited_role="member",
        token_hash=token_hash,
        status=InvitationStatus.PENDING,
        expires_at=invitation_expiry(expires_in_days),
        invited_by_user_id=current.user_id,
        last_sent_at=datetime.now(UTC),
    )
    session.add(invitation)
    await record_audit_event(
        session,
        organization_id=organization_id,
        actor_user_id=current.user_id,
        event_type="invitation.created",
        target_type="invitation",
        target_id=invitation.id,
        details={"role": "member", "expires_at": invitation.expires_at.isoformat()},
    )
    await _save(session)
    await session.refresh(invitation)
    return invitation, raw_token


async def list_invitations(
    session: AsyncSession,
    *,
    organization_id: UUID,
    actor: OrganizationMembership,
) -> list[OrganizationInvitation]:
    await _admin(session, organization_id, actor)
    await expire_pending_invitations(
        session, organization_id=organization_id, actor_user_id=actor.user_id
    )
    result = await session.execute(
        select(OrganizationInvitation)
        .where(
            OrganizationInvitation.organization_id == organization_id,
            OrganizationInvitation.deleted_at.is_(None),
        )
        .order_by(OrganizationInvitation.created_at.desc(), OrganizationInvitation.id)
    )
    invitations = list(result.scalars().all())
    await _save(session)
    return invitations


async def cancel_invitation(
    session: AsyncSession,
    *,
    organization_id: UUID,
    invitation_id: UUID,
    actor: OrganizationMembership,
) -> OrganizationInvitation:
    _, current = await _admin(session, organization_id, actor)
    result = await session.execute(
        select(OrganizationInvitation)
        .where(
            OrganizationInvitation.id == invitation_id,
            OrganizationInvitation.organization_id == organization_id,
            OrganizationInvitation.deleted_at.is_(None),
        )
        .with_for_update()
    )
    invitation = result.scalar_one_or_none()
    if invitation is None:
        raise HTTPException(status_code=404, detail="invitation not found")
    if invitation.status != InvitationStatus.PENDING:
        raise HTTPException(status_code=409, detail="invitation is not pending")
    expired = invitation.expires_at <= datetime.now(UTC)
    invitation.status = InvitationStatus.EXPIRED if expired else InvitationStatus.CANCELED
    if not expired:
        invitation.canceled_at = datetime.now(UTC)
    await record_audit_event(
        session,
        organization_id=organization_id,
        actor_user_id=current.user_id,
        event_type="invitation.expired" if expired else "invitation.canceled",
        target_type="invitation",
        target_id=invitation.id,
    )
    await _save(session)
    if expired:
        raise HTTPException(status_code=409, detail="invitation expired")
    await session.refresh(invitation)
    return invitation


async def accept_invitation(
    session: AsyncSession, *, token: str, current_user: User
) -> OrganizationInvitation:
    result = await session.execute(
        select(OrganizationInvitation).where(
            OrganizationInvitation.token_hash == hash_invitation_token(token),
            OrganizationInvitation.deleted_at.is_(None),
        )
    )
    invitation = result.scalar_one_or_none()
    if invitation is None:
        raise HTTPException(status_code=404, detail="invitation not found")
    if normalize_email(current_user.email) != invitation.invited_email or (
        invitation.invited_user_id is not None and invitation.invited_user_id != current_user.id
    ):
        raise HTTPException(status_code=403, detail="invitation email mismatch")
    await _lock_organization(session, invitation.organization_id)
    user = await _identity_user(session, current_user.id, "member")
    locked = await session.execute(
        select(OrganizationInvitation)
        .where(
            OrganizationInvitation.id == invitation.id,
            OrganizationInvitation.token_hash == hash_invitation_token(token),
            OrganizationInvitation.deleted_at.is_(None),
        )
        .with_for_update()
    )
    invitation = locked.scalar_one_or_none()
    if (
        invitation is None
        or normalize_email(user.email) != invitation.invited_email
        or (invitation.invited_user_id is not None and invitation.invited_user_id != user.id)
    ):
        raise HTTPException(status_code=403, detail="invitation is not available for this identity")
    if invitation.status != InvitationStatus.PENDING:
        raise HTTPException(status_code=409, detail="invitation is not pending")
    if invitation.invited_role != "member":
        raise HTTPException(status_code=409, detail="only employee invitations can be accepted")
    if invitation.expires_at <= datetime.now(UTC):
        invitation.status = InvitationStatus.EXPIRED
        await record_audit_event(
            session,
            organization_id=invitation.organization_id,
            actor_user_id=user.id,
            event_type="invitation.expired",
            target_type="invitation",
            target_id=invitation.id,
        )
        await _save(session)
        raise HTTPException(status_code=410, detail="invitation expired")
    membership = await _get_membership_for_update(
        session, organization_id=invitation.organization_id, user_id=user.id
    )
    if membership is not None and membership.role != "member":
        raise HTTPException(status_code=409, detail="Admin identity cannot become an employee")
    if membership is None:
        membership = OrganizationMembership(
            id=uuid4(), organization_id=invitation.organization_id, user_id=user.id, role="member"
        )
        session.add(membership)
    if membership.status != "active" or membership.deleted_at is not None:
        await revoke_user_workspace_membership(
            session,
            organization_id=invitation.organization_id,
            user_id=user.id,
            actor_user_id=user.id,
            reason="organization_membership_rejoined_requires_assignment",
        )
        membership.status, membership.deleted_at, membership.can_create_workspaces = (
            "active",
            None,
            False,
        )
    invitation.status, invitation.accepted_at = InvitationStatus.ACCEPTED, datetime.now(UTC)
    invitation.accepted_by_user_id, invitation.invited_user_id = user.id, user.id
    await record_audit_event(
        session,
        organization_id=invitation.organization_id,
        actor_user_id=user.id,
        event_type="invitation.accepted",
        target_type="invitation",
        target_id=invitation.id,
        details={"user_id": str(user.id), "role": "member", "membership_id": str(membership.id)},
    )
    await _save(session)
    await session.refresh(invitation)
    return invitation


async def create_workspace(
    session: AsyncSession,
    *,
    organization_id: UUID,
    workspace_type: str,
    name: str | None,
    timezone: str,
    created_by: UUID,
) -> Workspace:
    _, actor = await get_authorized_organization(session, organization_id, created_by, lock=True)
    if actor.role != "admin" and not actor.can_create_workspaces:
        raise HTTPException(status_code=403, detail="workspace creation permission required")
    if workspace_type not in {"daily", "general"}:
        raise HTTPException(status_code=400, detail="invalid workspace type")
    workspace = Workspace(
        id=uuid4(),
        organization_id=organization_id,
        workspace_type=workspace_type,
        name=name,
        timezone=timezone,
        created_by=created_by,
        status="active",
    )
    session.add(workspace)
    await record_audit_event(
        session,
        organization_id=organization_id,
        actor_user_id=created_by,
        event_type="workspace.created",
        target_type="workspace",
        target_id=workspace.id,
        details={"workspace_type": workspace_type, "creator_assigned": False},
    )
    await _save(session)
    await session.refresh(workspace)
    return workspace


async def list_workspaces(
    session: AsyncSession, organization_id: UUID, *, user_id: UUID
) -> list[Workspace]:
    _, actor = await get_authorized_organization(session, organization_id, user_id)
    statement = select(Workspace).where(
        Workspace.organization_id == organization_id, Workspace.deleted_at.is_(None)
    )
    if actor.role == "member":
        statement = statement.join(
            WorkspaceMembership, WorkspaceMembership.workspace_id == Workspace.id
        ).where(
            WorkspaceMembership.organization_id == organization_id,
            WorkspaceMembership.user_id == user_id,
            WorkspaceMembership.status == "active",
            WorkspaceMembership.deleted_at.is_(None),
            WorkspaceMembership.role == "member",
        )
    result = await session.execute(statement.order_by(Workspace.created_at, Workspace.id))
    return list(result.scalars().all())


async def get_workspace(session: AsyncSession, workspace_id: UUID, *, user_id: UUID) -> Workspace:
    return await get_authorized_workspace(session, workspace_id, user_id)


async def update_workspace(
    session: AsyncSession,
    *,
    workspace: Workspace,
    name: str | None,
    status_value: str | None,
    timezone: str | None,
    actor: OrganizationMembership,
) -> Workspace:
    _, current = await _admin(session, workspace.organization_id, actor)
    workspace = await get_authorized_workspace_for_admin(
        session, workspace.id, current.user_id, lock=True
    )
    if status_value is not None and status_value not in {"active", "archived"}:
        raise HTTPException(status_code=400, detail="invalid workspace status")
    changed = []
    for key, value in (("name", name), ("status", status_value), ("timezone", timezone)):
        if value is not None and value != getattr(workspace, key):
            setattr(workspace, key, value)
            changed.append(key)
    if changed:
        await record_audit_event(
            session,
            organization_id=workspace.organization_id,
            actor_user_id=current.user_id,
            event_type="workspace.updated",
            target_type="workspace",
            target_id=workspace.id,
            details={"changed_fields": changed},
        )
    await _save(session)
    await session.refresh(workspace)
    return workspace


async def delete_organization(
    session: AsyncSession, organization_id: UUID, *, actor: OrganizationMembership
) -> None:
    organization, current = await _admin(session, organization_id, actor)
    members = await session.execute(
        select(OrganizationMembership)
        .where(
            OrganizationMembership.organization_id == organization_id,
        )
        .with_for_update()
    )
    for member in members.scalars().all():
        if member.role == "member":
            await revoke_user_workspace_membership(
                session,
                organization_id=organization_id,
                user_id=member.user_id,
                actor_user_id=current.user_id,
                reason="organization_deleted",
            )
        if member.status == "active":
            member.status = "inactive"
        member.can_create_workspaces = False
    pending = await session.execute(
        select(OrganizationInvitation)
        .where(
            OrganizationInvitation.organization_id == organization_id,
            OrganizationInvitation.status == InvitationStatus.PENDING,
        )
        .with_for_update()
    )
    for invitation in pending.scalars().all():
        invitation.status, invitation.canceled_at = InvitationStatus.CANCELED, datetime.now(UTC)
    organization.status, organization.deleted_at = "inactive", datetime.now(UTC)
    await record_audit_event(
        session,
        organization_id=organization_id,
        actor_user_id=current.user_id,
        event_type="organization.deleted",
        target_type="organization",
        target_id=organization_id,
        details={"soft_deleted": True},
    )
    await _save(session)
