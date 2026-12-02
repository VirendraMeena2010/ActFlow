"""Phase 1 focused tests — safe to run without PostgreSQL.

Tests schema validation, model constraint definitions, and service logic
with mocked sessions. Tests requiring real database connections are skipped
per environment restrictions.
"""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.db.models.membership import MembershipRole, OrganizationMembership
from app.db.models.workspace_membership import (
    WorkspaceMembership,
    WorkspaceMembershipRole,
    WorkspaceMembershipStatus,
)
from app.schemas.organization import (
    InvitationCreateRequest,
    UpdateMemberRoleRequest,
    WorkspaceMembershipAssignRequest,
)

# ---------------------------------------------------------------------------
# Schema validation tests (no database required)
# ---------------------------------------------------------------------------


def test_update_member_role_request_allows_admin_and_member() -> None:
    """Only 'admin' and 'member' roles are allowed; 'owner' is rejected."""
    UpdateMemberRoleRequest(role="admin")
    UpdateMemberRoleRequest(role="member")
    with pytest.raises(ValidationError):
        UpdateMemberRoleRequest(role="owner")


def test_invitation_create_request_allows_member_only() -> None:
    """Invitations can only be for 'member' role, not 'admin'."""
    InvitationCreateRequest(email="test@example.com", role="member")
    with pytest.raises(ValidationError):
        InvitationCreateRequest(email="test@example.com", role="admin")
    with pytest.raises(ValidationError):
        InvitationCreateRequest(email="test@example.com", role="owner")


def test_workspace_membership_assign_request_allows_member_only() -> None:
    """Workspace membership assignment only allows 'member' role."""
    WorkspaceMembershipAssignRequest(user_id=str(uuid4()), role="member")
    with pytest.raises(ValidationError):
        WorkspaceMembershipAssignRequest(user_id=str(uuid4()), role="admin")
    with pytest.raises(ValidationError):
        WorkspaceMembershipAssignRequest(user_id=str(uuid4()), role="owner")


# ---------------------------------------------------------------------------
# Model constraint inspection tests (no database required)
# ---------------------------------------------------------------------------


def test_membership_role_enum_only_admin_and_member() -> None:
    """OrganizationMembership role enum must not contain 'owner'."""
    assert MembershipRole.ADMIN == "admin"
    assert MembershipRole.MEMBER == "member"
    assert not hasattr(MembershipRole, "OWNER")


def test_workspace_membership_role_enum_only_member() -> None:
    """WorkspaceMembership role enum must only contain 'member'."""
    assert WorkspaceMembershipRole.MEMBER == "member"
    assert not hasattr(WorkspaceMembershipRole, "OWNER")
    assert not hasattr(WorkspaceMembershipRole, "ADMIN")


def test_workspace_membership_status_enum() -> None:
    """WorkspaceMembership status enum values."""
    assert WorkspaceMembershipStatus.ACTIVE == "active"
    assert WorkspaceMembershipStatus.INACTIVE == "inactive"
    assert WorkspaceMembershipStatus.REMOVED == "removed"


def test_workspace_membership_has_unique_org_user_constraint() -> None:
    """WorkspaceMembership table must have UNIQUE(organization_id, user_id)."""
    table = WorkspaceMembership.__table__
    constraints = table.constraints  # type: ignore[attr-defined]
    assert constraints is not None
    constraint_names = [c.name for c in constraints if c.name is not None]
    assert any("uq_workspace_membership_org_user" in name for name in constraint_names), (
        "Missing UNIQUE(organization_id, user_id) constraint on workspace_memberships"
    )


def test_workspace_membership_has_composite_foreign_key() -> None:
    """WorkspaceMembership must have composite FK to workspaces(id, organization_id)."""
    table = WorkspaceMembership.__table__
    constraints = table.constraints  # type: ignore[attr-defined]
    assert constraints is not None
    fk_constraints = [c for c in constraints if c.__class__.__name__ == "ForeignKeyConstraint"]
    composite_fk = None
    for fk in fk_constraints:
        cols = [c.name for c in fk.columns if c.name is not None]
        if "workspace_id" in cols and "organization_id" in cols:
            composite_fk = fk
            break
    assert composite_fk is not None, (
        "Missing composite FK (workspace_id, organization_id) on workspace_memberships"
    )


def test_organization_membership_has_unique_org_user_constraint() -> None:
    """OrganizationMembership table must have UNIQUE(organization_id, user_id)."""
    table = OrganizationMembership.__table__
    constraints = table.constraints  # type: ignore[attr-defined]
    assert constraints is not None
    constraint_names = [c.name for c in constraints if c.name is not None]
    assert any("uq_org_membership_org_user" in name for name in constraint_names), (
        "Missing UNIQUE(organization_id, user_id) constraint on organization_memberships"
    )


# ---------------------------------------------------------------------------
# Service logic tests with mocked session (no real database)
# ---------------------------------------------------------------------------


def test_assign_workspace_membership_rejects_admin_user() -> None:
    """Admin cannot be assigned to an employee workspace."""
    from fastapi import HTTPException

    from app.services.workspace_membership import assign_workspace_membership
    from tests.test_workspace_membership_service import scenario

    session, organization, actor, target_member, workspace, _ = scenario()
    target_member.role = "admin"
    with pytest.raises(HTTPException) as exc_info:
        asyncio.run(
            assign_workspace_membership(
                session,
                organization_id=organization.id,
                workspace_id=workspace.id,
                user_id=target_member.user_id,
                role="member",
                actor=actor,
            )
        )
    assert exc_info.value.status_code == 400
    assert "cannot be assigned to an employee workspace" in exc_info.value.detail


def test_assign_workspace_membership_rejects_non_member_role() -> None:
    """Only 'member' role can be assigned to workspace membership."""
    from fastapi import HTTPException

    from app.services.workspace_membership import assign_workspace_membership
    from tests.test_workspace_membership_service import scenario

    session, organization, actor, target_member, workspace, _ = scenario()
    with pytest.raises(HTTPException) as exc_info:
        asyncio.run(
            assign_workspace_membership(
                session,
                organization_id=organization.id,
                workspace_id=workspace.id,
                user_id=target_member.user_id,
                role="admin",  # not allowed for workspace membership
                actor=actor,
            )
        )
    assert exc_info.value.status_code == 400
    assert "invalid workspace role" in exc_info.value.detail
    session.execute.assert_not_awaited()


# ---------------------------------------------------------------------------
# Access control tests with mocked session
# ---------------------------------------------------------------------------


def test_get_authorized_workspace_requires_workspace_membership() -> None:
    """Employee workspace access requires WorkspaceMembership, not just org membership."""
    from app.services.access import get_authorized_workspace

    session = AsyncMock()
    workspace_id = uuid4()
    user_id = uuid4()
    from app.db.models import Organization, Workspace

    organization = Organization(
        id=uuid4(), name="Organization", slug="organization", status="active"
    )
    employee = OrganizationMembership(
        id=uuid4(), organization_id=organization.id, user_id=user_id, role="member", status="active"
    )

    # Mock workspace exists
    ws_mock = Workspace(id=workspace_id, organization_id=organization.id, status="active")

    result_mock = MagicMock()
    result_mock.scalar_one_or_none = MagicMock(return_value=ws_mock)

    # Mock no WorkspaceMembership found
    empty_result = MagicMock()
    empty_result.scalar_one_or_none = MagicMock(return_value=None)

    organization_result = MagicMock()
    organization_result.one_or_none.return_value = (organization, employee)
    session.execute = AsyncMock(side_effect=[result_mock, organization_result, empty_result])

    from fastapi import HTTPException

    with pytest.raises(HTTPException) as exc_info:
        asyncio.run(get_authorized_workspace(session, workspace_id, user_id))
    assert exc_info.value.status_code == 403


def test_get_authorized_workspace_for_admin_requires_admin_role() -> None:
    """Admin Portal workspace access requires OrganizationMembership role='admin'."""
    from app.services.access import get_authorized_workspace_for_admin

    session = AsyncMock()
    workspace_id = uuid4()
    user_id = uuid4()
    from app.db.models import Organization, Workspace

    organization = Organization(
        id=uuid4(), name="Organization", slug="organization", status="active"
    )
    employee = OrganizationMembership(
        id=uuid4(), organization_id=organization.id, user_id=user_id, role="member", status="active"
    )

    # Mock workspace exists
    ws_mock = Workspace(id=workspace_id, organization_id=organization.id, status="active")

    result_mock = MagicMock()
    result_mock.scalar_one_or_none = MagicMock(return_value=ws_mock)

    # Mock no Admin membership found
    empty_result = MagicMock()
    empty_result.one_or_none.return_value = (organization, employee)

    session.execute = AsyncMock(side_effect=[result_mock, empty_result])

    from fastapi import HTTPException

    with pytest.raises(HTTPException) as exc_info:
        asyncio.run(get_authorized_workspace_for_admin(session, workspace_id, user_id))
    assert exc_info.value.status_code == 403
