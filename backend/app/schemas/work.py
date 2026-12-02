from datetime import datetime
from typing import Annotated, Self
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

from app.domains.work import CommitmentStatus, TaskStatus, WorkPriority, WorkSource

WorkTitle = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
WorkDescription = Annotated[str, StringConstraints(max_length=4000)]
CommittedTo = Annotated[str, StringConstraints(strip_whitespace=True, max_length=240)]


def require_iso_timestamp(value: object) -> object:
    if isinstance(value, datetime):
        return value
    if not isinstance(value, str) or "t" not in value.lower():
        raise ValueError("a timezone-aware ISO timestamp is required")
    return value


WorkTimestamp = Annotated[AwareDatetime, BeforeValidator(require_iso_timestamp)]


class WorkCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workspace_id: UUID
    title: WorkTitle
    description: WorkDescription | None = None
    priority: WorkPriority = WorkPriority.MEDIUM
    due_at: WorkTimestamp | None = None
    source_message_id: UUID | None = None


class TaskCreateRequest(WorkCreateRequest):
    assigned_to: UUID | None = None
    scheduled_at: WorkTimestamp | None = None


class CommitmentCreateRequest(WorkCreateRequest):
    owner_id: UUID | None = None
    committed_to: CommittedTo | None = None

    @model_validator(mode="after")
    def validate_owner(self) -> Self:
        if "owner_id" in self.model_fields_set and self.owner_id is None:
            raise ValueError("owner_id cannot be null")
        return self


class WorkUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1, strict=True)
    title: WorkTitle | None = None
    description: WorkDescription | None = None
    priority: WorkPriority | None = None
    due_at: WorkTimestamp | None = None

    @model_validator(mode="after")
    def validate_changes(self) -> Self:
        changes = self.model_fields_set - {"expected_version"}
        if not changes:
            raise ValueError("at least one supported work change is required")
        for name in changes & {"title", "priority", "status", "owner_id"}:
            if getattr(self, name) is None:
                raise ValueError(f"{name} cannot be null")
        return self


class TaskUpdateRequest(WorkUpdateRequest):
    assigned_to: UUID | None = None
    scheduled_at: WorkTimestamp | None = None
    status: TaskStatus | None = None


class CommitmentUpdateRequest(WorkUpdateRequest):
    owner_id: UUID | None = None
    committed_to: CommittedTo | None = None
    status: CommitmentStatus | None = None


class CommitmentTaskLinkRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task_id: UUID
    expected_version: int = Field(ge=1, strict=True)
    expected_task_version: int = Field(ge=1, strict=True)


class WorkResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    workspace_id: UUID
    created_by: UUID
    title: str
    description: str | None
    priority: WorkPriority
    due_at: datetime | None
    source_type: WorkSource
    source_reference: str | None
    created_at: datetime
    updated_at: datetime
    version_number: int
    can_edit: bool
    can_change_status: bool
    is_overdue: bool


class TaskResponse(WorkResponse):
    status: TaskStatus
    assigned_to: UUID | None
    scheduled_at: datetime | None
    completed_at: datetime | None
    commitment_id: UUID | None


class CommitmentResponse(WorkResponse):
    status: CommitmentStatus
    owner_id: UUID
    committed_to: str | None
    fulfilled_at: datetime | None


class TaskListResponse(BaseModel):
    items: list[TaskResponse]
    total: int
    limit: int
    offset: int


class CommitmentListResponse(BaseModel):
    items: list[CommitmentResponse]
    total: int
    limit: int
    offset: int


class DailyTaskOverview(TaskListResponse):
    active_total: int
    overdue_total: int
    completed_total: int


class DailyCommitmentOverview(CommitmentListResponse):
    active_total: int
    overdue_total: int
    fulfilled_total: int
