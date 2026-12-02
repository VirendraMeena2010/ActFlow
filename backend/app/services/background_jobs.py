"""Atomic, organization-scoped persistence for the ARQ job lifecycle."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import and_, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import BackgroundJobRun

_TERMINAL_STATUSES = {"succeeded", "failed"}
_SAFE_ERROR_CLASS = re.compile(r"[A-Za-z][A-Za-z0-9_.]{0,127}\Z")


def _error_class(value: str | None) -> str | None:
    if value is None:
        return None
    return value if _SAFE_ERROR_CLASS.fullmatch(value) else "UnknownError"


async def record_enqueued(
    session: AsyncSession,
    *,
    job_id: str,
    function_name: str,
    organization_id: UUID,
    workspace_id: UUID | None,
    user_id: UUID | None,
    enqueued_at: datetime | None = None,
) -> bool:
    """Insert a queued record once; duplicate IDs never change their identity."""
    statement = (
        insert(BackgroundJobRun)
        .values(
            id=job_id,
            function_name=function_name,
            organization_id=organization_id,
            workspace_id=workspace_id,
            user_id=user_id,
            status="queued",
            attempt_count=0,
            enqueued_at=enqueued_at or datetime.now(UTC),
        )
        .on_conflict_do_nothing(index_elements=[BackgroundJobRun.id])
        .returning(BackgroundJobRun.id)
    )
    try:
        inserted = (await session.execute(statement)).scalar_one_or_none() is not None
        if not inserted:
            existing = await session.scalar(
                select(BackgroundJobRun).where(BackgroundJobRun.id == job_id)
            )
            if existing is None or (
                existing.function_name != function_name
                or existing.organization_id != organization_id
                or existing.workspace_id != workspace_id
                or existing.user_id != user_id
            ):
                raise ValueError("job ID already belongs to a different durable job identity")
        await session.commit()
        return inserted
    except BaseException:
        await session.rollback()
        raise


async def mark_in_progress(
    session: AsyncSession,
    *,
    job_id: str,
    function_name: str,
    organization_id: UUID,
    workspace_id: UUID | None,
    user_id: UUID | None,
    attempt: int,
    started_at: datetime | None = None,
) -> bool:
    """Upsert the worker-start transition to tolerate worker/enqueue races."""
    if type(attempt) is not int or attempt < 1:
        raise ValueError("attempt must be a positive integer")
    workspace_match = (
        BackgroundJobRun.workspace_id.is_(None)
        if workspace_id is None
        else BackgroundJobRun.workspace_id == workspace_id
    )
    statement = (
        insert(BackgroundJobRun)
        .values(
            id=job_id,
            function_name=function_name,
            organization_id=organization_id,
            workspace_id=workspace_id,
            user_id=user_id,
            status="in_progress",
            attempt_count=attempt,
            started_at=started_at or datetime.now(UTC),
        )
        .on_conflict_do_update(
            index_elements=[BackgroundJobRun.id],
            set_={
                "status": "in_progress",
                "started_at": func.coalesce(
                    BackgroundJobRun.started_at, started_at or datetime.now(UTC)
                ),
                "attempt_count": func.greatest(BackgroundJobRun.attempt_count, attempt),
            },
            where=and_(
                BackgroundJobRun.function_name == function_name,
                BackgroundJobRun.organization_id == organization_id,
                workspace_match,
                BackgroundJobRun.user_id == user_id,
                BackgroundJobRun.status.in_(("queued", "in_progress")),
            ),
        )
        .returning(BackgroundJobRun.id)
    )
    try:
        changed = (await session.execute(statement)).scalar_one_or_none() is not None
        await session.commit()
        return changed
    except BaseException:
        await session.rollback()
        raise


async def mark_finished(
    session: AsyncSession,
    *,
    job_id: str,
    function_name: str,
    organization_id: UUID,
    workspace_id: UUID | None,
    user_id: UUID | None,
    status: str,
    error_class: str | None = None,
    finished_at: datetime | None = None,
) -> bool:
    """Finish a matching nonterminal row without allowing terminal regression."""
    if status not in _TERMINAL_STATUSES:
        raise ValueError("status must be succeeded or failed")
    safe_class = _error_class(error_class) if status == "failed" else None
    workspace_match = (
        BackgroundJobRun.workspace_id.is_(None)
        if workspace_id is None
        else BackgroundJobRun.workspace_id == workspace_id
    )
    completed_at = finished_at or datetime.now(UTC)
    statement = (
        insert(BackgroundJobRun)
        .values(
            id=job_id,
            function_name=function_name,
            organization_id=organization_id,
            workspace_id=workspace_id,
            user_id=user_id,
            status=status,
            finished_at=completed_at,
            error_class=safe_class,
        )
        .on_conflict_do_update(
            index_elements=[BackgroundJobRun.id],
            set_={"status": status, "finished_at": completed_at, "error_class": safe_class},
            where=and_(
                BackgroundJobRun.function_name == function_name,
                BackgroundJobRun.organization_id == organization_id,
                workspace_match,
                BackgroundJobRun.user_id == user_id,
                BackgroundJobRun.status.in_(("queued", "in_progress")),
            ),
        )
        .returning(BackgroundJobRun.id)
    )
    try:
        changed = (await session.execute(statement)).scalar_one_or_none() is not None
        await session.commit()
        return changed
    except BaseException:
        await session.rollback()
        raise
