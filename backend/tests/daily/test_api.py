from __future__ import annotations

import asyncio
import os
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, func, select, update

from app.db.models import (
    Commitment,
    Conversation,
    DailyWorkspace,
    LLMUsage,
    MemoryRecord,
    Message,
    OrganizationMembership,
    Task,
    User,
    Workspace,
)
from app.db.models.audit_event import AuditEvent
from app.domains.daily import operational_date_for
from app.schemas.daily import DailyWorkspaceResponse
from tests.daily.helpers import cockpit, daily_request, freeze_clock, initialize
from tests.work.scenario import scenario

pytestmark = pytest.mark.skipif(
    not os.environ.get("ACTFLOW_TEST_DATABASE_URL"),
    reason="Explicit isolated test database required",
)
NOW = datetime(2026, 11, 7, 12, tzinfo=UTC)


def test_only_post_initializes_without_conversation_or_model_side_effects(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    freeze_clock(monkeypatch, NOW)

    async def run() -> None:
        async with scenario() as context:
            general = await context.client.post(
                "/api/v1/conversations",
                headers=context.headers(),
                json={
                    "workspace_id": str(context.workspaces["general"].id),
                    "title": "Independent",
                },
            )
            assert general.status_code == 201, general.text
            assert general.json()["daily_workspace_id"] is None
            protected = (Conversation, Message, Task, Commitment, MemoryRecord, LLMUsage)
            async with context.factory() as session:
                counts = {
                    model: await session.scalar(select(func.count()).select_from(model))
                    for model in protected
                }
                conversations = (
                    await session.execute(
                        select(
                            Conversation.id,
                            Conversation.workspace_id,
                            Conversation.conversation_type,
                            Conversation.daily_workspace_id,
                        ).order_by(Conversation.id)
                    )
                ).all()
            for suffix in ("", "/cockpit"):
                response = await daily_request(context, "2026-11-07", suffix=suffix)
                assert response.status_code == 404
                assert response.json()["code"] == "daily_workspace_not_initialized"
            async with context.factory() as session:
                assert await session.scalar(select(func.count()).select_from(DailyWorkspace)) == 0
                assert await session.scalar(select(func.count()).select_from(AuditEvent)) == 0
            day = await initialize(context, "today")
            assert set(day) == set(DailyWorkspaceResponse.model_fields)
            assert day["operational_date"] == day["current_operational_date"] == "2026-11-07"
            assert day["timezone"] == day["configured_timezone"] == "UTC"
            assert day["initialization_status"] == "ready"
            assert datetime.fromisoformat(day["day_start_at"]) == NOW.replace(hour=0)
            assert datetime.fromisoformat(day["day_end_at"]) == NOW.replace(hour=0) + timedelta(
                days=1
            )
            assert datetime.fromisoformat(day["initialized_at"]) == NOW
            assert datetime.fromisoformat(day["created_at"]).tzinfo == UTC
            assert await initialize(context, "2026-11-07") == day
            assert (await daily_request(context, "today")).json() == day
            overview = await cockpit(context, "2026-11-07")
            assert (
                overview["daily_workspace"] == day
                and datetime.fromisoformat(overview["as_of"]) == NOW
            )
            for resource, terminal in (
                ("tasks", "completed_total"),
                ("commitments", "fulfilled_total"),
            ):
                assert overview[resource] == {
                    "items": [],
                    "total": 0,
                    "limit": 20,
                    "offset": 0,
                    "active_total": 0,
                    "overdue_total": 0,
                    terminal: 0,
                }
            assert overview["approvals_summary"] == {
                "pending_count": 0,
                "oldest_pending_created_at": None,
            }
            assert overview["unavailable_sections"] == [
                {"key": key, "status": "not_implemented"}
                for key in ("calendar", "email", "daily_conversations", "briefings")
            ]
            async with context.factory() as session:
                record = await session.get(DailyWorkspace, UUID(day["id"]))
                assert record is not None
                assert record.workspace_id == context.workspaces["daily"].id
                assert record.user_id == context.users["creator"].id
                assert record.organization_id == context.workspaces["daily"].organization_id
                assert record.initialized_at == NOW
                assert await session.scalar(select(func.count()).select_from(DailyWorkspace)) == 1
                audit = (await session.scalars(select(AuditEvent))).one()
                assert audit.event_type == "daily_workspace.initialized"
                assert audit.target_type == "daily_workspace" and audit.target_id == day["id"]
                assert (
                    audit.organization_id == record.organization_id
                    and audit.actor_user_id == record.user_id
                )
                assert audit.details == {
                    "workspace_id": str(record.workspace_id),
                    "operational_date": "2026-11-07",
                    "timezone": "UTC",
                }
                assert {
                    model: await session.scalar(select(func.count()).select_from(model))
                    for model in protected
                } == counts
                assert (
                    await session.execute(
                        select(
                            Conversation.id,
                            Conversation.workspace_id,
                            Conversation.conversation_type,
                            Conversation.daily_workspace_id,
                        ).order_by(Conversation.id)
                    )
                ).all() == conversations

    asyncio.run(run())


def test_concurrent_initialization_returns_one_identity_and_one_audit() -> None:
    async def run() -> None:
        async with scenario() as context:
            responses = await asyncio.wait_for(
                asyncio.gather(
                    *(
                        daily_request(context, "2026-11-07", method="POST", suffix="/initialize")
                        for _ in range(5)
                    )
                ),
                timeout=15,
            )
            assert all(response.status_code == 200 for response in responses), [
                r.text for r in responses
            ]
            assert len({response.json()["id"] for response in responses}) == 1
            assert all(response.json() == responses[0].json() for response in responses)
            async with context.factory() as session:
                assert await session.scalar(select(func.count()).select_from(DailyWorkspace)) == 1
                assert await session.scalar(select(func.count()).select_from(AuditEvent)) == 1

    asyncio.run(run())


def test_keys_are_separate_for_users_workspaces_organizations_and_dates() -> None:
    async def run() -> None:
        async with scenario() as context:
            async with context.factory() as session:
                for name, base in (("second_daily", "daily"), ("foreign_daily", "foreign")):
                    workspace = Workspace(
                        organization_id=context.workspaces[base].organization_id,
                        workspace_type="daily",
                        name=name,
                    )
                    session.add(workspace)
                    await session.flush()
                    context.workspaces[name] = workspace
                session.add(
                    OrganizationMembership(
                        organization_id=context.workspaces["foreign"].organization_id,
                        user_id=context.users["creator"].id,
                        role="member",
                        status="active",
                    )
                )
                await session.commit()
            ids = set()
            for workspace, actor, value in (
                ("daily", "creator", "2026-11-07"),
                ("daily", "member", "2026-11-07"),
                ("second_daily", "creator", "2026-11-07"),
                ("foreign_daily", "outsider", "2026-11-07"),
                ("foreign_daily", "creator", "2026-11-07"),
                ("daily", "creator", "2026-11-08"),
            ):
                missing = await daily_request(context, value, workspace=workspace, actor=actor)
                assert (
                    missing.status_code == 404
                    and missing.json()["code"] == "daily_workspace_not_initialized"
                )
                day = await initialize(context, value, workspace=workspace, actor=actor)
                assert day["id"] not in ids
                ids.add(day["id"])
                assert day["workspace_id"] == str(context.workspaces[workspace].id)
                assert day["organization_id"] == str(context.workspaces[workspace].organization_id)
                assert day["user_id"] == str(context.users[actor].id)
                assert (
                    await daily_request(context, value, workspace=workspace, actor=actor)
                ).json()["id"] == day["id"]
            async with context.factory() as session:
                assert await session.scalar(
                    select(func.count()).select_from(DailyWorkspace)
                ) == len(ids)
                assert await session.scalar(select(func.count()).select_from(AuditEvent)) == len(
                    ids
                )

    asyncio.run(run())


@pytest.mark.parametrize(
    "timezone,value", [("America/New_York", "2026-11-01"), ("Pacific/Apia", "2011-12-30")]
)
def test_reinitialization_and_reads_preserve_saved_timezone_bounds_and_timestamps_after_zone_change(
    timezone: str, value: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    freeze_clock(monkeypatch, NOW)

    async def run() -> None:
        async with scenario() as context:
            original = await initialize(context, value)
            async with context.factory() as session:
                await session.execute(
                    update(Workspace)
                    .where(Workspace.id == context.workspaces["daily"].id)
                    .values(timezone=timezone)
                )
                await session.commit()
            later = NOW + timedelta(days=2)
            freeze_clock(monkeypatch, later)
            results = [
                await initialize(context, value),
                (await daily_request(context, value)).json(),
                (await cockpit(context, value))["daily_workspace"],
            ]
            mutable = {"configured_timezone", "current_operational_date"}
            for day in results:
                assert {k: v for k, v in day.items() if k not in mutable} == {
                    k: v for k, v in original.items() if k not in mutable
                }
                assert day["configured_timezone"] == timezone
                assert (
                    day["current_operational_date"]
                    == operational_date_for(later, timezone).isoformat()
                )
            async with context.factory() as session:
                assert await session.scalar(select(func.count()).select_from(DailyWorkspace)) == 1
                assert await session.scalar(select(func.count()).select_from(AuditEvent)) == 1

    asyncio.run(run())


@pytest.mark.parametrize(
    "method,suffix", [("POST", "/initialize"), ("GET", ""), ("GET", "/cockpit")]
)
def test_authentication_active_access_and_daily_workspace_type_are_required(
    method: str, suffix: str
) -> None:
    async def run() -> None:
        async with scenario() as context:
            for actor in ("inactive_user", "inactive_member", "deleted_member", "outsider"):
                response = await daily_request(
                    context, "2026-11-07", method=method, suffix=suffix, actor=actor
                )
                assert response.status_code == 404, (actor, response.text)
                assert response.json()["code"] == "daily_workspace_not_found"
            for workspace in ("general", "foreign", "archived", "deleted"):
                response = await daily_request(
                    context, "2026-11-07", method=method, suffix=suffix, workspace=workspace
                )
                assert response.status_code == (409 if workspace == "general" else 404), (
                    response.text
                )
                assert response.json()["code"] == (
                    "daily_workspace_required"
                    if workspace == "general"
                    else "daily_workspace_not_found"
                )
            missing = await daily_request(
                context, "2026-11-07", method=method, suffix=suffix, workspace_id=str(uuid4())
            )
            assert (
                missing.status_code == 404 and missing.json()["code"] == "daily_workspace_not_found"
            )
            for headers in ({}, {"Authorization": "Bearer not-a-token"}):
                response = await context.client.request(
                    method,
                    f"/api/v1/daily-workspaces/2026-11-07{suffix}",
                    params={"workspace_id": str(context.workspaces["daily"].id)},
                    headers=headers,
                )
                assert response.status_code == 401
            for value in ("2026-02-30", "0000-01-01", "20261107"):
                response = await daily_request(context, value, method=method, suffix=suffix)
                assert response.status_code == 422, response.text
            async with context.factory() as session:
                assert await session.scalar(select(func.count()).select_from(DailyWorkspace)) == 0
                assert await session.scalar(select(func.count()).select_from(AuditEvent)) == 0

    asyncio.run(run())


@pytest.mark.parametrize(
    "target,field",
    [
        ("user", "status"),
        ("user", "deleted_at"),
        ("membership", "status"),
        ("membership", "deleted_at"),
        ("membership", "remove"),
        ("workspace", "status"),
        ("workspace", "deleted_at"),
    ],
)
def test_existing_day_is_not_accessible_after_user_membership_or_workspace_lifecycle_changes(
    target: str, field: str
) -> None:
    async def run() -> None:
        async with scenario() as context:
            await initialize(context, "2026-11-07")
            model = (
                User
                if target == "user"
                else Workspace
                if target == "workspace"
                else OrganizationMembership
            )
            predicate = (
                (User.id == context.users["creator"].id)
                if target == "user"
                else (
                    Workspace.id == context.workspaces["daily"].id
                    if target == "workspace"
                    else (OrganizationMembership.user_id == context.users["creator"].id)
                    & (
                        OrganizationMembership.organization_id
                        == context.workspaces["daily"].organization_id
                    )
                )
            )
            value = (
                datetime.now(UTC)
                if field == "deleted_at"
                else "archived"
                if target == "workspace"
                else "inactive"
            )
            async with context.factory() as session:
                statement = (
                    delete(model).where(predicate)
                    if field == "remove"
                    else update(model).where(predicate).values(**{field: value})
                )
                await session.execute(statement)
                await session.commit()
            for method, suffix in (("POST", "/initialize"), ("GET", ""), ("GET", "/cockpit")):
                response = await daily_request(context, "2026-11-07", method=method, suffix=suffix)
                assert (
                    response.status_code == 404
                    and response.json()["code"] == "daily_workspace_not_found"
                )
            async with context.factory() as session:
                assert await session.scalar(select(func.count()).select_from(DailyWorkspace)) == 1
                assert await session.scalar(select(func.count()).select_from(AuditEvent)) == 1

    asyncio.run(run())


def test_today_uses_server_workspace_timezone_and_legacy_invalid_timezone_is_a_conflict(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    freeze_clock(monkeypatch, NOW.replace(hour=0, minute=30))

    async def run() -> None:
        async with scenario() as context:
            async with context.factory() as session:
                await session.execute(
                    update(Workspace)
                    .where(Workspace.id == context.workspaces["daily"].id)
                    .values(timezone="America/Los_Angeles")
                )
                await session.commit()
            day = await initialize(context, "today")
            assert (
                day["operational_date"] == "2026-11-06" and day["timezone"] == "America/Los_Angeles"
            )
            assert datetime.fromisoformat(day["day_start_at"]) == datetime(
                2026, 11, 6, 8, tzinfo=UTC
            )
            assert (await initialize(context, "2026-11-06"))["id"] == day["id"]
            async with context.factory() as session:
                await session.execute(
                    update(Workspace)
                    .where(Workspace.id == context.workspaces["daily"].id)
                    .values(timezone="Not/A_Real_Zone")
                )
                await session.commit()
            for method, suffix in (("POST", "/initialize"), ("GET", ""), ("GET", "/cockpit")):
                response = await daily_request(context, "2026-11-06", method=method, suffix=suffix)
                assert (
                    response.status_code == 409
                    and response.json()["code"] == "invalid_workspace_timezone"
                )
            async with context.factory() as session:
                assert await session.scalar(select(func.count()).select_from(DailyWorkspace)) == 1
                assert await session.scalar(select(func.count()).select_from(AuditEvent)) == 1

    asyncio.run(run())
