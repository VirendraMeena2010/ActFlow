"""Authenticated organization-scoped notification list (NX-07-02).

Notifications are derived from existing records. Mark-as-seen is intentionally
deferred: there is no notification persistence, so there is no per-user read
state to advance yet (DEC-PROD-008 remains open).
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db import get_db_session
from app.db.models import User
from app.services.notifications import (
    NOTIFICATION_LIMIT,
    NotificationError,
    list_notifications,
)

router = APIRouter(prefix="/notifications", tags=["Notifications"])


class NotificationResponse(BaseModel):
    """One bounded, derived notification."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=120)
    type: Literal[
        "pending_approval",
        "failed_execution",
        "uncertain_execution",
        "integration_sync_error",
    ]
    title: str = Field(min_length=1, max_length=200)
    detail: str = Field(min_length=1, max_length=300)
    created_at: datetime
    target: str = Field(min_length=1, max_length=200)


class NotificationListResponse(BaseModel):
    """Bounded notification page (at most 20 items by construction)."""

    model_config = ConfigDict(extra="forbid")

    items: list[NotificationResponse]
    count: int
    # Mark-as-seen is deferred until a notification read model exists.
    mark_as_seen_supported: bool = False


@router.get("", response_model=NotificationListResponse)
async def get_notifications(
    organization_id: UUID = Query(...),
    limit: int = Query(default=NOTIFICATION_LIMIT, ge=1, le=NOTIFICATION_LIMIT),
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
) -> NotificationListResponse:
    """Return at most 20 derived notifications for the caller's organization."""
    try:
        items = await list_notifications(
            session, current_user.id, organization_id, limit=limit
        )
    except NotificationError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"message": str(exc), "code": exc.code},
        ) from None
    return NotificationListResponse(
        items=[
            NotificationResponse(
                id=item.id,
                type=item.type,
                title=item.title,
                detail=item.detail,
                created_at=item.created_at,
                target=item.target,
            )
            for item in items
        ],
        count=len(items),
    )
