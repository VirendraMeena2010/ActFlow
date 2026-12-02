import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.audit_event import AuditEvent
from app.db.models.invitation import InvitationStatus, OrganizationInvitation
from app.db.models.membership import OrganizationMembership
from app.services.access import require_organization_admin


def normalize_email(email: str) -> str:
    return email.strip().lower()


def hash_invitation_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def generate_invitation_token() -> tuple[str, str]:
    token = secrets.token_urlsafe(32)
    return token, hash_invitation_token(token)


def invitation_expiry(days: int = 7) -> datetime:
    return datetime.now(UTC) + timedelta(days=days)


async def record_audit_event(
    session: AsyncSession,
    *,
    organization_id: UUID | None,
    actor_user_id: UUID | None,
    event_type: str,
    target_type: str | None = None,
    target_id: UUID | str | None = None,
    details: dict[str, Any] | None = None,
) -> AuditEvent:
    event = AuditEvent(
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        event_type=event_type,
        target_type=target_type,
        target_id=str(target_id) if target_id is not None else None,
        details=details,
    )
    session.add(event)
    return event


async def expire_pending_invitations(
    session: AsyncSession,
    *,
    organization_id: UUID | None = None,
    invited_email: str | None = None,
    actor_user_id: UUID | None = None,
) -> int:
    stmt = select(OrganizationInvitation).where(
        OrganizationInvitation.status == InvitationStatus.PENDING,
        OrganizationInvitation.expires_at <= datetime.now(UTC),
    )
    if organization_id is not None:
        stmt = stmt.where(OrganizationInvitation.organization_id == organization_id)
    if invited_email is not None:
        stmt = stmt.where(OrganizationInvitation.invited_email == normalize_email(invited_email))
    result = await session.execute(stmt.execution_options(populate_existing=True))
    rows = list(result.scalars().all())
    for inv in rows:
        inv.status = InvitationStatus.EXPIRED
        await record_audit_event(
            session,
            organization_id=inv.organization_id,
            actor_user_id=actor_user_id,
            event_type="invitation.expired",
            target_type="invitation",
            target_id=inv.id,
        )
    return len(rows)


async def get_active_admin_count(session: AsyncSession, organization_id: UUID) -> int:
    result = await session.execute(
        select(func.count())
        .select_from(OrganizationMembership)
        .where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.role == "admin",
            OrganizationMembership.status == "active",
            OrganizationMembership.deleted_at.is_(None),
        )
    )
    return int(result.scalar_one())


async def list_audit_events(
    session: AsyncSession, *, organization_id: UUID, user_id: UUID, limit: int = 50, offset: int = 0
) -> tuple[list[AuditEvent], int]:
    await require_organization_admin(session, organization_id, user_id)
    if not 1 <= limit <= 100 or offset < 0:
        raise ValueError("invalid audit pagination")
    total = await session.execute(
        select(func.count(AuditEvent.id)).where(AuditEvent.organization_id == organization_id)
    )
    result = await session.execute(
        select(AuditEvent)
        .where(AuditEvent.organization_id == organization_id)
        .order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return list(result.scalars().all()), int(total.scalar_one())
