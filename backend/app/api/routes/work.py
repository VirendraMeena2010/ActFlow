from collections.abc import AsyncIterator
from uuid import UUID

import structlog
from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db import get_db_session
from app.db.models import User
from app.domains.work import CommitmentStatus, TaskStatus, WorkError, WorkPriority, WorkSource
from app.schemas.work import (
    CommitmentCreateRequest,
    CommitmentListResponse,
    CommitmentResponse,
    CommitmentTaskLinkRequest,
    CommitmentUpdateRequest,
    CommittedTo,
    TaskCreateRequest,
    TaskListResponse,
    TaskResponse,
    TaskUpdateRequest,
    WorkTimestamp,
)
from app.services.work import WorkService, rollback_work

tasks_router = APIRouter(prefix="/tasks", tags=["Tasks"])
commitments_router = APIRouter(prefix="/commitments", tags=["Commitments"])
logger = structlog.get_logger(__name__)


async def work_session(
    session: AsyncSession = Depends(get_db_session),
) -> AsyncIterator[AsyncSession]:
    try:
        yield session
    except SQLAlchemyError as exc:
        await rollback_work(session)
        logger.error("work_database_failure", exception_type=type(exc).__name__)
        raise WorkError(
            "Work is temporarily unavailable. Please try again.",
            status_code=503,
            code="work_unavailable",
        ) from exc


def work_service(
    session: AsyncSession = Depends(work_session, scope="function"),
    current_user: User = Depends(get_current_user),
) -> WorkService:
    return WorkService(session, current_user.id)


@tasks_router.post("", response_model=TaskResponse, status_code=status.HTTP_201_CREATED)
async def create_task(
    payload: TaskCreateRequest, service: WorkService = Depends(work_service)
) -> TaskResponse:
    return await service.create_task(payload)


@tasks_router.get("", response_model=TaskListResponse)
async def list_tasks(
    workspace_id: UUID,
    status: TaskStatus | None = None,
    priority: WorkPriority | None = None,
    due_before: WorkTimestamp | None = None,
    due_after: WorkTimestamp | None = None,
    assigned_to: UUID | None = None,
    commitment_id: UUID | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    service: WorkService = Depends(work_service),
) -> TaskListResponse:
    return await service.list_tasks(
        workspace_id,
        status=status,
        priority=priority,
        due_before=due_before,
        due_after=due_after,
        assigned_to=assigned_to,
        commitment_id=commitment_id,
        limit=limit,
        offset=offset,
    )


@tasks_router.get("/{task_id}", response_model=TaskResponse)
async def get_task(
    task_id: UUID, workspace_id: UUID, service: WorkService = Depends(work_service)
) -> TaskResponse:
    return await service.get_task(workspace_id, task_id)


@tasks_router.patch("/{task_id}", response_model=TaskResponse)
async def update_task(
    task_id: UUID,
    workspace_id: UUID,
    payload: TaskUpdateRequest,
    service: WorkService = Depends(work_service),
) -> TaskResponse:
    return await service.update_task(workspace_id, task_id, payload)


@tasks_router.delete("/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
async def archive_task(
    task_id: UUID,
    workspace_id: UUID,
    expected_version: int = Query(ge=1),
    service: WorkService = Depends(work_service),
) -> Response:
    await service.archive_task(workspace_id, task_id, expected_version)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@commitments_router.post("", response_model=CommitmentResponse, status_code=status.HTTP_201_CREATED)
async def create_commitment(
    payload: CommitmentCreateRequest, service: WorkService = Depends(work_service)
) -> CommitmentResponse:
    return await service.create_commitment(payload)


@commitments_router.get("", response_model=CommitmentListResponse)
async def list_commitments(
    workspace_id: UUID,
    status: CommitmentStatus | None = None,
    priority: WorkPriority | None = None,
    due_before: WorkTimestamp | None = None,
    due_after: WorkTimestamp | None = None,
    owner_id: UUID | None = None,
    committed_to: CommittedTo | None = None,
    task_id: UUID | None = None,
    source_type: WorkSource | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    service: WorkService = Depends(work_service),
) -> CommitmentListResponse:
    return await service.list_commitments(
        workspace_id,
        status=status,
        priority=priority,
        due_before=due_before,
        due_after=due_after,
        owner_id=owner_id,
        committed_to=committed_to,
        task_id=task_id,
        source_type=source_type,
        limit=limit,
        offset=offset,
    )


@commitments_router.get("/{commitment_id}", response_model=CommitmentResponse)
async def get_commitment(
    commitment_id: UUID, workspace_id: UUID, service: WorkService = Depends(work_service)
) -> CommitmentResponse:
    return await service.get_commitment(workspace_id, commitment_id)


@commitments_router.patch("/{commitment_id}", response_model=CommitmentResponse)
async def update_commitment(
    commitment_id: UUID,
    workspace_id: UUID,
    payload: CommitmentUpdateRequest,
    service: WorkService = Depends(work_service),
) -> CommitmentResponse:
    return await service.update_commitment(workspace_id, commitment_id, payload)


@commitments_router.delete("/{commitment_id}", status_code=status.HTTP_204_NO_CONTENT)
async def archive_commitment(
    commitment_id: UUID,
    workspace_id: UUID,
    expected_version: int = Query(ge=1),
    service: WorkService = Depends(work_service),
) -> Response:
    await service.archive_commitment(workspace_id, commitment_id, expected_version)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@commitments_router.get("/{commitment_id}/tasks", response_model=TaskListResponse)
async def list_linked_tasks(
    commitment_id: UUID,
    workspace_id: UUID,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    service: WorkService = Depends(work_service),
) -> TaskListResponse:
    return await service.list_tasks(
        workspace_id, commitment_id=commitment_id, limit=limit, offset=offset
    )


@commitments_router.post("/{commitment_id}/tasks", response_model=TaskResponse)
async def link_task(
    commitment_id: UUID,
    workspace_id: UUID,
    payload: CommitmentTaskLinkRequest,
    service: WorkService = Depends(work_service),
) -> TaskResponse:
    return await service.link_task(workspace_id, commitment_id, payload)


@commitments_router.delete(
    "/{commitment_id}/tasks/{task_id}", status_code=status.HTTP_204_NO_CONTENT
)
async def unlink_task(
    commitment_id: UUID,
    task_id: UUID,
    workspace_id: UUID,
    expected_version: int = Query(ge=1),
    expected_task_version: int = Query(ge=1),
    service: WorkService = Depends(work_service),
) -> Response:
    await service.unlink_task(
        workspace_id, commitment_id, task_id, expected_version, expected_task_version
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
