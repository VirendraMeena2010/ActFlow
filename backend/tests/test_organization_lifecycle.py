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

from app.api.deps import get_current_user, require_organization_membership
from app.api.routes.organizations import router
from app.api.routes.workspaces import router as workspace_router
from app.db import get_db_session
from app.db.models import OrganizationMembership, User, WorkspaceMembership
from app.db.models.invitation import OrganizationInvitation
from app.schemas.organization import AddMemberRequest, UpdateMemberRoleRequest
from app.services.organization import (
    accept_invitation,
    add_member,
    cancel_invitation,
    create_invitation,
    create_organization,
    create_workspace,
    delete_organization,
    get_organization_access,
    list_workspaces,
    remove_member,
    transfer_admin,
    update_member_role,
)
from tests.test_workspace_membership_service import scalar, scenario


def organization_result(data, actor=None):
    result = MagicMock()
    result.one_or_none.return_value = (data[1], actor or data[2])
    return result


def rows(values):
    result = MagicMock()
    result.scalars.return_value.all.return_value = values
    return result


def identity(user_id):
    return User(
        id=user_id,
        email="employee@example.com",
        display_name="Employee",
        status="active",
        deleted_at=None,
        token_version=0,
    )


def admin_queries(data, *tail):
    data[0].execute = AsyncMock(side_effect=[scalar(data[1]), organization_result(data), *tail])


def test_organization_creation_has_one_admin_and_no_employee_assignment():
    data = scenario()
    session, _, actor, _, _, _ = data
    session.execute = AsyncMock(
        side_effect=[scalar(identity(actor.user_id)), scalar(None), scalar(None)]
    )
    organization = asyncio.run(
        create_organization(
            session,
            name="Organization",
            slug="organization",
            timezone="UTC",
            admin_id=actor.user_id,
        )
    )
    records = session.add_all.call_args.args[0]
    members = [record for record in records if isinstance(record, OrganizationMembership)]
    assert len(members) == 1 and members[0].role == "admin"
    assert members[0].organization_id == organization.id and members[0].user_id == actor.user_id
    assert not any(isinstance(record, WorkspaceMembership) for record in records)
    events = [call.args[0] for call in session.add.call_args_list]
    assert any(
        event.event_type == "membership.admin_assigned" and event.target_id for event in events
    )
    assert all("owner" not in event.event_type for event in events)
    session.commit.assert_awaited_once()


def test_employee_login_identity_cannot_create_an_admin_organization():
    data = scenario()
    data[0].execute = AsyncMock(side_effect=[scalar(identity(data[3].user_id)), scalar(uuid4())])
    with pytest.raises(HTTPException) as error:
        asyncio.run(
            create_organization(
                data[0],
                name="Organization",
                slug="organization",
                timezone="UTC",
                admin_id=data[3].user_id,
            )
        )
    assert error.value.status_code == 409
    data[0].add_all.assert_not_called()
    query = str(data[0].execute.call_args.args[0].compile(dialect=postgresql.dialect()))
    assert "status" not in query.split("WHERE")[1]
    assert "deleted_at" not in query.split("WHERE")[1]


def test_admin_login_identity_cannot_be_added_as_employee_in_another_organization():
    data = scenario()
    admin_queries(data, scalar(identity(data[3].user_id)), scalar(uuid4()))
    with pytest.raises(HTTPException) as error:
        asyncio.run(
            add_member(
                data[0],
                organization_id=data[1].id,
                user_id=data[3].user_id,
                role="member",
                actor=data[2],
            )
        )
    assert error.value.status_code == 409
    data[0].commit.assert_not_awaited()
    data[0].add.assert_not_called()


@pytest.mark.parametrize("old_status", ["removed", "inactive"])
def test_rejoin_reuses_membership_but_revokes_stale_assignment(old_status):
    data = scenario("active")
    employee, assignment = data[3], data[-1]
    employee.status, employee.deleted_at = (
        old_status,
        datetime.now(UTC) if old_status == "removed" else None,
    )
    employee.can_create_workspaces = True
    old_id = employee.id
    admin_queries(
        data, scalar(identity(employee.user_id)), scalar(None), scalar(employee), scalar(assignment)
    )
    membership = asyncio.run(
        add_member(
            data[0],
            organization_id=data[1].id,
            user_id=employee.user_id,
            role="member",
            actor=data[2],
        )
    )
    assert membership is employee and membership.id == old_id
    assert membership.status == "active" and membership.deleted_at is None
    assert not membership.can_create_workspaces
    assert assignment.status == "removed" and assignment.deleted_at is not None
    assert not any(
        isinstance(call.args[0], WorkspaceMembership) for call in data[0].add.call_args_list
    )
    assert any(
        call.args[0].event_type == "workspace_membership.removed"
        for call in data[0].add.call_args_list
    )


def test_active_membership_cannot_be_added_twice():
    data = scenario()
    admin_queries(data, scalar(identity(data[3].user_id)), scalar(None), scalar(data[3]))
    with pytest.raises(HTTPException) as error:
        asyncio.run(
            add_member(
                data[0],
                organization_id=data[1].id,
                user_id=data[3].user_id,
                role="member",
                actor=data[2],
            )
        )
    assert error.value.status_code == 409
    data[0].commit.assert_not_awaited()


@pytest.mark.parametrize(
    "method", ["add", "remove", "transfer", "update", "invite", "cancel", "delete"]
)
@pytest.mark.parametrize("role", ["member", "owner"])
def test_non_admin_cannot_mutate_organization_through_services(method, role):
    data = scenario()
    data[2].role = role
    session, organization, actor, employee, _, _ = data
    operations = {
        "add": lambda: add_member(
            session,
            organization_id=organization.id,
            user_id=employee.user_id,
            role="member",
            actor=actor,
        ),
        "remove": lambda: remove_member(
            session, organization_id=organization.id, target_user_id=employee.user_id, actor=actor
        ),
        "transfer": lambda: transfer_admin(
            session, organization_id=organization.id, target_user_id=employee.user_id, actor=actor
        ),
        "update": lambda: update_member_role(
            session,
            organization_id=organization.id,
            target_user_id=employee.user_id,
            role="member",
            actor=actor,
        ),
        "invite": lambda: create_invitation(
            session,
            organization_id=organization.id,
            invited_email="person@example.com",
            invited_role="member",
            actor=actor,
        ),
        "cancel": lambda: cancel_invitation(
            session, organization_id=organization.id, invitation_id=uuid4(), actor=actor
        ),
        "delete": lambda: delete_organization(session, organization.id, actor=actor),
    }
    with pytest.raises(HTTPException) as error:
        asyncio.run(operations[method]())
    assert error.value.status_code == 403
    session.execute.assert_not_awaited()
    session.commit.assert_not_awaited()


def test_employee_role_cannot_be_promoted_to_admin():
    data = scenario()
    admin_queries(data, scalar(data[3]))
    with pytest.raises(HTTPException) as error:
        asyncio.run(
            update_member_role(
                data[0],
                organization_id=data[1].id,
                target_user_id=data[3].user_id,
                role="admin",
                actor=data[2],
            )
        )
    assert error.value.status_code == 409 and data[3].role == "member"
    data[0].commit.assert_not_awaited()


@pytest.mark.parametrize(
    "change",
    [
        {"role": "member"},
        {"role": None, "status_value": "inactive"},
        {"role": None, "can_create_workspaces": False},
    ],
)
def test_admin_cannot_be_demoted_or_deactivated_as_employee(change):
    data = scenario()
    admin_queries(data, scalar(data[2]))
    with pytest.raises(HTTPException) as error:
        asyncio.run(
            update_member_role(
                data[0],
                organization_id=data[1].id,
                target_user_id=data[2].user_id,
                actor=data[2],
                **change,
            )
        )
    assert error.value.status_code == 409
    assert data[2].role == "admin" and data[2].status == "active"


def test_employee_deactivation_revokes_workspace_and_creation_permission_in_one_commit():
    data = scenario("active")
    data[3].can_create_workspaces = True
    admin_queries(data, scalar(data[3]), scalar(data[-1]))
    target = asyncio.run(
        update_member_role(
            data[0],
            organization_id=data[1].id,
            target_user_id=data[3].user_id,
            role=None,
            status_value="inactive",
            actor=data[2],
        )
    )
    assert target.status == "inactive" and not target.can_create_workspaces
    assert data[-1].status == "removed" and data[-1].deleted_at is not None
    data[0].commit.assert_awaited_once()
    events = [call.args[0].event_type for call in data[0].add.call_args_list]
    assert events == ["workspace_membership.removed", "membership.permissions_changed"]


def test_employee_reactivation_does_not_restore_old_workspace_or_permission():
    data = scenario("active")
    data[3].status, data[3].can_create_workspaces = "inactive", True
    admin_queries(
        data, scalar(data[3]), scalar(identity(data[3].user_id)), scalar(None), scalar(data[-1])
    )
    target = asyncio.run(
        update_member_role(
            data[0],
            organization_id=data[1].id,
            target_user_id=data[3].user_id,
            role=None,
            status_value="active",
            actor=data[2],
        )
    )
    assert target.status == "active" and not target.can_create_workspaces
    assert data[-1].status == "removed"


def test_removal_revokes_assignment_and_keeps_both_history_rows():
    data = scenario("active")
    admin_queries(data, scalar(data[3]), scalar(data[-1]))
    target = asyncio.run(
        remove_member(
            data[0], organization_id=data[1].id, target_user_id=data[3].user_id, actor=data[2]
        )
    )
    assert target.status == "removed" and target.deleted_at is not None
    assert data[-1].status == "removed" and data[-1].deleted_at is not None
    data[0].delete.assert_not_called()
    data[0].commit.assert_awaited_once()


def test_removal_failure_rolls_back_membership_assignment_and_audit_transaction():
    data = scenario("active")
    admin_queries(data, scalar(data[3]), scalar(data[-1]))
    data[0].commit.side_effect = IntegrityError("synthetic", {}, Exception("not disclosed"))
    with pytest.raises(HTTPException) as error:
        asyncio.run(
            remove_member(
                data[0], organization_id=data[1].id, target_user_id=data[3].user_id, actor=data[2]
            )
        )
    assert error.value.status_code == 409 and "not disclosed" not in error.value.detail
    data[0].rollback.assert_awaited_once()
    data[0].refresh.assert_not_awaited()


def test_transfer_rejects_employee_identity_without_changing_current_admin():
    data = scenario("active")
    admin_queries(data, scalar(identity(data[3].user_id)), scalar(uuid4()))
    with pytest.raises(HTTPException) as error:
        asyncio.run(
            transfer_admin(
                data[0], organization_id=data[1].id, target_user_id=data[3].user_id, actor=data[2]
            )
        )
    assert error.value.status_code == 409
    assert data[2].role == "admin" and data[2].status == "active"
    assert data[-1].status == "active"
    data[0].flush.assert_not_awaited()


def test_transfer_to_separate_identity_keeps_retiring_admin_role_and_frees_unique_slot_first():
    data = scenario()
    target_user = identity(uuid4())
    admin_queries(data, scalar(target_user), scalar(None), scalar(None))
    snapshots = []

    async def flush():
        snapshots.append(
            (
                data[2].status,
                any(
                    isinstance(call.args[0], OrganizationMembership)
                    for call in data[0].add.call_args_list
                ),
            )
        )

    data[0].flush = AsyncMock(side_effect=flush)
    previous, successor = asyncio.run(
        transfer_admin(
            data[0], organization_id=data[1].id, target_user_id=target_user.id, actor=data[2]
        )
    )
    assert (
        previous.role == "admin"
        and previous.status == "removed"
        and previous.deleted_at is not None
    )
    assert (
        successor.role == "admin"
        and successor.status == "active"
        and successor.user_id == target_user.id
    )
    assert snapshots == [("removed", False), ("removed", True)]
    assert not any(
        isinstance(call.args[0], WorkspaceMembership) for call in data[0].add.call_args_list
    )
    data[0].commit.assert_awaited_once()


@pytest.mark.parametrize("permission", [False, True])
def test_employee_workspace_creation_requires_explicit_permission_and_never_assigns(permission):
    data = scenario("active")
    data[2].role, data[2].can_create_workspaces = "member", permission
    data[-1].user_id = data[2].user_id
    data[0].execute = AsyncMock(return_value=organization_result(data))
    operation = create_workspace(
        data[0],
        organization_id=data[1].id,
        workspace_type="general",
        name="New workspace",
        timezone="UTC",
        created_by=data[2].user_id,
    )
    if not permission:
        with pytest.raises(HTTPException) as error:
            asyncio.run(operation)
        assert error.value.status_code == 403
        data[0].add.assert_not_called()
        return
    created = asyncio.run(operation)
    assert created.created_by == data[2].user_id
    assert data[-1].status == "active" and data[-1].workspace_id != created.id
    assert not any(
        isinstance(call.args[0], WorkspaceMembership) for call in data[0].add.call_args_list
    )
    assert data[0].add.call_args.args[0].details["creator_assigned"] is False


def test_employee_workspace_listing_is_filtered_by_explicit_assignment():
    data = scenario()
    data[2].role = "member"
    data[0].execute = AsyncMock(side_effect=[organization_result(data), rows([data[4]])])
    assert asyncio.run(list_workspaces(data[0], data[1].id, user_id=data[2].user_id)) == [data[4]]
    sql = str(data[0].execute.call_args.args[0].compile(dialect=postgresql.dialect()))
    assert (
        "workspace_memberships.user_id" in sql and "workspace_memberships.deleted_at IS NULL" in sql
    )
    assert "workspace_memberships.status" in sql and "workspaces.organization_id" in sql


@pytest.mark.parametrize(
    "role,assigned", [("admin", None), ("member", None), ("member", "assigned")]
)
def test_effective_access_keeps_admin_org_only_and_unassigned_employee_explicit(role, assigned):
    data = scenario()
    data[2].role, data[2].can_create_workspaces = role, False
    results = [organization_result(data)]
    if role == "member":
        results.append(scalar(data[4].id if assigned else None))
    data[0].execute = AsyncMock(side_effect=results)
    access = asyncio.run(get_organization_access(data[0], data[1].id, data[2].user_id))
    assert access["environment"] == ("admin" if role == "admin" else "employee")
    assert access["workspace_id"] == (str(data[4].id) if assigned else None)
    assert access["can_create_workspaces"] is (role == "admin")
    assert data[0].execute.await_count == (1 if role == "admin" else 2)


def test_invitation_acceptance_reuses_removed_employee_but_requires_fresh_workspace_assignment():
    data = scenario("active")
    employee, assignment, user = data[3], data[-1], identity(data[3].user_id)
    employee.status, employee.deleted_at = "removed", datetime.now(UTC)
    invitation = OrganizationInvitation(
        id=uuid4(),
        organization_id=data[1].id,
        invited_email=user.email,
        invited_role="member",
        invited_user_id=user.id,
        status="pending",
        expires_at=datetime.now(UTC) + timedelta(days=1),
    )
    data[0].execute = AsyncMock(
        side_effect=[
            scalar(invitation),
            scalar(data[1]),
            scalar(user),
            scalar(None),
            scalar(invitation),
            scalar(employee),
            scalar(assignment),
        ]
    )
    accepted = asyncio.run(
        accept_invitation(data[0], token="synthetic-token-only", current_user=user)
    )
    assert accepted.status == "accepted" and accepted.accepted_by_user_id == user.id
    assert employee.status == "active" and employee.deleted_at is None
    assert assignment.status == "removed"
    assert not any(
        isinstance(call.args[0], WorkspaceMembership) for call in data[0].add.call_args_list
    )


def test_invitation_bound_to_registered_identity_cannot_be_used_by_email_replacement():
    data = scenario()
    user = identity(data[3].user_id)
    invitation = OrganizationInvitation(
        id=uuid4(),
        organization_id=data[1].id,
        invited_email=user.email,
        invited_user_id=uuid4(),
        invited_role="member",
        status="pending",
    )
    data[0].execute = AsyncMock(return_value=scalar(invitation))
    with pytest.raises(HTTPException) as error:
        asyncio.run(accept_invitation(data[0], token="synthetic-token-only", current_user=user))
    assert error.value.status_code == 403
    assert data[0].execute.await_count == 1
    data[0].commit.assert_not_awaited()


def test_organization_soft_delete_revokes_access_without_destroying_audit_or_identities():
    data = scenario("active")
    invitation = OrganizationInvitation(id=uuid4(), status="pending")
    admin_queries(data, rows([data[2], data[3]]), scalar(data[-1]), rows([invitation]))
    asyncio.run(delete_organization(data[0], data[1].id, actor=data[2]))
    assert data[1].status == "inactive" and data[1].deleted_at is not None
    assert data[2].role == "admin" and data[2].status == "inactive"
    assert data[3].role == "member" and data[3].status == "inactive"
    assert data[-1].status == "removed" and invitation.status == "canceled"
    assert data[0].add.call_args.args[0].event_type == "organization.deleted"
    data[0].delete.assert_not_called()
    data[0].commit.assert_awaited_once()


@pytest.mark.parametrize(
    "payload", [{"user_id": "invalid"}, {"user_id": str(uuid4()), "role": "admin"}]
)
def test_member_input_does_not_allow_admin_assignment_or_invalid_uuid(payload):
    with pytest.raises(ValidationError):
        AddMemberRequest.model_validate(payload)


@pytest.mark.parametrize(
    "payload", [{}, {"can_create_workspaces": "true"}, {"status": "removed"}, {"status": None}]
)
def test_membership_patch_is_typed_and_cannot_mass_assign(payload):
    with pytest.raises(ValidationError):
        UpdateMemberRoleRequest.model_validate(payload)


def test_employee_admin_api_denial_and_authorized_workspace_creation_without_database():
    data = scenario()
    data[2].role, data[2].can_create_workspaces = "member", True
    data[0].execute = AsyncMock(return_value=organization_result(data))
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    app.include_router(workspace_router, prefix="/api/v1")
    app.dependency_overrides[get_current_user] = lambda: identity(data[2].user_id)
    app.dependency_overrides[require_organization_membership] = lambda: data[2]

    async def session():
        yield data[0]

    app.dependency_overrides[get_db_session] = session
    with TestClient(app) as client:
        organization = f"/api/v1/organizations/{data[1].id}"
        assert client.get(organization + "/members").status_code == 403
        assert client.get(organization + "/audit-events").status_code == 403
        assert client.delete(organization).status_code == 403
        response = client.post(organization + "/workspaces", json={"name": "New workspace"})
        assert response.status_code == 201 and response.json()["workspace_type"] == "general"
    assert not any(
        isinstance(call.args[0], WorkspaceMembership) for call in data[0].add.call_args_list
    )
