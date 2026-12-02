import asyncio
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from sqlalchemy.dialects import postgresql
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Commitment, Task, Workspace
from app.domains.work import WorkError
from app.services.work import WorkService


@pytest.mark.parametrize("result", [None, "different-user"])
def test_responsible_user_must_be_an_eligible_employee_in_the_same_workspace(result):
    workspace = Workspace(id=uuid4(), organization_id=uuid4())
    requested = uuid4()
    session = MagicMock(spec=AsyncSession)
    session.scalar = AsyncMock(return_value=uuid4() if result else None)
    service = WorkService(session, uuid4())
    with pytest.raises(WorkError) as error:
        asyncio.run(service._responsible_user(workspace, requested))
    assert error.value.code == "work_reference_not_found"
    query = str(session.scalar.call_args.args[0].compile(dialect=postgresql.dialect()))
    for predicate in (
        "workspace_memberships.workspace_id",
        "workspace_memberships.organization_id",
        "workspace_memberships.status",
        "workspace_memberships.deleted_at IS NULL",
        "organization_memberships.role",
        "users.deleted_at IS NULL",
        "FOR SHARE",
    ):
        assert predicate in query


def test_eligible_employee_assignment_and_explicit_null_assignment():
    requested = uuid4()
    session = MagicMock(spec=AsyncSession)
    session.scalar = AsyncMock(return_value=requested)
    service = WorkService(session, uuid4())
    workspace = Workspace(id=uuid4(), organization_id=uuid4())
    asyncio.run(service._responsible_user(workspace, requested))
    asyncio.run(service._responsible_user(workspace, None))
    assert session.scalar.await_count == 1


@pytest.mark.parametrize("legacy_role", ["owner", "admin", "member"])
def test_legacy_role_labels_never_grant_employee_work_management(legacy_role):
    service = WorkService(MagicMock(spec=AsyncSession), uuid4())
    service._role = legacy_role
    other = Task(id=uuid4(), created_by=uuid4(), assigned_to=None)
    assert not service._can_edit(other)
    assert not service._can_change_status(other)
    own = Task(id=uuid4(), created_by=service.user_id)
    assert service._can_edit(own)


def test_commitment_responsibility_remains_distinct_from_management_authority():
    service = WorkService(MagicMock(spec=AsyncSession), uuid4())
    commitment = Commitment(id=uuid4(), created_by=uuid4(), owner_id=service.user_id)
    assert service._can_change_status(commitment)
    assert not service._can_edit(commitment)


def test_work_provenance_requires_owned_conversation_and_completed_own_message():
    session = MagicMock(spec=AsyncSession)
    session.scalar = AsyncMock(return_value=None)
    service = WorkService(session, uuid4())
    workspace = Workspace(id=uuid4(), organization_id=uuid4())
    with pytest.raises(WorkError) as error:
        asyncio.run(service._source(workspace, uuid4()))
    assert error.value.code == "work_source_not_found"
    query = str(session.scalar.call_args.args[0].compile(dialect=postgresql.dialect()))
    for predicate in (
        "conversations.created_by",
        "conversations.workspace_id",
        "messages.sender_id",
        "messages.status",
        "messages.deleted_at IS NULL",
    ):
        assert predicate in query
