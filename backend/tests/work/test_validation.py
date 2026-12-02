from datetime import UTC, datetime, timedelta
from itertools import product
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.domains.work import (
    CommitmentStatus,
    TaskStatus,
    WorkError,
    is_overdue,
    validate_commitment_transition,
    validate_due_range,
    validate_task_transition,
    validate_work_dates,
)
from app.schemas.work import (
    CommitmentCreateRequest,
    CommitmentTaskLinkRequest,
    CommitmentUpdateRequest,
    TaskCreateRequest,
    TaskUpdateRequest,
)


@pytest.mark.parametrize("schema", [TaskCreateRequest, CommitmentCreateRequest])
@pytest.mark.parametrize(
    "values",
    [
        {"title": ""},
        {"title": " \t\n "},
        {"title": "x" * 256},
        {"title": None},
        {"description": "x" * 4001},
        {"priority": "important"},
        {"priority": None},
        {"status": "pending"},
        {"organization_id": str(uuid4())},
        {"created_by": str(uuid4())},
        {"source_type": "conversation"},
        {"source_reference": "untrusted"},
        {"can_edit": True},
        {"version_number": 5},
        {"due_at": "2026-11-01T12:00:00"},
        {"due_at": "2026-11-01"},
        {"due_at": 1793534400},
        {"due_at": "1793534400"},
    ],
)
def test_creation_rejects_invalid_or_authority_fields(schema, values) -> None:
    with pytest.raises(ValidationError):
        schema.model_validate({"workspace_id": uuid4(), "title": "Valid", **values})


@pytest.mark.parametrize("schema", [TaskUpdateRequest, CommitmentUpdateRequest])
@pytest.mark.parametrize(
    "values",
    [
        {},
        {"title": None},
        {"priority": None},
        {"status": None},
        {"status": "overdue"},
        {"title": " \n "},
        {"description": "x" * 4001},
        {"expected_version": 0, "title": "x"},
        {"expected_version": True, "title": "x"},
        {"expected_version": "1", "title": "x"},
        {"due_at": "2026-11-01T12:00:00"},
        {"workspace_id": str(uuid4())},
        {"organization_id": str(uuid4())},
        {"source_message_id": str(uuid4())},
        {"source_type": "user_input"},
        {"source_reference": None},
        {"deleted_at": None},
        {"created_by": str(uuid4())},
        {"version_number": 2},
        {"can_change_status": True},
    ],
)
def test_updates_reject_empty_invalid_or_immutable_fields(schema, values) -> None:
    with pytest.raises(ValidationError):
        schema.model_validate({"expected_version": 1, **values})


def test_optional_values_clear_and_nonnullable_owner_is_enforced() -> None:
    task = TaskUpdateRequest(
        expected_version=1, description=None, assigned_to=None, due_at=None, scheduled_at=None
    )
    assert task.model_fields_set == {
        "expected_version",
        "description",
        "assigned_to",
        "due_at",
        "scheduled_at",
    }
    commitment = CommitmentUpdateRequest(
        expected_version=1, description=None, committed_to=None, due_at=None
    )
    assert commitment.committed_to is None
    for schema, values in (
        (CommitmentCreateRequest, {"workspace_id": uuid4(), "title": "x", "owner_id": None}),
        (CommitmentUpdateRequest, {"expected_version": 1, "owner_id": None}),
        (
            CommitmentCreateRequest,
            {"workspace_id": uuid4(), "title": "x", "committed_to": "x" * 241},
        ),
        (
            TaskCreateRequest,
            {"workspace_id": uuid4(), "title": "x", "scheduled_at": "2026-11-01T12:00"},
        ),
    ):
        with pytest.raises(ValidationError):
            schema.model_validate(values)


def test_trimmed_titles_defaults_and_timezone_offsets() -> None:
    task = TaskCreateRequest(
        workspace_id=uuid4(), title=" \tPlan\n ", due_at="2020-01-01T12:00:00+05:30"
    )
    assert task.title == "Plan"
    assert task.priority == "medium"
    assert task.due_at.utcoffset() == timedelta(hours=5, minutes=30)
    commitment = CommitmentCreateRequest(workspace_id=uuid4(), title="Obligation")
    assert commitment.owner_id is None and commitment.due_at is None
    with pytest.raises(ValidationError):
        CommitmentTaskLinkRequest(task_id=uuid4(), expected_version=1, expected_task_version=0)


@pytest.mark.parametrize("current,target", list(product(TaskStatus, TaskStatus)))
def test_task_transition_matrix(current: TaskStatus, target: TaskStatus) -> None:
    if current in {TaskStatus.COMPLETED, TaskStatus.CANCELLED} and current != target:
        with pytest.raises(WorkError) as error:
            validate_task_transition(current, target)
        assert error.value.status_code == 409 and error.value.code == "invalid_task_transition"
    else:
        validate_task_transition(current, target)


@pytest.mark.parametrize("current,target", list(product(CommitmentStatus, CommitmentStatus)))
def test_commitment_transition_matrix(current: CommitmentStatus, target: CommitmentStatus) -> None:
    if current in {CommitmentStatus.FULFILLED, CommitmentStatus.CANCELLED} and current != target:
        with pytest.raises(WorkError) as error:
            validate_commitment_transition(current, target)
        assert (
            error.value.status_code == 409 and error.value.code == "invalid_commitment_transition"
        )
    else:
        validate_commitment_transition(current, target)


def test_work_dates_allow_past_and_optional_values_without_inference() -> None:
    now = datetime.now(UTC)
    past = now - timedelta(days=30)
    validate_work_dates(None)
    validate_work_dates(None, past)
    validate_work_dates(past, past)
    validate_work_dates(past, past - timedelta(hours=1))
    validate_work_dates(past, now + timedelta(days=1))
    naive = datetime(2026, 11, 1)
    for due, scheduled in ((naive, None), (past, naive), (None, naive)):
        with pytest.raises(WorkError) as error:
            validate_work_dates(due, scheduled)
        assert error.value.status_code == 400 and error.value.code == "invalid_work_dates"
    assert is_overdue("pending", past, now)
    assert is_overdue("in_progress", past, now)
    for status in ("completed", "cancelled", "fulfilled"):
        assert not is_overdue(status, past, now)
    assert not is_overdue("pending", None, now)
    assert not is_overdue("pending", now, now)


def test_due_query_range_still_requires_timezone_and_order() -> None:
    before = datetime(2026, 11, 1, tzinfo=UTC)
    after = before - timedelta(days=1)
    validate_due_range(before, after)
    validate_due_range(before, before)
    validate_due_range(None, after)
    validate_due_range(before, None)
    naive = datetime(2026, 11, 1)
    for due_before, due_after in ((after, before), (naive, None), (None, naive)):
        with pytest.raises(WorkError) as error:
            validate_due_range(due_before, due_after)
        assert error.value.status_code == 400 and error.value.code == "invalid_work_dates"
