from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import structlog
from fastapi import HTTPException
from sqlalchemy import and_, case, delete, func, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.db.models import (
    Commitment,
    CommitmentTask,
    Conversation,
    Message,
    OrganizationMembership,
    Task,
    User,
    Workspace,
    WorkspaceMembership,
)
from app.domains.work import (
    CommitmentStatus,
    TaskStatus,
    WorkError,
    WorkPriority,
    WorkSource,
    is_overdue,
    validate_commitment_transition,
    validate_due_range,
    validate_task_transition,
    validate_work_dates,
)
from app.schemas.work import (
    CommitmentCreateRequest,
    CommitmentListResponse,
    CommitmentResponse,
    CommitmentTaskLinkRequest,
    CommitmentUpdateRequest,
    DailyCommitmentOverview,
    DailyTaskOverview,
    TaskCreateRequest,
    TaskListResponse,
    TaskResponse,
    TaskUpdateRequest,
    WorkCreateRequest,
    WorkResponse,
    WorkUpdateRequest,
)
from app.services.access import get_authorized_workspace
from app.services.audit import record_audit_event

logger = structlog.get_logger(__name__)


async def rollback_work(session: AsyncSession) -> None:
    try:
        async with asyncio.timeout(5.0):
            await session.rollback()
    except (SQLAlchemyError, TimeoutError) as exc:
        logger.error("work_rollback_failure", exception_type=type(exc).__name__)
        raise WorkError(
            "Work is temporarily unavailable. Please try again.",
            status_code=503,
            code="work_unavailable",
        ) from exc


class WorkService:
    def __init__(self, session: AsyncSession, user_id: UUID, *, commit_on_write: bool = True):
        self.session = session
        self.user_id = user_id
        self.commit_on_write = commit_on_write
        self._role = ""

    @asynccontextmanager
    async def _transaction(self, *, write: bool = False) -> AsyncIterator[None]:
        try:
            yield
            if write:
                if self.commit_on_write:
                    await self.session.commit()
                else:
                    # The owning workflow commits its state and this validated
                    # domain write together (for example, extraction approval).
                    await self.session.flush()
        except SQLAlchemyError as exc:
            await rollback_work(self.session)
            logger.error("work_database_failure", exception_type=type(exc).__name__)
            raise WorkError(
                "Work is temporarily unavailable. Please try again.",
                status_code=503,
                code="work_unavailable",
            ) from exc
        except BaseException:
            await rollback_work(self.session)
            raise

    async def _workspace(self, workspace_id: UUID, *, write: bool = False) -> Workspace:
        try:
            workspace = await get_authorized_workspace(
                self.session, workspace_id, self.user_id, lock=write
            )
        except HTTPException as exc:
            if exc.status_code in {403, 404}:
                raise WorkError(
                    "Workspace not found.", status_code=404, code="work_not_found"
                ) from exc
            raise
        statement = select(Workspace).where(
            Workspace.id == workspace.id,
            Workspace.status == "active",
            Workspace.deleted_at.is_(None),
        )
        membership_statement = (
            select(OrganizationMembership)
            .join(User, OrganizationMembership.user_id == User.id)
            .where(
                OrganizationMembership.organization_id == workspace.organization_id,
                OrganizationMembership.user_id == self.user_id,
                OrganizationMembership.status == "active",
                OrganizationMembership.deleted_at.is_(None),
                OrganizationMembership.role == "member",
                User.status == "active",
                User.deleted_at.is_(None),
            )
        )
        if write:
            statement = statement.with_for_update(read=True)
            membership_statement = membership_statement.with_for_update(
                read=True, of=(OrganizationMembership, User)
            )
        active_workspace = await self.session.scalar(
            statement.execution_options(populate_existing=True)
        )
        membership = await self.session.scalar(
            membership_statement.execution_options(populate_existing=True)
        )
        if active_workspace is None or membership is None or membership.role != "member":
            raise WorkError("Workspace not found.", status_code=404, code="work_not_found")
        self._role = membership.role
        return active_workspace

    @staticmethod
    def _visibility(
        model: type[Task] | type[Commitment], workspace: Workspace
    ) -> ColumnElement[bool]:
        return and_(
            model.organization_id == workspace.organization_id,
            model.workspace_id == workspace.id,
            model.deleted_at.is_(None),
        )

    async def _task(self, workspace: Workspace, task_id: UUID, *, write: bool = False) -> Task:
        statement = select(Task).where(Task.id == task_id, self._visibility(Task, workspace))
        if write:
            statement = statement.with_for_update()
        record = await self.session.scalar(statement.execution_options(populate_existing=True))
        if record is None:
            raise WorkError("Task not found.", status_code=404, code="work_not_found")
        return record

    async def _commitment(
        self, workspace: Workspace, commitment_id: UUID, *, write: bool = False
    ) -> Commitment:
        statement = select(Commitment).where(
            Commitment.id == commitment_id, self._visibility(Commitment, workspace)
        )
        if write:
            statement = statement.with_for_update()
        record = await self.session.scalar(statement.execution_options(populate_existing=True))
        if record is None:
            raise WorkError("Commitment not found.", status_code=404, code="work_not_found")
        return record

    def _can_edit(self, record: Task | Commitment) -> bool:
        return record.created_by == self.user_id

    def _can_change_status(self, record: Task | Commitment) -> bool:
        responsible = record.assigned_to if isinstance(record, Task) else record.owner_id
        return self._can_edit(record) or responsible == self.user_id

    def _require_management(self, record: Task | Commitment) -> None:
        if not self._can_edit(record):
            raise WorkError(
                "You cannot manage this record.", status_code=403, code="work_forbidden"
            )

    @staticmethod
    def _check_version(record: Task | Commitment, expected_version: int) -> None:
        if record.version_number != expected_version:
            raise WorkError(
                "Work has changed. Refresh before applying this change.",
                status_code=409,
                code="stale_work_version",
            )

    def _patch_values(
        self, record: Task | Commitment, payload: WorkUpdateRequest
    ) -> dict[str, Any]:
        supplied = payload.model_dump(exclude_unset=True, exclude={"expected_version"})
        if supplied.keys() - {"status"}:
            self._require_management(record)
        if "status" in supplied and not self._can_change_status(record):
            raise WorkError(
                "You cannot change this status.", status_code=403, code="work_forbidden"
            )
        self._check_version(record, payload.expected_version)
        changes = {
            name: value for name, value in supplied.items() if getattr(record, name) != value
        }
        same_status = "status" in supplied and supplied["status"] == record.status
        if not changes and not same_status:
            raise WorkError(
                "At least one actual change is required.", status_code=422, code="no_work_changes"
            )
        return changes

    async def _responsible_user(self, workspace: Workspace, user_id: UUID | None) -> None:
        if user_id is None:
            return
        responsible = await self.session.scalar(
            select(User.id)
            .join(OrganizationMembership, OrganizationMembership.user_id == User.id)
            .join(
                WorkspaceMembership,
                (WorkspaceMembership.user_id == User.id)
                & (WorkspaceMembership.organization_id == OrganizationMembership.organization_id),
            )
            .where(
                User.id == user_id,
                User.status == "active",
                User.deleted_at.is_(None),
                OrganizationMembership.organization_id == workspace.organization_id,
                OrganizationMembership.status == "active",
                OrganizationMembership.deleted_at.is_(None),
                OrganizationMembership.role == "member",
                WorkspaceMembership.workspace_id == workspace.id,
                WorkspaceMembership.organization_id == workspace.organization_id,
                WorkspaceMembership.status == "active",
                WorkspaceMembership.deleted_at.is_(None),
                WorkspaceMembership.role == "member",
            )
            .with_for_update(read=True, of=(User, OrganizationMembership, WorkspaceMembership))
        )
        if responsible != user_id:
            raise WorkError(
                "Responsible user not found.", status_code=404, code="work_reference_not_found"
            )

    async def _source(self, workspace: Workspace, message_id: UUID | None) -> tuple[str, str]:
        if message_id is None:
            return WorkSource.USER_INPUT, str(self.user_id)
        source = await self.session.scalar(
            select(Message.conversation_id)
            .join(Conversation, Message.conversation_id == Conversation.id)
            .where(
                Message.id == message_id,
                Message.organization_id == workspace.organization_id,
                Conversation.organization_id == workspace.organization_id,
                Conversation.workspace_id == workspace.id,
                Conversation.created_by == self.user_id,
                Conversation.deleted_at.is_(None),
                Message.deleted_at.is_(None),
                Message.sender_type == "user",
                Message.sender_id == self.user_id,
                Message.status == "completed",
            )
            .with_for_update(read=True, of=(Message, Conversation))
        )
        if source is None:
            raise WorkError(
                "The source must be your own completed message in this workspace.",
                status_code=404,
                code="work_source_not_found",
            )
        from app.services.conversation import get_conversation

        try:
            conversation = await get_conversation(
                self.session, source, user_id=self.user_id, lock=True
            )
        except HTTPException as exc:
            raise WorkError(
                "The source must be your own completed message in this workspace.",
                status_code=404,
                code="work_source_not_found",
            ) from exc
        if (
            conversation is None
            or conversation.workspace_id != workspace.id
            or conversation.organization_id != workspace.organization_id
        ):
            raise WorkError(
                "The source must be your own completed message in this workspace.",
                status_code=404,
                code="work_source_not_found",
            )
        return WorkSource.CONVERSATION, str(message_id)

    async def _create_values(
        self, workspace: Workspace, payload: WorkCreateRequest
    ) -> dict[str, Any]:
        source_type, source_reference = await self._source(workspace, payload.source_message_id)
        now = datetime.now(UTC)
        return {
            "organization_id": workspace.organization_id,
            "workspace_id": workspace.id,
            "created_by": self.user_id,
            "title": payload.title,
            "description": payload.description,
            "priority": payload.priority,
            "due_at": payload.due_at,
            "status": "pending",
            "source_type": source_type,
            "source_reference": source_reference,
            "version_number": 1,
            "created_at": now,
            "updated_at": now,
        }

    def _response_values(
        self, record: Task | Commitment, response: type[WorkResponse], now: datetime | None = None
    ) -> dict[str, Any]:
        values = {
            name: getattr(record, name)
            for name in response.model_fields
            if name not in {"can_edit", "can_change_status", "is_overdue", "commitment_id"}
        }
        return {
            **values,
            "can_edit": self._can_edit(record),
            "can_change_status": self._can_change_status(record),
            "is_overdue": is_overdue(record.status, record.due_at, now or datetime.now(UTC)),
        }

    def _task_response(
        self, record: Task, commitment_id: UUID | None, now: datetime | None = None
    ) -> TaskResponse:
        return TaskResponse.model_validate(
            {**self._response_values(record, TaskResponse, now), "commitment_id": commitment_id}
        )

    def _commitment_response(
        self, record: Commitment, now: datetime | None = None
    ) -> CommitmentResponse:
        return CommitmentResponse.model_validate(
            self._response_values(record, CommitmentResponse, now)
        )

    async def _audit(
        self,
        record: Task | Commitment,
        action: str,
        *,
        changed_fields: list[str] | None = None,
        related_id: UUID | None = None,
        links_removed: int | None = None,
    ) -> None:
        target = "task" if isinstance(record, Task) else "commitment"
        details: dict[str, Any] = {
            "workspace_id": str(record.workspace_id),
            "version_number": record.version_number,
            "status": record.status,
        }
        if changed_fields is not None:
            details["changed_fields"] = sorted(changed_fields)
        if related_id is not None:
            details["related_id"] = str(related_id)
        if links_removed is not None:
            details["links_removed"] = links_removed
        await record_audit_event(
            self.session,
            organization_id=record.organization_id,
            actor_user_id=self.user_id,
            event_type=f"{target}.{action}",
            target_type=target,
            target_id=record.id,
            details=details,
        )

    async def _linked_commitment(self, workspace: Workspace, task_id: UUID) -> UUID | None:
        return await self.session.scalar(
            select(CommitmentTask.commitment_id).where(
                CommitmentTask.organization_id == workspace.organization_id,
                CommitmentTask.workspace_id == workspace.id,
                CommitmentTask.task_id == task_id,
            )
        )

    @staticmethod
    def _bump(record: Task | Commitment, now: datetime) -> None:
        record.version_number += 1
        record.updated_at = now

    async def create_task(self, payload: TaskCreateRequest) -> TaskResponse:
        async with self._transaction(write=True):
            workspace = await self._workspace(payload.workspace_id, write=True)
            validate_work_dates(payload.due_at, payload.scheduled_at)
            await self._responsible_user(workspace, payload.assigned_to)
            record = Task(
                **await self._create_values(workspace, payload),
                assigned_to=payload.assigned_to,
                scheduled_at=payload.scheduled_at,
                completed_at=None,
            )
            self.session.add(record)
            await self.session.flush()
            await self._audit(record, "created")
            return self._task_response(record, None)

    async def create_commitment(self, payload: CommitmentCreateRequest) -> CommitmentResponse:
        async with self._transaction(write=True):
            workspace = await self._workspace(payload.workspace_id, write=True)
            validate_work_dates(payload.due_at)
            owner_id = payload.owner_id or self.user_id
            await self._responsible_user(workspace, owner_id)
            record = Commitment(
                **await self._create_values(workspace, payload),
                owner_id=owner_id,
                committed_to=payload.committed_to,
                fulfilled_at=None,
            )
            self.session.add(record)
            await self.session.flush()
            await self._audit(record, "created")
            return self._commitment_response(record)

    async def get_task(self, workspace_id: UUID, task_id: UUID) -> TaskResponse:
        async with self._transaction():
            workspace = await self._workspace(workspace_id)
            row = (
                await self.session.execute(
                    select(Task, CommitmentTask.commitment_id)
                    .outerjoin(CommitmentTask, CommitmentTask.task_id == Task.id)
                    .where(Task.id == task_id, self._visibility(Task, workspace))
                )
            ).one_or_none()
            if row is None:
                raise WorkError("Task not found.", status_code=404, code="work_not_found")
            return self._task_response(row[0], row[1])

    async def get_commitment(self, workspace_id: UUID, commitment_id: UUID) -> CommitmentResponse:
        async with self._transaction():
            workspace = await self._workspace(workspace_id)
            return self._commitment_response(await self._commitment(workspace, commitment_id))

    async def list_tasks(
        self,
        workspace_id: UUID,
        *,
        status: TaskStatus | None = None,
        priority: WorkPriority | None = None,
        due_before: datetime | None = None,
        due_after: datetime | None = None,
        assigned_to: UUID | None = None,
        commitment_id: UUID | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> TaskListResponse:
        async with self._transaction():
            workspace = await self._workspace(workspace_id)
            validate_due_range(due_before, due_after)
            if commitment_id is not None:
                await self._commitment(workspace, commitment_id)
            statement = (
                select(Task, CommitmentTask.commitment_id)
                .outerjoin(CommitmentTask, CommitmentTask.task_id == Task.id)
                .where(self._visibility(Task, workspace))
            )
            if status is not None:
                statement = statement.where(Task.status == status)
            if priority is not None:
                statement = statement.where(Task.priority == priority)
            if assigned_to is not None:
                statement = statement.where(Task.assigned_to == assigned_to)
            if commitment_id is not None:
                statement = statement.where(CommitmentTask.commitment_id == commitment_id)
            if due_before is not None:
                statement = statement.where(Task.due_at <= due_before)
            if due_after is not None:
                statement = statement.where(Task.due_at >= due_after)
            total = await self.session.scalar(
                select(func.count()).select_from(statement.subquery())
            )
            rows = await self.session.execute(
                statement.order_by(Task.created_at.desc(), Task.id.desc())
                .limit(limit)
                .offset(offset)
            )
            return TaskListResponse(
                items=[self._task_response(task, linked_id) for task, linked_id in rows],
                total=total or 0,
                limit=limit,
                offset=offset,
            )

    async def list_commitments(
        self,
        workspace_id: UUID,
        *,
        status: CommitmentStatus | None = None,
        priority: WorkPriority | None = None,
        due_before: datetime | None = None,
        due_after: datetime | None = None,
        owner_id: UUID | None = None,
        committed_to: str | None = None,
        task_id: UUID | None = None,
        source_type: WorkSource | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> CommitmentListResponse:
        async with self._transaction():
            workspace = await self._workspace(workspace_id)
            validate_due_range(due_before, due_after)
            if task_id is not None:
                await self._task(workspace, task_id)
            statement = select(Commitment).where(self._visibility(Commitment, workspace))
            if status is not None:
                statement = statement.where(Commitment.status == status)
            if priority is not None:
                statement = statement.where(Commitment.priority == priority)
            if owner_id is not None:
                statement = statement.where(Commitment.owner_id == owner_id)
            if committed_to is not None:
                statement = statement.where(Commitment.committed_to == committed_to)
            if source_type is not None:
                statement = statement.where(Commitment.source_type == source_type)
            if due_before is not None:
                statement = statement.where(Commitment.due_at <= due_before)
            if due_after is not None:
                statement = statement.where(Commitment.due_at >= due_after)
            if task_id is not None:
                statement = statement.where(
                    select(CommitmentTask.id)
                    .where(
                        CommitmentTask.commitment_id == Commitment.id,
                        CommitmentTask.task_id == task_id,
                        CommitmentTask.organization_id == workspace.organization_id,
                        CommitmentTask.workspace_id == workspace.id,
                    )
                    .exists()
                )
            total = await self.session.scalar(
                select(func.count()).select_from(statement.subquery())
            )
            records = await self.session.scalars(
                statement.order_by(Commitment.created_at.desc(), Commitment.id.desc())
                .limit(limit)
                .offset(offset)
            )
            return CommitmentListResponse(
                items=[self._commitment_response(record) for record in records],
                total=total or 0,
                limit=limit,
                offset=offset,
            )

    async def daily_overview(
        self,
        workspace_id: UUID,
        start_at: datetime,
        end_at: datetime,
        *,
        as_of: datetime | None = None,
        limit: int = 20,
    ) -> tuple[DailyTaskOverview, DailyCommitmentOverview]:
        """Select live work for a half-open operational day, not a historical snapshot."""
        now = as_of or datetime.now(UTC)
        validate_work_dates(start_at, end_at)
        validate_work_dates(now)
        if start_at >= end_at or not 1 <= limit <= 50:
            raise WorkError("Invalid daily work bounds or limit.")
        async with self._transaction():
            workspace = await self._workspace(workspace_id)
            task_active = Task.status.in_([TaskStatus.PENDING, TaskStatus.IN_PROGRESS])
            task_completed = and_(
                Task.status == TaskStatus.COMPLETED,
                Task.completed_at >= start_at,
                Task.completed_at < end_at,
            )
            task_overdue = and_(task_active, Task.due_at.is_not(None), Task.due_at < now)
            task_day = or_(
                Task.due_at < end_at,
                and_(Task.scheduled_at >= start_at, Task.scheduled_at < end_at),
                and_(Task.due_at.is_(None), Task.scheduled_at.is_(None)),
            )
            # Window counts and the bounded rows share one PostgreSQL statement snapshot.
            task_rows = (
                await self.session.execute(
                    select(
                        Task,
                        CommitmentTask.commitment_id,
                        func.count().over(),
                        func.count().filter(task_active).over(),
                        func.count().filter(task_overdue).over(),
                        func.count().filter(task_completed).over(),
                    )
                    .outerjoin(
                        CommitmentTask,
                        and_(
                            CommitmentTask.task_id == Task.id,
                            CommitmentTask.organization_id == workspace.organization_id,
                            CommitmentTask.workspace_id == workspace.id,
                        ),
                    )
                    .where(
                        self._visibility(Task, workspace),
                        Task.created_at < end_at,
                        or_(and_(task_active, task_day), task_completed),
                    )
                    .order_by(
                        task_overdue.desc(),
                        task_active.desc(),
                        case(
                            {"urgent": 3, "high": 2, "medium": 1, "low": 0},
                            value=Task.priority,
                            else_=-1,
                        ).desc(),
                        func.coalesce(Task.scheduled_at, Task.due_at).asc().nulls_last(),
                        Task.id,
                    )
                    .limit(limit)
                )
            ).all()
            task_counts = task_rows[0][2:] if task_rows else (0, 0, 0, 0)
            tasks = DailyTaskOverview(
                items=[self._task_response(row[0], row[1], now) for row in task_rows],
                total=task_counts[0],
                active_total=task_counts[1],
                overdue_total=task_counts[2],
                completed_total=task_counts[3],
                limit=limit,
                offset=0,
            )
            commitment_active = Commitment.status.in_(
                [CommitmentStatus.PENDING, CommitmentStatus.IN_PROGRESS]
            )
            commitment_fulfilled = and_(
                Commitment.status == CommitmentStatus.FULFILLED,
                Commitment.fulfilled_at >= start_at,
                Commitment.fulfilled_at < end_at,
            )
            commitment_overdue = and_(
                commitment_active, Commitment.due_at.is_not(None), Commitment.due_at < now
            )
            commitment_day = or_(Commitment.due_at < end_at, Commitment.due_at.is_(None))
            commitment_rows = (
                await self.session.execute(
                    select(
                        Commitment,
                        func.count().over(),
                        func.count().filter(commitment_active).over(),
                        func.count().filter(commitment_overdue).over(),
                        func.count().filter(commitment_fulfilled).over(),
                    )
                    .where(
                        self._visibility(Commitment, workspace),
                        Commitment.created_at < end_at,
                        or_(and_(commitment_active, commitment_day), commitment_fulfilled),
                    )
                    .order_by(
                        commitment_overdue.desc(),
                        commitment_active.desc(),
                        case(
                            {"urgent": 3, "high": 2, "medium": 1, "low": 0},
                            value=Commitment.priority,
                            else_=-1,
                        ).desc(),
                        Commitment.due_at.asc().nulls_last(),
                        Commitment.id,
                    )
                    .limit(limit)
                )
            ).all()
            commitment_counts = commitment_rows[0][1:] if commitment_rows else (0, 0, 0, 0)
            commitments = DailyCommitmentOverview(
                items=[self._commitment_response(row[0], now) for row in commitment_rows],
                total=commitment_counts[0],
                active_total=commitment_counts[1],
                overdue_total=commitment_counts[2],
                fulfilled_total=commitment_counts[3],
                limit=limit,
                offset=0,
            )
            return tasks, commitments

    async def update_task(
        self, workspace_id: UUID, task_id: UUID, payload: TaskUpdateRequest
    ) -> TaskResponse:
        async with self._transaction(write=True):
            workspace = await self._workspace(workspace_id, write=True)
            record = await self._task(workspace, task_id, write=True)
            changes = self._patch_values(record, payload)
            if not changes:
                return self._task_response(
                    record, await self._linked_commitment(workspace, task_id)
                )
            if payload.status is not None:
                validate_task_transition(record.status, payload.status)
            validate_work_dates(
                changes.get("due_at", record.due_at),
                changes.get("scheduled_at", record.scheduled_at),
            )
            await self._responsible_user(workspace, changes.get("assigned_to", record.assigned_to))
            for name, value in changes.items():
                setattr(record, name, value)
            now = datetime.now(UTC)
            if "status" in changes:
                record.completed_at = now if record.status == TaskStatus.COMPLETED else None
            self._bump(record, now)
            await self._audit(record, "updated", changed_fields=list(changes))
            await self.session.flush()
            return self._task_response(record, await self._linked_commitment(workspace, task_id))

    async def update_commitment(
        self, workspace_id: UUID, commitment_id: UUID, payload: CommitmentUpdateRequest
    ) -> CommitmentResponse:
        async with self._transaction(write=True):
            workspace = await self._workspace(workspace_id, write=True)
            record = await self._commitment(workspace, commitment_id, write=True)
            changes = self._patch_values(record, payload)
            if not changes:
                return self._commitment_response(record)
            if payload.status is not None:
                validate_commitment_transition(record.status, payload.status)
            validate_work_dates(changes.get("due_at", record.due_at))
            await self._responsible_user(workspace, changes.get("owner_id", record.owner_id))
            for name, value in changes.items():
                setattr(record, name, value)
            now = datetime.now(UTC)
            if "status" in changes:
                record.fulfilled_at = now if record.status == CommitmentStatus.FULFILLED else None
            self._bump(record, now)
            await self._audit(record, "updated", changed_fields=list(changes))
            await self.session.flush()
            return self._commitment_response(record)

    async def link_task(
        self, workspace_id: UUID, commitment_id: UUID, payload: CommitmentTaskLinkRequest
    ) -> TaskResponse:
        async with self._transaction(write=True):
            workspace = await self._workspace(workspace_id, write=True)
            # Every relationship mutation locks the commitment before its tasks.
            commitment = await self._commitment(workspace, commitment_id, write=True)
            task = await self._task(workspace, payload.task_id, write=True)
            self._require_management(commitment)
            self._require_management(task)
            self._check_version(commitment, payload.expected_version)
            self._check_version(task, payload.expected_task_version)
            if await self._linked_commitment(workspace, task.id) is not None:
                raise WorkError(
                    "The task is already linked. Explicitly unlink it before linking again.",
                    status_code=409,
                    code="work_link_conflict",
                )
            self.session.add(
                CommitmentTask(
                    organization_id=workspace.organization_id,
                    workspace_id=workspace.id,
                    commitment_id=commitment.id,
                    task_id=task.id,
                )
            )
            now = datetime.now(UTC)
            self._bump(commitment, now)
            self._bump(task, now)
            await self._audit(commitment, "linked", related_id=task.id)
            await self._audit(task, "linked", related_id=commitment.id)
            await self.session.flush()
            return self._task_response(task, commitment.id)

    async def unlink_task(
        self,
        workspace_id: UUID,
        commitment_id: UUID,
        task_id: UUID,
        expected_version: int,
        expected_task_version: int,
    ) -> None:
        async with self._transaction(write=True):
            workspace = await self._workspace(workspace_id, write=True)
            commitment = await self._commitment(workspace, commitment_id, write=True)
            task = await self._task(workspace, task_id, write=True)
            self._require_management(commitment)
            self._require_management(task)
            self._check_version(commitment, expected_version)
            self._check_version(task, expected_task_version)
            if await self._linked_commitment(workspace, task_id) != commitment.id:
                raise WorkError(
                    "This link does not exist.", status_code=409, code="work_link_conflict"
                )
            await self.session.execute(
                delete(CommitmentTask).where(
                    CommitmentTask.organization_id == workspace.organization_id,
                    CommitmentTask.workspace_id == workspace.id,
                    CommitmentTask.commitment_id == commitment.id,
                    CommitmentTask.task_id == task.id,
                )
            )
            now = datetime.now(UTC)
            self._bump(commitment, now)
            self._bump(task, now)
            await self._audit(commitment, "unlinked", related_id=task.id)
            await self._audit(task, "unlinked", related_id=commitment.id)

    async def archive_task(self, workspace_id: UUID, task_id: UUID, expected_version: int) -> None:
        async with self._transaction(write=True):
            workspace = await self._workspace(workspace_id, write=True)
            linked_id = await self._linked_commitment(workspace, task_id)
            commitment = None
            if linked_id is not None:
                try:
                    commitment = await self._commitment(workspace, linked_id, write=True)
                except WorkError as exc:
                    if exc.status_code != 404:
                        raise
                    raise WorkError(
                        "Task relationships changed. Refresh before archiving.",
                        status_code=409,
                        code="work_link_conflict",
                    ) from exc
            task = await self._task(workspace, task_id, write=True)
            self._require_management(task)
            self._check_version(task, expected_version)
            # A concurrent link may have appeared before the task lock was acquired.
            # Fail instead of acquiring a commitment lock after a task lock.
            if await self._linked_commitment(workspace, task_id) != linked_id:
                raise WorkError(
                    "Task relationships changed. Refresh before archiving.",
                    status_code=409,
                    code="work_link_conflict",
                )
            now = datetime.now(UTC)
            if commitment is not None:
                await self.session.execute(
                    delete(CommitmentTask).where(
                        CommitmentTask.organization_id == workspace.organization_id,
                        CommitmentTask.workspace_id == workspace.id,
                        CommitmentTask.task_id == task.id,
                    )
                )
                self._bump(commitment, now)
                await self._audit(commitment, "unlinked", related_id=task.id)
            task.deleted_at = now
            self._bump(task, now)
            await self._audit(task, "archived", links_removed=int(commitment is not None))

    async def archive_commitment(
        self, workspace_id: UUID, commitment_id: UUID, expected_version: int
    ) -> None:
        async with self._transaction(write=True):
            workspace = await self._workspace(workspace_id, write=True)
            commitment = await self._commitment(workspace, commitment_id, write=True)
            self._require_management(commitment)
            self._check_version(commitment, expected_version)
            tasks = list(
                await self.session.scalars(
                    select(Task)
                    .join(CommitmentTask, CommitmentTask.task_id == Task.id)
                    .where(
                        self._visibility(Task, workspace),
                        CommitmentTask.commitment_id == commitment.id,
                        CommitmentTask.organization_id == workspace.organization_id,
                        CommitmentTask.workspace_id == workspace.id,
                    )
                    .order_by(Task.id)
                    .with_for_update(of=Task)
                    .execution_options(populate_existing=True)
                )
            )
            await self.session.execute(
                delete(CommitmentTask).where(
                    CommitmentTask.organization_id == workspace.organization_id,
                    CommitmentTask.workspace_id == workspace.id,
                    CommitmentTask.commitment_id == commitment.id,
                )
            )
            now = datetime.now(UTC)
            for task in tasks:
                self._bump(task, now)
                await self._audit(task, "unlinked", related_id=commitment.id)
            commitment.deleted_at = now
            self._bump(commitment, now)
            await self._audit(commitment, "archived", links_removed=len(tasks))
