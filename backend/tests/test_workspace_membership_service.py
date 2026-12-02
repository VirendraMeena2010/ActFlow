from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_organization_membership
from app.api.routes.workspaces import router
from app.db import get_db_session
from app.db.models import Organization, OrganizationMembership, User, Workspace, WorkspaceMembership
from app.db.models.audit_event import AuditEvent
from app.schemas.organization import WorkspaceMembershipAssignRequest
from app.services.workspace_membership import (
    assign_workspace_membership,
    list_user_workspace_memberships,
    reassign_workspace_membership,
    remove_workspace_membership,
)


def scalar(value):
    result = MagicMock()
    result.scalar_one_or_none.return_value = value
    return result


def scenario(existing_status=None):
    organization = Organization(
        id=uuid4(), name="Organization", slug="organization", status="active"
    )
    actor = OrganizationMembership(
        id=uuid4(),
        organization_id=organization.id,
        user_id=uuid4(),
        role="admin",
        status="active",
        deleted_at=None,
    )
    employee = OrganizationMembership(
        id=uuid4(),
        organization_id=organization.id,
        user_id=uuid4(),
        role="member",
        status="active",
        deleted_at=None,
    )
    workspace = Workspace(
        id=uuid4(),
        organization_id=organization.id,
        workspace_type="general",
        status="active",
        deleted_at=None,
    )
    existing = None
    if existing_status:
        existing = WorkspaceMembership(
            id=uuid4(),
            organization_id=organization.id,
            workspace_id=uuid4(),
            user_id=employee.user_id,
            role="member",
            status=existing_status,
            assigned_at=datetime.now(UTC) - timedelta(days=2),
            assigned_by=actor.user_id,
            deleted_at=datetime.now(UTC) if existing_status == "removed" else None,
        )
    session = MagicMock(spec=AsyncSession)
    organization_result = MagicMock()
    organization_result.one_or_none.return_value = (organization, actor)
    session.execute = AsyncMock(
        side_effect=[organization_result, scalar(workspace), scalar(employee), scalar(existing)]
    )

    async def flush():
        for call in session.add.call_args_list:
            record = call.args[0]
            if record.id is None:
                record.id = uuid4()

    session.flush = AsyncMock(side_effect=flush)
    session.commit = AsyncMock()
    session.rollback = AsyncMock()
    session.refresh = AsyncMock()
    return session, organization, actor, employee, workspace, existing


def assign(data, **changes):
    session, organization, actor, employee, workspace, _ = data
    arguments = dict(
        organization_id=organization.id,
        workspace_id=workspace.id,
        user_id=employee.user_id,
        role="member",
        actor=actor,
    )
    arguments.update(changes)
    return asyncio.run(assign_workspace_membership(session, **arguments))


def test_assignment_is_explicit_and_audited_before_commit():
    data = scenario()
    membership = assign(data)
    session, organization, actor, employee, workspace, _ = data
    assert membership.organization_id == organization.id
    assert membership.user_id == employee.user_id
    assert membership.workspace_id == workspace.id
    assert membership.status == "active" and membership.deleted_at is None
    assert membership.assigned_by == actor.user_id
    assert membership.assigned_at.tzinfo is not None
    event = next(
        call.args[0] for call in session.add.call_args_list if isinstance(call.args[0], AuditEvent)
    )
    assert event.event_type == "workspace_membership.assigned"
    assert event.target_id == str(membership.id)
    assert event.details["user_id"] == str(employee.user_id)
    assert event.details["assigned_at"] == membership.assigned_at.isoformat()
    assert [call[0] for call in session.method_calls].index("add") < [
        call[0] for call in session.method_calls
    ].index("commit")
    session.commit.assert_awaited_once()


@pytest.mark.parametrize("previous_status", ["removed", "inactive"])
def test_assignment_reuses_inactive_row_and_preserves_audit_identity(previous_status):
    data = scenario(previous_status)
    existing = data[-1]
    old_id, old_workspace, old_time = existing.id, existing.workspace_id, existing.assigned_at
    membership = assign(data)
    assert membership is existing and membership.id == old_id
    assert membership.workspace_id == data[4].id and membership.status == "active"
    assert membership.deleted_at is None and membership.assigned_at > old_time
    assert not any(
        isinstance(call.args[0], WorkspaceMembership) for call in data[0].add.call_args_list
    )
    event = data[0].add.call_args.args[0]
    assert event.event_type == "workspace_membership.reactivated"
    assert event.details["previous_workspace_id"] == str(old_workspace)
    assert event.details["previous_status"] == previous_status
    assert event.details["previous_assigned_at"] == old_time.isoformat()


def test_active_assignment_requires_explicit_reassignment():
    data = scenario("active")
    with pytest.raises(HTTPException) as error:
        assign(data)
    assert error.value.status_code == 409
    data[0].commit.assert_not_awaited()


@pytest.mark.parametrize("role", ["member", "owner", "unknown"])
def test_non_admin_cannot_assign_even_with_an_actor_object(role):
    data = scenario()
    data[2].role = role
    with pytest.raises(HTTPException) as error:
        assign(data)
    assert error.value.status_code == 403
    data[0].execute.assert_not_awaited()


@pytest.mark.parametrize("state", ["inactive", "removed", "deleted"])
def test_invalid_admin_lifecycle_cannot_assign(state):
    data = scenario()
    if state == "deleted":
        data[2].deleted_at = datetime.now(UTC)
    else:
        data[2].status = state
    with pytest.raises(HTTPException) as error:
        assign(data)
    assert error.value.status_code == 403
    data[0].execute.assert_not_awaited()


def test_cross_organization_actor_cannot_assign():
    data = scenario()
    with pytest.raises(HTTPException) as error:
        assign(data, organization_id=uuid4())
    assert error.value.status_code == 403
    data[0].execute.assert_not_awaited()


def test_stale_admin_is_reauthorized_before_writes():
    data = scenario()
    result = MagicMock()
    result.one_or_none.return_value = None
    data[0].execute = AsyncMock(return_value=result)
    with pytest.raises(HTTPException) as error:
        assign(data)
    assert error.value.status_code == 403
    data[0].add.assert_not_called()


def test_admin_identity_cannot_receive_assignment():
    data = scenario()
    data[3].role = "admin"
    with pytest.raises(HTTPException) as error:
        assign(data)
    assert error.value.status_code == 400
    assert "Admin cannot be assigned" in error.value.detail
    data[0].add.assert_not_called()


@pytest.mark.parametrize("role", ["admin", "owner", "unknown"])
def test_invalid_workspace_role_is_rejected(role):
    data = scenario()
    with pytest.raises(HTTPException) as error:
        assign(data, role=role)
    assert error.value.status_code == 400
    data[0].add.assert_not_called()


def test_missing_or_cross_organization_workspace_cannot_receive_assignment():
    data = scenario()
    organization_result = MagicMock()
    organization_result.one_or_none.return_value = (data[1], data[2])
    data[0].execute = AsyncMock(side_effect=[organization_result, scalar(None)])
    with pytest.raises(HTTPException) as error:
        assign(data)
    assert error.value.status_code == 404
    data[0].add.assert_not_called()


def test_assignment_conflict_rolls_back_state_and_audit():
    data = scenario()
    data[0].commit.side_effect = IntegrityError("synthetic", {}, Exception("not exposed"))
    with pytest.raises(HTTPException) as error:
        assign(data)
    assert error.value.status_code == 409
    assert "not exposed" not in error.value.detail
    data[0].rollback.assert_awaited_once()
    data[0].refresh.assert_not_awaited()


def test_reassignment_updates_same_row_with_locked_organization_user_lookup():
    data = scenario("active")
    session, organization, actor, employee, workspace, existing = data
    old_id, old_workspace = existing.id, existing.workspace_id
    membership = asyncio.run(
        reassign_workspace_membership(
            session,
            organization_id=organization.id,
            workspace_id=workspace.id,
            user_id=employee.user_id,
            actor=actor,
        )
    )
    assert membership.id == old_id and membership.workspace_id == workspace.id
    query = str(session.execute.call_args.args[0].compile(dialect=postgresql.dialect()))
    assert "FOR UPDATE" in query
    assert "organization_id" in query.split("WHERE")[1]
    assert "status" not in query.split("WHERE")[1]
    event = session.add.call_args.args[0]
    assert event.details["from_workspace_id"] == str(old_workspace)
    assert event.details["to_workspace_id"] == str(workspace.id)


def test_reassigning_removed_membership_does_not_implicitly_reactivate():
    data = scenario("removed")
    with pytest.raises(HTTPException) as error:
        asyncio.run(
            reassign_workspace_membership(
                data[0],
                organization_id=data[1].id,
                workspace_id=data[4].id,
                user_id=data[3].user_id,
                actor=data[2],
            )
        )
    assert error.value.status_code == 404
    data[0].commit.assert_not_awaited()


def test_membership_removal_retains_row_and_history_in_archived_workspace():
    data = scenario("active")
    session, organization, actor, employee, workspace, existing = data
    workspace.status = "archived"
    existing.workspace_id = workspace.id
    organization_result = MagicMock()
    organization_result.one_or_none.return_value = (organization, actor)
    session.execute = AsyncMock(
        side_effect=[organization_result, scalar(workspace), scalar(existing), scalar(existing)]
    )
    membership = asyncio.run(
        remove_workspace_membership(
            session,
            organization_id=organization.id,
            workspace_id=workspace.id,
            user_id=employee.user_id,
            actor=actor,
        )
    )
    assert membership is existing and membership.status == "removed"
    assert membership.deleted_at.tzinfo is not None
    session.delete.assert_not_called()
    assert session.add.call_args.args[0].details["reason"] == "explicit_removal"


def test_employee_cannot_list_another_employees_assignment():
    data = scenario()
    data[2].role = "member"
    result = MagicMock()
    result.one_or_none.return_value = (data[1], data[2])
    data[0].execute = AsyncMock(return_value=result)
    with pytest.raises(HTTPException) as error:
        asyncio.run(
            list_user_workspace_memberships(
                data[0],
                organization_id=data[1].id,
                user_id=data[3].user_id,
                actor=data[2],
            )
        )
    assert error.value.status_code == 403
    assert data[0].execute.await_count == 1


@pytest.mark.parametrize(
    "payload", [{"user_id": "invalid"}, {"user_id": str(uuid4()), "assigned_by": str(uuid4())}]
)
def test_assignment_schema_rejects_invalid_ids_and_authority_fields(payload):
    with pytest.raises(ValidationError):
        WorkspaceMembershipAssignRequest.model_validate(payload)


def test_assignment_api_validation_and_employee_denial_without_database():
    data = scenario()
    data[2].role = "member"
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    app.dependency_overrides[get_current_user] = lambda: User(id=data[2].user_id, token_version=0)
    app.dependency_overrides[require_organization_membership] = lambda: data[2]

    async def session():
        yield data[0]

    app.dependency_overrides[get_db_session] = session
    with TestClient(app) as client:
        path = f"/api/v1/organizations/{data[1].id}/workspaces/{data[4].id}/members"
        assert client.post(path, json={"user_id": "invalid"}).status_code == 422
        response = client.post(path, json={"user_id": str(data[3].user_id)})
        assert response.status_code == 403
    data[0].commit.assert_not_awaited()
