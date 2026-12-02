import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.routes import memories as memory_routes
from app.db.models import (
    MemoryRecord,
    MemoryVersion,
    Organization,
    OrganizationMembership,
    Workspace,
)
from app.memory import service as memory_module
from app.memory.service import MemoryAccess, MemoryService, content_fingerprint
from app.memory.types import MemoryError, MemoryScope
from app.schemas.memory import (
    MemoryCreateRequest,
    MemorySearchRequest,
    MemorySupersedeRequest,
    MemoryUpdateRequest,
)


@pytest.fixture
def environment(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    user_id = uuid4()
    organization = Organization(id=uuid4(), name="Company", status="active", deleted_at=None)
    workspace = Workspace(
        id=uuid4(),
        organization_id=organization.id,
        created_by=user_id,
        name="Employee workspace",
        workspace_type="general",
        timezone="UTC",
        status="active",
        deleted_at=None,
    )
    membership = OrganizationMembership(
        organization_id=organization.id,
        user_id=user_id,
        role="member",
        status="active",
        deleted_at=None,
    )
    session = AsyncMock(spec=AsyncSession)
    session.execute.return_value = Mock(all=Mock(return_value=[]))
    session.scalars.return_value = []

    async def employee_access(*args, **kwargs):
        if membership.role != "member":
            raise HTTPException(status_code=403, detail="employee access required")
        return workspace

    async def admin_access(*args, **kwargs):
        if membership.role != "admin":
            raise HTTPException(status_code=403, detail="Admin access required")
        return workspace

    async def require_admin(*args, **kwargs):
        if membership.role != "admin":
            raise HTTPException(status_code=403, detail="Admin access required")
        return membership

    async def flush_defaults():
        for call in session.add.call_args_list:
            value = call.args[0]
            if isinstance(value, MemoryRecord) and value.id is None:
                value.id = uuid4()
                value.created_at = value.updated_at = datetime.now(UTC)

    session.flush.side_effect = flush_defaults
    organization_access = AsyncMock(return_value=(organization, membership))
    employee = AsyncMock(side_effect=employee_access)
    admin = AsyncMock(side_effect=admin_access)
    required_admin = AsyncMock(side_effect=require_admin)
    monkeypatch.setattr(memory_module, "get_authorized_organization", organization_access)
    monkeypatch.setattr(memory_module, "get_authorized_workspace", employee)
    monkeypatch.setattr(memory_module, "get_authorized_workspace_for_admin", admin)
    monkeypatch.setattr(memory_module, "require_organization_admin", required_admin)
    monkeypatch.setattr(memory_module, "record_audit_event", AsyncMock())
    return SimpleNamespace(
        user_id=user_id,
        organization=organization,
        workspace=workspace,
        membership=membership,
        session=session,
        service=MemoryService(session, user_id),
        organization_access=organization_access,
        employee=employee,
        admin=admin,
        required_admin=required_admin,
    )


def memory(
    environment: SimpleNamespace, scope: str = "workspace", **values: object
) -> MemoryRecord:
    now = datetime.now(UTC)
    return MemoryRecord(
        **{
            "id": uuid4(),
            "organization_id": environment.organization.id,
            "workspace_id": environment.workspace.id if scope == "workspace" else None,
            "owner_user_id": environment.user_id if scope in {"private", "admin_private"} else None,
            "created_by": environment.user_id,
            "scope": scope,
            "memory_type": "business_knowledge",
            "content": "Current company fact",
            "content_hash": content_fingerprint("Current company fact"),
            "summary": None,
            "fact_key": None,
            "source_type": "user_input",
            "source_reference": str(environment.user_id),
            "verification_status": "user_confirmed",
            "status": "active",
            "version_number": 1,
            "valid_from": now - timedelta(days=1),
            "valid_until": None,
            "created_at": now,
            "updated_at": now,
            "deleted_at": None,
            "supersedes_id": None,
            **values,
        }
    )


def creation(
    environment: SimpleNamespace, scope: str, *, organization_only: bool = False
) -> MemoryCreateRequest:
    return MemoryCreateRequest(
        organization_id=environment.organization.id,
        workspace_id=None if organization_only else environment.workspace.id,
        scope=scope,
        memory_type="business_knowledge",
        content="Current company fact",
    )


async def invoke(
    environment: SimpleNamespace,
    operation: str,
    *,
    workspace_id: UUID | None = None,
    scope: str = "private",
):
    service, organization_id, memory_id = environment.service, environment.organization.id, uuid4()
    if operation == "create":
        return await service.create(
            MemoryCreateRequest(
                workspace_id=workspace_id,
                organization_id=organization_id,
                scope=scope,
                memory_type="business_knowledge",
                content="Fact",
            )
        )
    if operation == "list":
        return await service.list_memories(workspace_id, organization_id=organization_id)
    if operation == "detail":
        return await service.detail(workspace_id, memory_id, organization_id=organization_id)
    if operation == "update":
        return await service.update(
            workspace_id,
            memory_id,
            MemoryUpdateRequest(expected_version=1, status="excluded"),
            organization_id=organization_id,
        )
    if operation == "supersede":
        return await service.supersede(
            workspace_id,
            memory_id,
            MemorySupersedeRequest(
                expected_version=1, content="New fact", change_reason="Correction"
            ),
            organization_id=organization_id,
        )
    if operation == "delete":
        return await service.delete(workspace_id, memory_id, 1, organization_id=organization_id)
    if operation == "search":
        return await service.search(
            MemorySearchRequest(
                workspace_id=workspace_id, organization_id=organization_id, query="Fact"
            )
        )
    return await service.current_shared_versions(
        workspace_id, set(), organization_id=organization_id
    )


@pytest.mark.parametrize(
    "operation", ["create", "list", "detail", "update", "supersede", "delete", "search", "versions"]
)
def test_every_path_requires_current_organization_authorization(
    environment: SimpleNamespace, operation: str
) -> None:
    environment.organization_access.side_effect = HTTPException(status_code=403, detail="no access")
    with pytest.raises(HTTPException) as raised:
        asyncio.run(invoke(environment, operation, workspace_id=environment.workspace.id))
    assert raised.value.status_code == 403
    environment.session.scalar.assert_not_awaited()
    environment.session.execute.assert_not_awaited()
    environment.session.commit.assert_not_awaited()
    assert environment.service._access is None


@pytest.mark.parametrize(
    "operation", ["create", "list", "detail", "update", "supersede", "delete", "search", "versions"]
)
def test_employee_paths_require_workspace_membership(
    environment: SimpleNamespace, operation: str
) -> None:
    environment.employee.side_effect = HTTPException(status_code=403, detail="no workspace access")
    with pytest.raises(HTTPException) as raised:
        asyncio.run(invoke(environment, operation, workspace_id=environment.workspace.id))
    assert raised.value.status_code == 403
    environment.session.scalar.assert_not_awaited()
    environment.session.execute.assert_not_awaited()
    environment.session.commit.assert_not_awaited()


@pytest.mark.parametrize(
    "operation", ["create", "list", "detail", "update", "supersede", "delete", "search", "versions"]
)
def test_employee_cannot_use_organization_only_context(
    environment: SimpleNamespace, operation: str
) -> None:
    with pytest.raises(MemoryError) as raised:
        asyncio.run(invoke(environment, operation, scope="organization"))
    assert raised.value.status_code == 403
    environment.session.scalar.assert_not_awaited()
    environment.session.execute.assert_not_awaited()


def test_admin_workspace_management_uses_metadata_authorization_not_employee_access(
    environment: SimpleNamespace,
) -> None:
    environment.membership.role = "admin"
    record = asyncio.run(environment.service.create(creation(environment, "workspace")))
    assert record.workspace_id == environment.workspace.id
    assert record.owner_user_id is None
    environment.employee.assert_not_awaited()
    environment.admin.assert_awaited_once_with(
        environment.session, environment.workspace.id, environment.user_id, lock=True
    )
    environment.required_admin.assert_awaited_once_with(
        environment.session, environment.organization.id, environment.user_id, lock=True
    )


def test_workspace_only_legacy_path_does_not_auto_authorize_admin(
    environment: SimpleNamespace,
) -> None:
    environment.membership.role = "admin"
    payload = MemoryCreateRequest(
        workspace_id=environment.workspace.id,
        scope="workspace",
        memory_type="business_knowledge",
        content="Fact",
    )
    with pytest.raises(HTTPException) as raised:
        asyncio.run(environment.service.create(payload))
    assert raised.value.status_code == 403
    environment.admin.assert_not_awaited()


def test_admin_is_revalidated_not_trusted_from_role_metadata(environment: SimpleNamespace) -> None:
    environment.membership.role = "admin"
    environment.required_admin.side_effect = HTTPException(
        status_code=403, detail="Admin no longer active"
    )
    with pytest.raises(HTTPException):
        asyncio.run(
            environment.service.create(
                creation(environment, "admin_private", organization_only=True)
            )
        )
    environment.session.add.assert_not_called()
    environment.session.commit.assert_not_awaited()


@pytest.mark.parametrize("role", ["member", "admin"])
def test_organization_workspace_mismatch_is_rejected(
    environment: SimpleNamespace, role: str
) -> None:
    environment.membership.role = role
    environment.workspace.organization_id = uuid4()
    with pytest.raises(MemoryError) as raised:
        asyncio.run(
            environment.service.list_memories(
                environment.workspace.id, organization_id=environment.organization.id
            )
        )
    assert raised.value.status_code == 403
    environment.session.scalar.assert_not_awaited()


@pytest.mark.parametrize("scope", ["private", "organization"])
def test_employee_creation_preserves_private_and_organization_scopes(
    environment: SimpleNamespace, scope: str
) -> None:
    record = asyncio.run(environment.service.create(creation(environment, scope)))
    assert record.scope == scope
    assert record.organization_id == environment.organization.id
    assert record.workspace_id is None
    assert record.created_by == environment.user_id
    assert record.owner_user_id == (environment.user_id if scope == "private" else None)
    assert environment.service.can_edit(record)


@pytest.mark.parametrize("scope", ["workspace", "admin_private"])
def test_employee_cannot_create_admin_managed_scopes(
    environment: SimpleNamespace, scope: str
) -> None:
    with pytest.raises(MemoryError) as raised:
        asyncio.run(environment.service.create(creation(environment, scope)))
    assert raised.value.status_code == 403
    environment.session.add.assert_not_called()


@pytest.mark.parametrize("scope", ["admin_private", "organization"])
def test_admin_organization_only_creation_is_explicit(
    environment: SimpleNamespace, scope: str
) -> None:
    environment.membership.role = "admin"
    record = asyncio.run(
        environment.service.create(creation(environment, scope, organization_only=True))
    )
    assert record.scope == scope
    assert record.organization_id == environment.organization.id
    assert record.workspace_id is None
    assert record.owner_user_id == (environment.user_id if scope == "admin_private" else None)
    environment.employee.assert_not_awaited()
    environment.admin.assert_not_awaited()


def test_admin_cannot_create_or_relabel_legacy_employee_private_memory(
    environment: SimpleNamespace,
) -> None:
    environment.membership.role = "admin"
    with pytest.raises(MemoryError) as raised:
        asyncio.run(environment.service.create(creation(environment, "private")))
    assert raised.value.status_code == 403


def test_private_scope_policy_is_identity_and_organization_bound(
    environment: SimpleNamespace,
) -> None:
    employee = MemoryAccess(
        environment.organization.id, environment.user_id, "member", environment.workspace
    )
    admin = MemoryAccess(
        environment.organization.id, environment.user_id, "admin", environment.workspace
    )
    employee_private = memory(environment, "private")
    admin_private = memory(environment, "admin_private")
    assert employee.can_read(employee_private)
    assert not admin.can_read(employee_private)
    assert admin.can_read(admin_private)
    assert not employee.can_read(admin_private)
    for scope in ("private", "admin_private"):
        record = memory(environment, scope)
        access = employee if scope == "private" else admin
        record.owner_user_id = uuid4()
        assert not access.can_read(record)
        record.owner_user_id = environment.user_id
        record.organization_id = uuid4()
        assert not access.can_read(record)


@pytest.mark.parametrize(
    "scope", ["private", "admin_private", "workspace", "organization", "unknown"]
)
def test_unknown_role_never_gets_memory_access(environment: SimpleNamespace, scope: str) -> None:
    access = MemoryAccess(
        environment.organization.id, environment.user_id, "owner", environment.workspace
    )
    record = memory(environment, scope)
    assert not access.can_read(record)
    assert not access.can_edit(record)


def test_unknown_role_sql_visibility_is_fail_closed(environment: SimpleNamespace) -> None:
    access = MemoryAccess(
        environment.organization.id, environment.user_id, "owner", environment.workspace
    )
    statement = environment.service._visibility(access)
    assert str(statement.compile(dialect=postgresql.dialect())).endswith(" AND false")


def test_shared_policy_enforces_exact_workspace_and_valid_ownership_shape(
    environment: SimpleNamespace,
) -> None:
    access = MemoryAccess(
        environment.organization.id, environment.user_id, "member", environment.workspace
    )
    assert access.can_read(memory(environment))
    assert not access.can_read(memory(environment, workspace_id=uuid4()))
    assert not access.can_read(memory(environment, owner_user_id=environment.user_id))
    assert access.can_read(memory(environment, "organization"))
    assert not access.can_read(
        memory(environment, "organization", workspace_id=environment.workspace.id)
    )
    assert not access.can_read(memory(environment, "unknown"))


def test_admin_list_only_exposes_own_admin_private_and_authorized_shared_records(
    environment: SimpleNamespace,
) -> None:
    environment.membership.role = "admin"
    own = memory(environment, "admin_private")
    shared = memory(environment, "organization")
    environment.session.scalar.return_value = 2
    environment.session.scalars.return_value = [
        own,
        shared,
        memory(environment, "private"),
        memory(environment, "admin_private", owner_user_id=uuid4()),
        memory(environment),
        memory(environment, "admin_private", organization_id=uuid4()),
    ]
    records, total = asyncio.run(
        environment.service.list_memories(organization_id=environment.organization.id)
    )
    assert records == [own, shared] and total == 2
    compiled = environment.session.scalars.call_args.args[0].compile(dialect=postgresql.dialect())
    scopes = {value for value in compiled.params.values() if isinstance(value, MemoryScope)}
    assert scopes == {MemoryScope.ORGANIZATION, MemoryScope.ADMIN_PRIVATE}
    assert environment.organization.id in compiled.params.values()
    assert environment.user_id in compiled.params.values()


@pytest.mark.parametrize(
    "role,scope", [("admin", "private"), ("member", "admin_private"), ("admin", "admin_private")]
)
def test_detail_does_not_trust_record_metadata_from_a_lookup(
    environment: SimpleNamespace, role: str, scope: str
) -> None:
    environment.membership.role = role
    record = memory(environment, scope)
    if role == "admin" and scope == "admin_private":
        record.owner_user_id = uuid4()
    environment.session.scalar.return_value = record
    with pytest.raises(MemoryError) as raised:
        asyncio.run(
            environment.service.detail(
                environment.workspace.id, record.id, organization_id=environment.organization.id
            )
        )
    assert raised.value.status_code == 404
    environment.session.scalars.assert_not_awaited()


@pytest.mark.parametrize("include_private", [True, False])
def test_admin_search_is_private_isolated_current_and_deduplicated(
    environment: SimpleNamespace, include_private: bool
) -> None:
    environment.membership.role = "admin"
    own, shared = memory(environment, "admin_private"), memory(environment, "organization")
    candidates = [
        (memory(environment, "private"), 1.0, 9),
        (memory(environment, "admin_private", owner_user_id=uuid4()), 1.0, 8),
        (memory(environment, "admin_private", organization_id=uuid4()), 1.0, 7),
        (memory(environment, "organization", status="excluded"), 1.0, 7),
        (
            memory(
                environment, "organization", valid_until=datetime.now(UTC) - timedelta(seconds=1)
            ),
            1.0,
            7,
        ),
        (own, 0.9, 2),
        (shared, 0.8, 2),
        (shared, 0.7, 2),
        (memory(environment), 0.6, 2),
    ]
    environment.session.execute.return_value = Mock(all=Mock(return_value=candidates))
    records = asyncio.run(
        environment.service.search(
            MemorySearchRequest(organization_id=environment.organization.id, query="Fact"),
            include_private=include_private,
        )
    )
    assert records == ([(own, 0.9), (shared, 0.8)] if include_private else [(shared, 0.8)])


def test_employee_search_never_includes_admin_private_or_other_employee_memory(
    environment: SimpleNamespace,
) -> None:
    own, shared = memory(environment, "private"), memory(environment)
    environment.session.execute.return_value = Mock(
        all=Mock(
            return_value=[
                (memory(environment, "admin_private"), 1.0, 8),
                (memory(environment, "private", owner_user_id=uuid4()), 1.0, 8),
                (memory(environment, workspace_id=uuid4()), 1.0, 8),
                (own, 0.9, 2),
                (shared, 0.8, 2),
            ]
        )
    )
    records = asyncio.run(
        environment.service.search(
            MemorySearchRequest(workspace_id=environment.workspace.id, query="Fact")
        )
    )
    assert records == [(own, 0.9), (shared, 0.8)]


def test_shared_version_lookup_filters_scope_tenant_validity_and_requested_ids(
    environment: SimpleNamespace,
) -> None:
    record = memory(environment)
    environment.session.execute.return_value = [(record.id, 1)]
    versions = asyncio.run(
        environment.service.current_shared_versions(environment.workspace.id, {record.id})
    )
    assert versions == {record.id: 1}
    statement = environment.session.execute.call_args.args[0]
    compiled = statement.compile(dialect=postgresql.dialect())
    scopes = {value for value in compiled.params.values() if isinstance(value, MemoryScope)}
    assert scopes == {MemoryScope.WORKSPACE, MemoryScope.ORGANIZATION}
    assert environment.organization.id in compiled.params.values()
    assert "valid_until" in str(compiled) and "deleted_at IS NULL" in str(compiled)
    assert [record.id] in compiled.params.values()


@pytest.mark.parametrize("references", [{uuid4() for _ in range(501)}, {"invalid"}])
def test_shared_version_lookup_bounds_and_validates_ids(
    environment: SimpleNamespace, references: set[UUID]
) -> None:
    with pytest.raises(MemoryError):
        asyncio.run(
            environment.service.current_shared_versions(environment.workspace.id, references)
        )
    environment.organization_access.assert_not_awaited()


async def mutate(environment: SimpleNamespace, operation: str, record: MemoryRecord):
    service, workspace_id, organization_id = (
        environment.service,
        environment.workspace.id,
        environment.organization.id,
    )
    if operation == "delete":
        return await service.delete(workspace_id, record.id, 1, organization_id=organization_id)
    if operation == "supersede":
        return await service.supersede(
            workspace_id,
            record.id,
            MemorySupersedeRequest(
                expected_version=1, content="Replacement fact", change_reason="Correction"
            ),
            organization_id=organization_id,
        )
    payload = MemoryUpdateRequest(
        expected_version=1, content="Corrected fact", change_reason="Correction"
    )
    if operation in {"exclude", "restore"}:
        payload = MemoryUpdateRequest(
            expected_version=1, status="excluded" if operation == "exclude" else "active"
        )
    return await service.update(workspace_id, record.id, payload, organization_id=organization_id)


@pytest.mark.parametrize("operation", ["update", "exclude", "restore", "delete", "supersede"])
def test_employee_workspace_shared_mutations_are_forbidden_even_for_legacy_creator(
    environment: SimpleNamespace, operation: str
) -> None:
    record = memory(environment, status="excluded" if operation == "restore" else "active")
    environment.session.scalar.return_value = record
    with pytest.raises(MemoryError) as raised:
        asyncio.run(mutate(environment, operation, record))
    assert raised.value.status_code == 403
    assert record.version_number == 1
    environment.session.flush.assert_not_awaited()
    environment.session.delete.assert_not_awaited()
    environment.session.commit.assert_not_awaited()
    assert not environment.service.can_edit(record)


@pytest.mark.parametrize("operation", ["update", "exclude", "restore", "delete", "supersede"])
def test_admin_can_manage_workspace_shared_created_by_another_identity(
    environment: SimpleNamespace, operation: str
) -> None:
    environment.membership.role = "admin"
    record = memory(
        environment, created_by=uuid4(), status="excluded" if operation == "restore" else "active"
    )
    environment.session.scalar.return_value = record
    result = asyncio.run(mutate(environment, operation, record))
    environment.session.commit.assert_awaited_once()
    assert environment.service.can_edit(record)
    environment.employee.assert_not_awaited()
    if operation == "delete":
        environment.session.delete.assert_awaited_once_with(record)
    elif operation == "supersede":
        assert result.scope == "workspace" and result.workspace_id == record.workspace_id
        assert result.created_by == environment.user_id and result.supersedes_id == record.id
        assert (
            result.version_number == 1
            and record.status == "superseded"
            and record.version_number == 2
        )
    else:
        assert record.version_number == 2


@pytest.mark.parametrize("operation", ["update", "exclude", "restore", "delete", "supersede"])
def test_organization_shared_employee_creator_write_policy_is_preserved(
    environment: SimpleNamespace, operation: str
) -> None:
    record = memory(
        environment, "organization", status="excluded" if operation == "restore" else "active"
    )
    environment.session.scalar.return_value = record
    asyncio.run(mutate(environment, operation, record))
    environment.session.commit.assert_awaited_once()


@pytest.mark.parametrize("role", ["member", "admin"])
@pytest.mark.parametrize("operation", ["update", "exclude", "restore", "delete", "supersede"])
def test_organization_shared_noncreator_never_gets_an_admin_override(
    environment: SimpleNamespace, role: str, operation: str
) -> None:
    environment.membership.role = role
    record = memory(environment, "organization", created_by=uuid4())
    environment.session.scalar.return_value = record
    with pytest.raises(MemoryError) as raised:
        asyncio.run(mutate(environment, operation, record))
    assert raised.value.status_code == 403
    environment.session.commit.assert_not_awaited()


def test_can_edit_response_uses_actual_scope_authority_not_creator_alone(
    environment: SimpleNamespace,
) -> None:
    record = memory(environment)
    assert not environment.service.can_edit(record)
    asyncio.run(
        environment.service._authorize(environment.workspace.id, environment.organization.id)
    )
    assert not memory_routes.memory_response(record, environment.service).can_edit
    environment.membership.role = "admin"
    record.created_by = uuid4()
    asyncio.run(
        environment.service._authorize(environment.workspace.id, environment.organization.id)
    )
    assert memory_routes.memory_response(record, environment.service).can_edit
    assert not memory_routes.memory_response(
        memory(environment, "organization", created_by=uuid4()), environment.service
    ).can_edit


@pytest.mark.parametrize("scope", ["private", "admin_private"])
def test_private_supersession_preserves_scope_owner_org_and_snapshots(
    environment: SimpleNamespace, scope: str
) -> None:
    environment.membership.role = "admin" if scope == "admin_private" else "member"
    record = memory(environment, scope)
    environment.session.scalar.return_value = record
    workspace_id = None if scope == "admin_private" else environment.workspace.id
    result = asyncio.run(
        environment.service.supersede(
            workspace_id,
            record.id,
            MemorySupersedeRequest(
                expected_version=1, content="Replacement fact", change_reason="Correction"
            ),
            organization_id=environment.organization.id,
        )
    )
    assert result.scope == scope and result.owner_user_id == environment.user_id
    assert result.organization_id == record.organization_id and result.workspace_id is None
    assert result.supersedes_id == record.id and result.version_number == 1
    assert record.status == "superseded" and record.version_number == 2
    versions = [
        call.args[0]
        for call in environment.session.add.call_args_list
        if isinstance(call.args[0], MemoryVersion)
    ]
    assert [(version.change_type, version.version_number) for version in versions] == [
        ("superseded", 2),
        ("created", 1),
    ]
    assert versions[0].content_snapshot == "Current company fact"
    assert versions[1].content_snapshot == "Replacement fact"
    environment.session.commit.assert_awaited_once()


@pytest.mark.parametrize("operation", ["update", "supersede"])
def test_superseded_memory_cannot_be_corrected_or_reactivated(
    environment: SimpleNamespace, operation: str
) -> None:
    record = memory(environment, "private", status="superseded")
    environment.session.scalar.return_value = record
    with pytest.raises(MemoryError) as raised:
        asyncio.run(mutate(environment, operation, record))
    assert raised.value.status_code == 409
    environment.session.flush.assert_not_awaited()


def test_stale_versions_and_boolean_delete_versions_are_rejected(
    environment: SimpleNamespace,
) -> None:
    record = memory(environment, "private", version_number=2)
    environment.session.scalar.return_value = record
    for expected, status_code in [(1, 409), (True, 400)]:
        with pytest.raises(MemoryError) as raised:
            asyncio.run(environment.service.delete(environment.workspace.id, record.id, expected))
        assert raised.value.status_code == status_code
    environment.session.delete.assert_not_awaited()


@pytest.mark.parametrize("operation", ["create", "update", "restore", "supersede"])
def test_archived_admin_workspace_blocks_noncleanup_mutations(
    environment: SimpleNamespace, operation: str
) -> None:
    environment.membership.role = "admin"
    environment.workspace.status = "archived"
    record = memory(environment, status="excluded" if operation == "restore" else "active")
    environment.session.scalar.return_value = record
    with pytest.raises(MemoryError) as raised:
        if operation == "create":
            asyncio.run(environment.service.create(creation(environment, "workspace")))
        else:
            asyncio.run(mutate(environment, operation, record))
    assert raised.value.code == "archived_workspace"
    environment.session.commit.assert_not_awaited()


@pytest.mark.parametrize("operation", ["exclude", "delete"])
def test_archived_admin_workspace_keeps_authorized_cleanup(
    environment: SimpleNamespace, operation: str
) -> None:
    environment.membership.role = "admin"
    environment.workspace.status = "archived"
    record = memory(environment, created_by=uuid4())
    environment.session.scalar.return_value = record
    asyncio.run(mutate(environment, operation, record))
    environment.session.commit.assert_awaited_once()


def test_duplicate_content_conflict_is_normalized_and_rollback_is_atomic(
    environment: SimpleNamespace,
) -> None:
    environment.membership.role = "admin"
    environment.session.flush.side_effect = IntegrityError(
        None, None, Exception("duplicate content")
    )
    with pytest.raises(MemoryError) as raised:
        asyncio.run(
            environment.service.create(
                creation(environment, "admin_private", organization_only=True)
            )
        )
    assert raised.value.status_code == 409 and raised.value.code == "memory_conflict"
    environment.session.rollback.assert_awaited_once()
    environment.session.commit.assert_not_awaited()
    record = environment.session.add.call_args.args[0]
    assert record.content_hash == content_fingerprint(" current  COMPANY fact ")
    assert record.scope == "admin_private" and record.owner_user_id == environment.user_id


def test_admin_private_dedup_boundary_keeps_organizations_separate(
    environment: SimpleNamespace,
) -> None:
    environment.membership.role = "admin"
    first = asyncio.run(
        environment.service.create(creation(environment, "admin_private", organization_only=True))
    )
    environment.organization.id = uuid4()
    second = asyncio.run(
        environment.service.create(creation(environment, "admin_private", organization_only=True))
    )
    assert (
        first.content_hash == second.content_hash
        and first.organization_id != second.organization_id
    )
    assert not environment.service.can_edit(first)
    index = next(
        index
        for index in MemoryRecord.__table__.indexes
        if index.name == "uq_memory_active_content"
    )
    assert {column.name for column in index.columns} == {
        "organization_id",
        "scope",
        "workspace_id",
        "owner_user_id",
        "memory_type",
        "content_hash",
    }


@pytest.mark.parametrize("operation", ["create", "list", "search"])
def test_invalid_scope_is_rejected_even_for_unvalidated_service_input(
    environment: SimpleNamespace, operation: str
) -> None:
    with pytest.raises(MemoryError) as raised:
        if operation == "create":
            payload = MemoryCreateRequest.model_construct(
                workspace_id=environment.workspace.id,
                organization_id=environment.organization.id,
                scope="workspace_shared",
                memory_type="business_knowledge",
                content="Fact",
            )
            asyncio.run(environment.service.create(payload))
        elif operation == "list":
            asyncio.run(
                environment.service.list_memories(
                    environment.workspace.id, scope="workspace_shared"
                )
            )
        else:
            payload = MemorySearchRequest.model_construct(
                workspace_id=environment.workspace.id, scope="workspace_shared", query="Fact"
            )
            asyncio.run(environment.service.search(payload))
    assert raised.value.status_code == 400
    environment.session.add.assert_not_called()


def test_admin_metadata_cannot_be_used_as_conversation_source_authorization(
    environment: SimpleNamespace,
) -> None:
    environment.membership.role = "admin"
    payload = creation(environment, "workspace").model_copy(update={"source_message_id": uuid4()})
    with pytest.raises(MemoryError) as raised:
        asyncio.run(environment.service.create(payload))
    assert raised.value.status_code == 403
    environment.session.scalar.assert_not_awaited()


def test_employee_source_query_requires_own_completed_message_and_conversation(
    environment: SimpleNamespace,
) -> None:
    source_id = uuid4()
    environment.session.scalar.return_value = source_id
    payload = creation(environment, "private").model_copy(update={"source_message_id": source_id})
    record = asyncio.run(environment.service.create(payload))
    assert record.source_type == "conversation" and record.source_reference == str(source_id)
    compiled = environment.session.scalar.call_args.args[0].compile(dialect=postgresql.dialect())
    assert "conversations.created_by" in str(compiled)
    assert "messages.sender_id" in str(compiled) and "messages.status" in str(compiled)
    assert environment.workspace.id in compiled.params.values()
    assert environment.organization.id in compiled.params.values()


def test_memory_routes_support_org_only_admin_and_report_real_can_edit(
    environment: SimpleNamespace,
) -> None:
    environment.membership.role = "admin"
    application = FastAPI()
    application.include_router(memory_routes.router)
    application.dependency_overrides[memory_routes.memory_service] = lambda: environment.service

    async def memory_error_handler(request: Request, exception: MemoryError) -> JSONResponse:
        return JSONResponse(status_code=exception.status_code, content={"detail": str(exception)})

    application.add_exception_handler(MemoryError, memory_error_handler)
    with TestClient(application) as client:
        response = client.post(
            "/memories",
            json={
                "organization_id": str(environment.organization.id),
                "scope": "admin_private",
                "memory_type": "business_knowledge",
                "content": "Fact",
            },
        )
        assert response.status_code == 201
        values = response.json()
        assert (
            values["workspace_id"] is None
            and values["scope"] == "admin_private"
            and values["can_edit"] is True
        )
        environment.session.scalar.return_value = 1
        environment.session.scalars.return_value = [
            environment.session.add.call_args_list[0].args[0]
        ]
        response = client.get(
            "/memories", params={"organization_id": str(environment.organization.id)}
        )
        assert response.status_code == 200 and response.json()["total"] == 1


def test_memory_route_scope_validation_fails_before_service_access(
    environment: SimpleNamespace,
) -> None:
    application = FastAPI()
    application.include_router(memory_routes.router)
    application.dependency_overrides[memory_routes.memory_service] = lambda: environment.service
    with TestClient(application) as client:
        response = client.post(
            "/memories",
            json={
                "organization_id": str(environment.organization.id),
                "scope": "workspace_shared",
                "memory_type": "business_knowledge",
                "content": "Fact",
            },
        )
    assert response.status_code == 422
    environment.organization_access.assert_not_awaited()


@pytest.mark.parametrize(
    "operation", ["detail", "update", "restore", "supersede", "delete", "search"]
)
def test_each_admin_private_route_accepts_organization_without_workspace(
    environment: SimpleNamespace, operation: str
) -> None:
    environment.membership.role = "admin"
    record = memory(
        environment, "admin_private", status="excluded" if operation == "restore" else "active"
    )
    environment.session.scalar.return_value = record
    if operation == "detail":
        environment.session.scalar.side_effect = [record, 1]
    if operation == "search":
        environment.session.execute.return_value = Mock(all=Mock(return_value=[(record, 0.9, 1)]))
    application = FastAPI()
    application.include_router(memory_routes.router)
    application.dependency_overrides[memory_routes.memory_service] = lambda: environment.service
    params = {"organization_id": str(environment.organization.id)}
    path = f"/memories/{record.id}"
    with TestClient(application) as client:
        if operation == "detail":
            response = client.get(path, params=params)
        elif operation in {"update", "restore"}:
            response = client.patch(
                path,
                params=params,
                json={
                    "expected_version": 1,
                    "status": "active" if operation == "restore" else "excluded",
                },
            )
        elif operation == "supersede":
            response = client.post(
                path + "/supersede",
                params=params,
                json={
                    "expected_version": 1,
                    "content": "Replacement fact",
                    "change_reason": "Correction",
                },
            )
        elif operation == "delete":
            response = client.delete(path, params={**params, "expected_version": 1})
        else:
            response = client.post(
                "/memories/search", json={**params, "scope": "admin_private", "query": "Fact"}
            )
    assert response.status_code == {"delete": 204, "supersede": 201}.get(operation, 200)
    environment.employee.assert_not_awaited()
    environment.admin.assert_not_awaited()
    environment.required_admin.assert_awaited_once()
