from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, timedelta
from importlib import import_module
from typing import Any
from unittest.mock import AsyncMock, Mock, create_autospec
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from structlog.testing import capture_logs

from app.api.deps import get_current_user
from app.api.routes.daily import daily_service
from app.db import get_db_session
from app.db.models import DailyWorkspace, User, Workspace
from app.domains.work import WorkError
from app.main import create_application
from app.services import daily
from app.services.daily import DailyWorkspaceService
from app.services.work import WorkService
from tests.daily.helpers import freeze_clock

NOW = datetime(2026, 11, 7, 12, tzinfo=UTC)
PRIVATE_FAILURE = "Synthetic private content XYZ and connection password must not escape"
UNAVAILABLE = {
    "detail": "Daily Workspace is temporarily unavailable. Please try again.",
    "code": "daily_workspace_unavailable",
}


def saved_day(
    workspace: Workspace, user: User, operational_date: date = NOW.date()
) -> DailyWorkspace:
    start = datetime.combine(operational_date, datetime.min.time(), UTC)
    return DailyWorkspace(
        id=uuid4(),
        organization_id=workspace.organization_id,
        workspace_id=workspace.id,
        workspace_type="daily",
        user_id=user.id,
        operational_date=operational_date,
        timezone="UTC",
        day_start_at=start,
        day_end_at=start + timedelta(days=1),
        initialized_at=NOW,
        created_at=NOW,
    )


@pytest.mark.parametrize(
    "operation,boundary",
    [
        ("initialize", "authentication"),
        ("initialize", "workspace"),
        ("get", "workspace"),
        ("cockpit", "workspace"),
        ("get", "record"),
        ("initialize", "insert"),
        ("initialize", "audit"),
        ("initialize", "commit"),
        ("get", "rollback"),
        ("cockpit", "tasks"),
        ("cockpit", "commitments"),
        ("cockpit", "overview_rollback"),
    ],
)
def test_database_failures_at_daily_route_boundaries_are_content_free(
    operation: str, boundary: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    freeze_clock(monkeypatch, NOW)
    session = create_autospec(AsyncSession, instance=True)
    user = User(id=uuid4(), status="active")
    workspace = Workspace(
        id=uuid4(), organization_id=uuid4(), workspace_type="daily", timezone="UTC"
    )
    record = saved_day(workspace, user)
    inserted = operation != "initialize"

    async def fail(*_: Any, **__: Any) -> Any:
        raise SQLAlchemyError(PRIVATE_FAILURE)

    async def scalar(statement: Any, *_: Any, **__: Any) -> Any:
        nonlocal inserted
        if getattr(statement, "is_insert", False):
            if boundary == "insert":
                await fail()
            inserted = True
            return record.id
        if boundary == "record":
            await fail()
        return record if inserted else None

    async def execute(statement: Any, *_: Any, **__: Any) -> Mock:
        sql = str(statement.compile(dialect=postgresql.dialect()))
        if boundary in {"tasks", "overview_rollback"} or (
            boundary == "commitments" and "FROM commitments" in sql
        ):
            await fail()
        result = Mock()
        result.all.return_value = []
        return result

    async def authorized(self: Any, *_: Any, **__: Any) -> Workspace:
        if boundary in {"workspace", "rollback"}:
            await fail()
        if isinstance(self, WorkService):
            self._role = "member"
        return workspace

    session.scalar.side_effect = scalar
    session.execute.side_effect = execute
    if boundary == "commit":
        session.commit.side_effect = fail
    if boundary in {"rollback", "overview_rollback"}:
        session.rollback.side_effect = fail
    monkeypatch.setattr(DailyWorkspaceService, "_workspace", authorized)
    monkeypatch.setattr(WorkService, "_workspace", authorized)
    monkeypatch.setattr(
        daily,
        "record_audit_event",
        AsyncMock(side_effect=fail) if boundary == "audit" else AsyncMock(),
    )

    async def run() -> None:
        async def scoped_session() -> AsyncIterator[AsyncSession]:
            yield session

        async def authenticated_user() -> User:
            if boundary == "authentication":
                await fail()
            return user

        app = create_application()
        app.dependency_overrides[get_db_session] = scoped_session
        app.dependency_overrides[get_current_user] = authenticated_user
        suffix = (
            "/initialize"
            if operation == "initialize"
            else "/cockpit"
            if operation == "cockpit"
            else ""
        )
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.request(
                "POST" if operation == "initialize" else "GET",
                f"/api/v1/daily-workspaces/2026-11-07{suffix}",
                params={"workspace_id": str(workspace.id)},
            )
        assert response.status_code == 503, response.text
        assert response.json() == UNAVAILABLE
        assert "XYZ" not in response.text and "password" not in response.text

    with capture_logs() as logs:
        asyncio.run(run())
    assert session.rollback.await_count >= 1
    if boundary != "commit":
        session.commit.assert_not_awaited()
    assert any(log.get("exception_type") == "SQLAlchemyError" for log in logs)
    assert "XYZ" not in json.dumps(logs) and "password" not in json.dumps(logs)


def test_existing_day_is_reused_before_new_timezone_bounds_are_computed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    freeze_clock(monkeypatch, NOW)
    session = create_autospec(AsyncSession, instance=True)
    user = User(id=uuid4(), status="active")
    workspace = Workspace(
        id=uuid4(), organization_id=uuid4(), workspace_type="daily", timezone="Pacific/Apia"
    )
    record = saved_day(workspace, user, date(2011, 12, 30))
    session.scalar.return_value = record
    monkeypatch.setattr(DailyWorkspaceService, "_workspace", AsyncMock(return_value=workspace))
    bounds = Mock(side_effect=AssertionError("Existing day must not recompute skipped-date bounds"))
    audit = AsyncMock(side_effect=AssertionError("Existing day must not create another audit"))
    monkeypatch.setattr(daily, "daily_boundaries", bounds)
    monkeypatch.setattr(daily, "record_audit_event", audit)

    response = asyncio.run(
        DailyWorkspaceService(session, user.id).initialize(workspace.id, "2011-12-30")
    )
    assert response.id == record.id
    assert response.timezone == "UTC" and response.configured_timezone == "Pacific/Apia"
    assert response.day_start_at == record.day_start_at and response.day_end_at == record.day_end_at
    assert (
        response.initialized_at == record.initialized_at
        and response.created_at == record.created_at
    )
    bounds.assert_not_called()
    audit.assert_not_awaited()


def test_work_overview_queries_bound_rows_and_window_totals_in_the_same_statement(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = create_autospec(AsyncSession, instance=True)
    result = Mock()
    result.all.return_value = []
    session.execute.return_value = result
    workspace = Workspace(id=uuid4(), organization_id=uuid4(), workspace_type="daily")
    monkeypatch.setattr(WorkService, "_workspace", AsyncMock(return_value=workspace))
    tasks, commitments = asyncio.run(
        WorkService(session, uuid4()).daily_overview(
            workspace.id,
            NOW.replace(hour=0),
            NOW.replace(hour=0) + timedelta(days=1),
            as_of=NOW,
            limit=7,
        )
    )
    assert session.execute.await_count == 2
    for call in session.execute.await_args_list:
        statement = call.args[0].compile(dialect=postgresql.dialect())
        sql = str(statement).lower()
        assert sql.count("over ()") == 4 and sql.count("filter (where") == 3
        assert " limit " in sql and 7 in statement.params.values()
        assert "created_at <" in sql and "deleted_at is null" in sql
    assert tasks.model_dump() == {
        "items": [],
        "total": 0,
        "limit": 7,
        "offset": 0,
        "active_total": 0,
        "overdue_total": 0,
        "completed_total": 0,
    }
    assert commitments.model_dump() == {
        "items": [],
        "total": 0,
        "limit": 7,
        "offset": 0,
        "active_total": 0,
        "overdue_total": 0,
        "fulfilled_total": 0,
    }
    session.commit.assert_not_awaited()
    session.rollback.assert_not_awaited()


@pytest.mark.parametrize(
    "changes",
    [
        {"end_at": NOW},
        {"end_at": NOW - timedelta(seconds=1)},
        {"start_at": NOW.replace(tzinfo=None)},
        {"as_of": NOW.replace(tzinfo=None)},
        {"limit": 0},
        {"limit": 51},
    ],
)
def test_invalid_overview_bounds_or_limits_fail_before_session_use(changes: dict[str, Any]) -> None:
    session = create_autospec(AsyncSession, instance=True)
    values = {"start_at": NOW, "end_at": NOW + timedelta(days=1), "as_of": NOW, "limit": 20}
    with pytest.raises(WorkError):
        asyncio.run(WorkService(session, uuid4()).daily_overview(uuid4(), **{**values, **changes}))
    session.execute.assert_not_awaited()
    session.scalar.assert_not_awaited()
    session.commit.assert_not_awaited()


@pytest.mark.parametrize(
    "method,path,query",
    [
        ("POST", "/20261107/initialize", {}),
        ("GET", "/2026-11-7", {}),
        ("GET", "/Today/cockpit", {}),
        ("GET", "/2026-11-07/cockpit", {"limit": 0}),
        ("GET", "/2026-11-07/cockpit", {"limit": 51}),
        ("GET", "/2026-11-07/cockpit", {"limit": "not-an-integer"}),
        ("POST", "/2026-11-07/initialize", {"workspace_id": "invalid"}),
        ("GET", "/2026-11-07", {"workspace_id": ""}),
    ],
)
def test_route_input_validation_never_invokes_daily_operations(
    method: str, path: str, query: dict[str, str | int]
) -> None:
    service = Mock()
    for operation in ("initialize", "get", "cockpit"):
        setattr(
            service,
            operation,
            AsyncMock(side_effect=AssertionError("Invalid input reached service")),
        )

    async def run() -> None:
        app = create_application()
        app.dependency_overrides[daily_service] = lambda: service
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.request(
                method,
                f"/api/v1/daily-workspaces{path}",
                params={"workspace_id": str(uuid4()), **query},
            )
        assert response.status_code == 422, response.text

    asyncio.run(run())
    for operation in ("initialize", "get", "cockpit"):
        getattr(service, operation).assert_not_awaited()


def test_daily_migration_revision_extends_the_existing_work_head() -> None:
    revision = import_module("migrations.versions.b8c1d4e6f2a3_add_daily_workspaces")
    assert revision.revision == "b8c1d4e6f2a3"
    assert revision.down_revision == "a7b9d3e5f1c2"


def test_cockpit_uses_only_current_organization_integration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = create_autospec(AsyncSession, instance=True)
    user = User(id=uuid4(), status="active")
    workspace = Workspace(
        id=uuid4(), organization_id=uuid4(), workspace_type="general", timezone="UTC"
    )
    record = saved_day(workspace, user)
    result = Mock()
    result.all.return_value = []
    result.one.return_value = (0, None)
    session.execute.return_value = result
    monkeypatch.setattr(DailyWorkspaceService, "_workspace", AsyncMock(return_value=workspace))
    monkeypatch.setattr(DailyWorkspaceService, "_record", AsyncMock(return_value=record))
    monkeypatch.setattr(WorkService, "_workspace", AsyncMock(return_value=workspace))
    integration_lookup = AsyncMock(return_value=None)
    monkeypatch.setattr(daily.IntegrationService, "get_integration", integration_lookup)
    response = asyncio.run(
        DailyWorkspaceService(session, user.id).cockpit(
            workspace.id, record.operational_date.isoformat()
        )
    )
    integration_lookup.assert_awaited_once_with(organization_id=workspace.organization_id)
    assert response.calendar_events == [] and response.email_messages == []
    assert "daily_conversations" not in [section.key for section in response.unavailable_sections]
