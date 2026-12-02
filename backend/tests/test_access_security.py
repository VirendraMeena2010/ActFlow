import asyncio
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy.dialects import postgresql

from app.services.access import (
    get_authorized_organization,
    get_authorized_workspace,
    get_authorized_workspace_for_admin,
)
from tests.test_organization_lifecycle import organization_result
from tests.test_workspace_membership_service import scalar, scenario


def test_effective_organization_query_enforces_all_lifecycle_and_identity_boundaries():
    data = scenario()
    data[0].execute = AsyncMock(return_value=organization_result(data))
    organization, membership = asyncio.run(
        get_authorized_organization(data[0], data[1].id, data[2].user_id)
    )
    assert organization is data[1] and membership is data[2]
    assert data[0].execute.call_args.args[0].get_execution_options()["populate_existing"] is True
    sql = str(data[0].execute.call_args.args[0].compile(dialect=postgresql.dialect()))
    for clause in (
        "organizations.deleted_at IS NULL",
        "organization_memberships.deleted_at IS NULL",
        "users.deleted_at IS NULL",
        "users.status",
        "organizations.status",
        "NOT (EXISTS",
        "count(organization_memberships_",
        "organization_memberships.role IN",
    ):
        assert clause in sql


@pytest.mark.parametrize("invalid", ["role", "status", "deleted", "organization", "user"])
def test_stale_or_mismatched_organization_membership_is_rejected(invalid):
    data = scenario()
    if invalid == "role":
        data[2].role = "owner"
    elif invalid == "status":
        data[2].status = "inactive"
    elif invalid == "deleted":
        data[2].deleted_at = datetime.now(UTC)
    elif invalid == "organization":
        data[2].organization_id = uuid4()
    else:
        data[2].user_id = uuid4()
    requested_user = uuid4() if invalid == "user" else data[2].user_id
    data[0].execute = AsyncMock(return_value=organization_result(data))
    with pytest.raises(HTTPException) as error:
        asyncio.run(get_authorized_organization(data[0], data[1].id, requested_user))
    assert error.value.status_code == 403


def test_revoked_organization_membership_blocks_workspace_even_if_assignment_exists():
    data = scenario("active")
    empty = MagicMock()
    empty.one_or_none.return_value = None
    data[0].execute = AsyncMock(side_effect=[scalar(data[4]), empty])
    with pytest.raises(HTTPException) as error:
        asyncio.run(get_authorized_workspace(data[0], data[4].id, data[2].user_id))
    assert error.value.status_code == 403
    assert data[0].execute.await_count == 2


def test_admin_cannot_enter_employee_workspace_even_with_a_legacy_assignment():
    data = scenario("active")
    data[0].execute = AsyncMock(side_effect=[scalar(data[4]), organization_result(data)])
    with pytest.raises(HTTPException) as error:
        asyncio.run(get_authorized_workspace(data[0], data[4].id, data[2].user_id))
    assert error.value.status_code == 403
    assert data[0].execute.await_count == 2


def test_admin_workspace_management_needs_no_employee_membership():
    data = scenario()
    data[0].execute = AsyncMock(side_effect=[scalar(data[4]), organization_result(data)])
    assert (
        asyncio.run(get_authorized_workspace_for_admin(data[0], data[4].id, data[2].user_id))
        is data[4]
    )
    assert data[0].execute.await_count == 2


def test_employee_assignment_query_rejects_deleted_wrong_role_and_cross_tenant_rows():
    data = scenario("active")
    data[2].role = "member"
    data[-1].user_id, data[-1].workspace_id = data[2].user_id, data[4].id
    data[0].execute = AsyncMock(
        side_effect=[scalar(data[4]), organization_result(data), scalar(data[-1])]
    )
    assert asyncio.run(get_authorized_workspace(data[0], data[4].id, data[2].user_id)) is data[4]
    sql = str(data[0].execute.call_args.args[0].compile(dialect=postgresql.dialect()))
    for clause in (
        "workspace_memberships.organization_id",
        "workspace_memberships.user_id",
        "workspace_memberships.role",
        "workspace_memberships.deleted_at IS NULL",
        "workspace_memberships.status",
    ):
        assert clause in sql
