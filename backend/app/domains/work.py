from datetime import datetime
from enum import StrEnum


class TaskStatus(StrEnum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class CommitmentStatus(StrEnum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    FULFILLED = "fulfilled"
    CANCELLED = "cancelled"


class WorkPriority(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    URGENT = "urgent"


class WorkSource(StrEnum):
    USER_INPUT = "user_input"
    CONVERSATION = "conversation"


class WorkError(Exception):
    def __init__(self, message: str, *, status_code: int = 400, code: str = "invalid_work"):
        super().__init__(message)
        self.status_code = status_code
        self.code = code


def validate_task_transition(current: str, target: TaskStatus) -> None:
    if current in {TaskStatus.COMPLETED, TaskStatus.CANCELLED} and current != target:
        raise WorkError(
            "A terminal task cannot change status.",
            status_code=409,
            code="invalid_task_transition",
        )


def validate_commitment_transition(current: str, target: CommitmentStatus) -> None:
    if current in {CommitmentStatus.FULFILLED, CommitmentStatus.CANCELLED} and current != target:
        raise WorkError(
            "A terminal commitment cannot change status.",
            status_code=409,
            code="invalid_commitment_transition",
        )


def validate_work_dates(due_at: datetime | None, scheduled_at: datetime | None = None) -> None:
    for value in (due_at, scheduled_at):
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise WorkError("Work dates must include a timezone.", code="invalid_work_dates")


def validate_due_range(due_before: datetime | None, due_after: datetime | None) -> None:
    validate_work_dates(due_before)
    validate_work_dates(due_after)
    if due_before is not None and due_after is not None and due_after > due_before:
        raise WorkError("The due-date range is reversed.", code="invalid_work_dates")


def is_overdue(status: str, due_at: datetime | None, now: datetime) -> bool:
    return status in {"pending", "in_progress"} and due_at is not None and due_at < now
