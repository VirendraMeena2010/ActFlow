"""Derived, organization-scoped in-app notifications (NX-07-02 / DEC-PROD-008).

Notifications are *computed* from existing authoritative records rather than
stored in a new table. That keeps the model reversible while the product
decision in DEC-PROD-008 is still open, and it means a notification can never
become stale relative to the record it describes.

Sources:

* ``pending_approval`` — action proposals still pending after a threshold;
* ``failed_execution`` — executions that failed within the recent window;
* ``uncertain_execution`` — executions whose provider outcome is unconfirmed;
* ``integration_sync_error`` — Google integrations whose sync counter is non-zero.

Titles are fixed public strings. No email content, provider error text, token,
or other organization's identifier is ever included.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    ActionProposal,
    CalendarSyncState,
    GmailSyncState,
    GoogleIntegration,
)
from app.services.access import get_authorized_organization

logger = structlog.get_logger(__name__)

NOTIFICATION_LIMIT = 20
NOTIFICATION_APPROVAL_AGE = timedelta(hours=4)
NOTIFICATION_EXECUTION_WINDOW = timedelta(days=7)

NotificationType = Literal[
    "pending_approval",
    "failed_execution",
    "uncertain_execution",
    "integration_sync_error",
]


@dataclass(frozen=True)
class Notification:
    """One actionable notification derived from existing records."""

    id: str
    type: NotificationType
    title: str
    detail: str
    created_at: datetime
    target: str


class NotificationError(RuntimeError):
    """Notifications could not be derived safely."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 503,
        code: str = "notifications_unavailable",
    ):
        super().__init__(message)
        self.status_code = status_code
        self.code = code


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


async def list_notifications(
    session: AsyncSession,
    user_id: UUID,
    organization_id: UUID,
    *,
    now: datetime | None = None,
    limit: int = NOTIFICATION_LIMIT,
) -> list[Notification]:
    """Return up to ``limit`` notifications for an authorized organization."""
    if type(limit) is not int or not 1 <= limit <= NOTIFICATION_LIMIT:
        raise NotificationError(
            "Invalid notification limit.", status_code=400, code="invalid_notification_limit"
        )
    from fastapi import HTTPException

    try:
        await get_authorized_organization(session, organization_id, user_id)
    except HTTPException:
        raise NotificationError(
            "No access to this organization.", status_code=403, code="no_organization_access"
        ) from None

    current = now or datetime.now(UTC)
    items: list[Notification] = []

    approval_cutoff = current - NOTIFICATION_APPROVAL_AGE
    pending = (
        await session.scalars(
            select(ActionProposal)
            .where(
                ActionProposal.organization_id == organization_id,
                ActionProposal.status == "pending",
                ActionProposal.deleted_at.is_(None),
                ActionProposal.created_at <= approval_cutoff,
            )
            .order_by(ActionProposal.created_at.asc())
            .limit(NOTIFICATION_LIMIT)
        )
    ).all()
    for proposal in pending:
        created_at = _aware(proposal.created_at)
        # Re-checked in Python so the threshold holds even if a caller supplies a
        # pre-filtered collection; the SQL predicate remains the primary filter.
        if created_at is None or created_at > approval_cutoff:
            continue
        items.append(
            Notification(
                id=f"approval:{proposal.id}",
                type="pending_approval",
                title="An action proposal is awaiting your approval",
                detail="Review the exact parameters before approving.",
                created_at=created_at,
                target="/approvals",
            )
        )

    execution_cutoff = current - NOTIFICATION_EXECUTION_WINDOW
    executions = (
        await session.scalars(
            select(ActionProposal)
            .where(
                ActionProposal.organization_id == organization_id,
                ActionProposal.status.in_(("failed", "uncertain")),
                ActionProposal.deleted_at.is_(None),
                ActionProposal.executed_at.is_not(None),
                ActionProposal.executed_at >= execution_cutoff,
            )
            .order_by(ActionProposal.executed_at.desc())
            .limit(NOTIFICATION_LIMIT)
        )
    ).all()
    for proposal in executions:
        executed_at = _aware(proposal.executed_at)
        if executed_at is None or executed_at < execution_cutoff:
            continue
        if proposal.status == "uncertain":
            items.append(
                Notification(
                    id=f"uncertain_execution:{proposal.id}",
                    type="uncertain_execution",
                    title="An approved action has an unconfirmed outcome",
                    detail="The provider did not confirm the result. Reconcile before retrying.",
                    created_at=executed_at,
                    target="/approvals",
                )
            )
        else:
            items.append(
                Notification(
                    id=f"failed_execution:{proposal.id}",
                    type="failed_execution",
                    title="An approved action could not be completed",
                    detail="Open the proposal to see the recorded outcome.",
                    created_at=executed_at,
                    target="/approvals",
                )
            )

    items.extend(await _integration_notifications(session, organization_id))

    items.sort(key=lambda item: (item.created_at, item.id), reverse=True)
    return items[:limit]


async def _integration_notifications(
    session: AsyncSession, organization_id: UUID
) -> list[Notification]:
    """Report integrations whose sync counter is non-zero, without error text."""
    notifications: list[Notification] = []
    reported_at = datetime.now(UTC)
    pairs = (
        ("gmail", GmailSyncState),
        ("calendar", CalendarSyncState),
    )
    for service, model in pairs:
        rows = (
            await session.execute(
                select(GoogleIntegration.id, model.sync_errors_count, model.updated_at)
                .join(model, model.integration_id == GoogleIntegration.id)
                .where(
                    GoogleIntegration.organization_id == organization_id,
                    GoogleIntegration.status == "active",
                    GoogleIntegration.deleted_at.is_(None),
                    model.deleted_at.is_(None),
                    model.sync_errors_count > 0,
                )
                .limit(NOTIFICATION_LIMIT)
            )
        ).all()
        for integration_id, _count, updated_at in rows:
            notifications.append(
                Notification(
                    id=f"integration_sync_error:{integration_id}:{service}",
                    type="integration_sync_error",
                    title=f"Google {service.capitalize()} synchronization is failing",
                    detail="Reconnect the integration or retry synchronization.",
                    # Uses the sync state's own timestamp so the entry reflects when
                    # the failure was recorded instead of drifting on every request.
                    created_at=_aware(updated_at) or reported_at,
                    target="/integrations",
                )
            )
    return notifications


__all__ = [
    "NOTIFICATION_APPROVAL_AGE",
    "NOTIFICATION_LIMIT",
    "Notification",
    "NotificationError",
    "NotificationType",
    "list_notifications",
]
