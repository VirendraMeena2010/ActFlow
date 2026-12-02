from __future__ import annotations

import asyncio
import json
import os
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select

from app.db.models import Commitment, CommitmentTask, Task
from app.db.models.audit_event import AuditEvent
from tests.work.scenario import create, detail, link, patch, scenario

pytestmark = pytest.mark.skipif(
    not os.environ.get("ACTFLOW_TEST_DATABASE_URL"),
    reason="Explicit isolated test database required",
)


def test_creation_contract_defaults_persistence_and_explicit_sources() -> None:
    async def run() -> None:
        async with scenario() as context:
            for resource in ("tasks", "commitments"):
                empty = await context.client.get(
                    f"/api/v1/{resource}", params=context.params, headers=context.headers()
                )
                assert empty.json() == {"items": [], "total": 0, "limit": 50, "offset": 0}
            task = await create(
                context,
                "tasks",
                title=" \tProposal\n ",
                description="Explicit task",
                assigned_to=str(context.users["assignee"].id),
                priority="urgent",
                scheduled_at="2020-01-01T08:00:00Z",
                due_at="2020-01-01T12:00:00+00:00",
            )
            common = {
                "id",
                "organization_id",
                "workspace_id",
                "created_by",
                "title",
                "description",
                "status",
                "priority",
                "due_at",
                "source_type",
                "source_reference",
                "created_at",
                "updated_at",
                "version_number",
                "can_edit",
                "can_change_status",
                "is_overdue",
            }
            assert set(task) == common | {
                "assigned_to",
                "scheduled_at",
                "completed_at",
                "commitment_id",
            }
            assert task["title"] == "Proposal"
            assert task["status"] == "pending" and task["completed_at"] is None
            assert task["priority"] == "urgent" and task["is_overdue"] is True
            assert task["commitment_id"] is None and task["version_number"] == 1
            assert task["source_type"] == "user_input"
            assert task["source_reference"] == str(context.users["creator"].id)
            assert task["created_by"] == str(context.users["creator"].id)
            assert task["organization_id"] == str(context.workspaces["general"].organization_id)
            assert await detail(context, "tasks", task) == task
            commitment = await create(
                context,
                "commitments",
                title="Reviewed promise",
                description="Maybe someone will do this next month.",
                source_message_id=str(context.messages["own"]),
            )
            assert set(commitment) == common | {"owner_id", "committed_to", "fulfilled_at"}
            assert commitment["status"] == "pending" and commitment["fulfilled_at"] is None
            assert commitment["owner_id"] == str(context.users["creator"].id)
            assert commitment["priority"] == "medium"
            assert commitment["due_at"] is None and commitment["committed_to"] is None
            assert commitment["source_type"] == "conversation"
            assert commitment["source_reference"] == str(context.messages["own"])
            assert commitment["is_overdue"] is False
            assert await detail(context, "commitments", commitment) == commitment
            async with context.factory() as session:
                assert (await session.get(Task, UUID(task["id"]))).title == "Proposal"
                assert (
                    await session.get(Commitment, UUID(commitment["id"]))
                ).owner_id == context.users["creator"].id
                assert await session.scalar(select(func.count()).select_from(Task)) == 1
                assert await session.scalar(select(func.count()).select_from(Commitment)) == 1
                assert await session.scalar(select(func.count()).select_from(CommitmentTask)) == 0

    asyncio.run(run())


@pytest.mark.parametrize("resource", ["tasks", "commitments"])
def test_no_automatic_capture_and_restricted_immutable_message_sources(resource: str) -> None:
    async def run() -> None:
        async with scenario() as context:
            for name in context.messages.keys() - {"own"}:
                response = await context.client.post(
                    f"/api/v1/{resource}",
                    headers=context.headers(),
                    json={
                        "workspace_id": context.params["workspace_id"],
                        "title": "Rejected source",
                        "source_message_id": str(context.messages[name]),
                    },
                )
                assert response.status_code == 404, (name, response.text)
                assert response.json()["code"] == "work_source_not_found"
            invalid = await context.client.post(
                f"/api/v1/{resource}",
                headers=context.headers(),
                json={
                    "workspace_id": context.params["workspace_id"],
                    "title": "Missing source",
                    "source_message_id": str(uuid4()),
                },
            )
            assert invalid.status_code == 404
            record = await create(
                context,
                resource,
                source_message_id=str(context.messages["own"]),
                description="Maybe we should do this someday.",
            )
            assert record["due_at"] is None
            if resource == "commitments":
                assert record["committed_to"] is None
            for values in (
                {"source_message_id": str(context.messages["own"])},
                {"source_type": "user_input"},
                {"source_reference": None},
            ):
                response = await patch(context, resource, record, **values)
                assert response.status_code == 422
            other_resource = "commitments" if resource == "tasks" else "tasks"
            response = await context.client.get(
                f"/api/v1/{other_resource}", params=context.params, headers=context.headers()
            )
            assert response.json()["total"] == 0

    asyncio.run(run())


def test_list_filters_exact_scopes_and_stable_bounded_pagination() -> None:
    async def run() -> None:
        async with scenario() as context:
            urgent = await create(
                context,
                "tasks",
                title="Urgent",
                priority="urgent",
                assigned_to=str(context.users["assignee"].id),
                due_at="2020-01-01T12:00:00Z",
            )
            future = await create(
                context, "tasks", title="Future", priority="high", due_at="2099-01-01T12:00:00Z"
            )
            no_date = await create(context, "tasks", title="No inferred date")
            commitment = await create(
                context,
                "commitments",
                priority="high",
                committed_to="  Partner  ",
                due_at="2099-01-01T12:00:00Z",
            )
            other = await create(
                context,
                "commitments",
                priority="urgent",
                owner_id=str(context.users["assignee"].id),
                due_at="2020-01-01T12:00:00Z",
                source_message_id=str(context.messages["own"]),
            )
            assert (await link(context, commitment, urgent)).status_code == 200
            completed = await patch(context, "tasks", future, status="completed")
            assert completed.status_code == 200
            fulfilled = await patch(context, "commitments", other, status="fulfilled")
            assert fulfilled.status_code == 200
            task_filters = {
                **context.params,
                "status": "pending",
                "priority": "urgent",
                "assigned_to": str(context.users["assignee"].id),
                "commitment_id": commitment["id"],
                "due_before": "2020-01-01T13:00:00+01:00",
                "due_after": "2020-01-01T12:00:00Z",
            }
            response = await context.client.get(
                "/api/v1/tasks", params=task_filters, headers=context.headers("member")
            )
            assert response.status_code == 200, response.text
            assert response.json()["total"] == 1
            assert response.json()["items"][0]["id"] == urgent["id"]
            assert response.json()["items"][0]["commitment_id"] == commitment["id"]
            assert response.json()["items"][0]["version_number"] == 2
            filters = {
                **context.params,
                "status": "pending",
                "priority": "high",
                "committed_to": "Partner",
                "owner_id": str(context.users["creator"].id),
                "task_id": urgent["id"],
                "source_type": "user_input",
                "due_before": "2100-01-01T00:00:00Z",
                "due_after": "2090-01-01T00:00:00Z",
            }
            response = await context.client.get(
                "/api/v1/commitments", params=filters, headers=context.headers()
            )
            assert response.status_code == 200, response.text
            assert [item["id"] for item in response.json()["items"]] == [commitment["id"]]
            linked = await context.client.get(
                f"/api/v1/commitments/{commitment['id']}/tasks",
                params=context.params,
                headers=context.headers(),
            )
            assert linked.status_code == 200 and linked.json()["total"] == 1
            assert linked.json()["limit"] == 50 and linked.json()["offset"] == 0
            pages = []
            for offset in range(4):
                page = await context.client.get(
                    "/api/v1/tasks",
                    params={**context.params, "limit": 1, "offset": offset},
                    headers=context.headers(),
                )
                assert page.json()["total"] == 3 and page.json()["offset"] == offset
                pages.extend(item["id"] for item in page.json()["items"])
            assert len(pages) == 3 and set(pages) == {urgent["id"], future["id"], no_date["id"]}
            for resource in ("tasks", "commitments"):
                response = await context.client.get(
                    f"/api/v1/{resource}",
                    params={"workspace_id": str(context.workspaces["daily"].id)},
                    headers=context.headers(),
                )
                assert response.status_code == 200 and response.json()["total"] == 0

    asyncio.run(run())


@pytest.mark.parametrize("resource", ["tasks", "commitments"])
def test_query_shapes_dates_and_authority_fields_are_rejected(resource: str) -> None:
    async def run() -> None:
        async with scenario() as context:
            for values in (
                {"limit": 101},
                {"limit": 0},
                {"offset": -1},
                {"priority": "critical"},
                {"status": "overdue"},
                {"due_before": "2026-11-01T12:00:00"},
                {"due_after": "2026-11-01"},
                {"due_before": "1793534400"},
            ):
                response = await context.client.get(
                    f"/api/v1/{resource}",
                    params={**context.params, **values},
                    headers=context.headers(),
                )
                assert response.status_code == 422, (values, response.text)
            response = await context.client.get(
                f"/api/v1/{resource}",
                headers=context.headers(),
                params={
                    **context.params,
                    "due_before": "2020-01-01T12:00:00Z",
                    "due_after": "2021-01-01T12:00:00Z",
                },
            )
            assert response.status_code == 400 and response.json()["code"] == "invalid_work_dates"
            for values in (
                {"status": "pending"},
                {"priority": None},
                {"title": None},
                {"title": " \n "},
                {"description": "x" * 4001},
                {"organization_id": str(uuid4())},
                {"created_by": str(uuid4())},
                {"source_type": "user_input"},
                {"can_edit": True},
            ):
                response = await context.client.post(
                    f"/api/v1/{resource}",
                    headers=context.headers(),
                    json={"workspace_id": context.params["workspace_id"], "title": "x", **values},
                )
                assert response.status_code == 422, (values, response.text)
            if resource == "commitments":
                for values in ({"source_type": "ai"}, {"committed_to": "x" * 241}):
                    response = await context.client.get(
                        "/api/v1/commitments",
                        params={**context.params, **values},
                        headers=context.headers(),
                    )
                    assert response.status_code == 422
            unauthenticated = await context.client.get(f"/api/v1/{resource}", params=context.params)
            assert unauthenticated.status_code == 401

    asyncio.run(run())


@pytest.mark.parametrize(
    "resource,responsible", [("tasks", "assigned_to"), ("commitments", "owner_id")]
)
def test_management_status_only_roles_and_backend_flags(resource: str, responsible: str) -> None:
    async def run() -> None:
        async with scenario() as context:
            record = await create(
                context, resource, **{responsible: str(context.users["assignee"].id)}
            )
            for actor, can_edit, can_change in (
                ("creator", True, True),
                ("owner", True, True),
                ("admin", True, True),
                ("assignee", False, True),
                ("member", False, False),
            ):
                response = await detail(context, resource, record, actor=actor)
                assert (
                    response["can_edit"] is can_edit and response["can_change_status"] is can_change
                )
            denied = await patch(context, resource, record, actor="member", status="in_progress")
            assert denied.status_code == 403 and denied.json()["code"] == "work_forbidden"
            for values in (
                {"title": "Not permitted"},
                {"title": record["title"], "status": "in_progress"},
                {responsible: str(context.users["assignee"].id), "status": "in_progress"},
                {"description": None, "status": "in_progress"},
            ):
                response = await patch(context, resource, record, actor="assignee", **values)
                assert response.status_code == 403
            archived = await context.client.delete(
                f"/api/v1/{resource}/{record['id']}",
                params={**context.params, "expected_version": 1},
                headers=context.headers("assignee"),
            )
            assert archived.status_code == 403
            progress = await patch(
                context, resource, record, actor="assignee", status="in_progress"
            )
            assert progress.status_code == 200, progress.text
            record = progress.json()
            changed = await patch(
                context, resource, record, actor="admin", title="Admin correction"
            )
            assert changed.status_code == 200 and changed.json()["version_number"] == 3
            changed = await patch(context, resource, changed.json(), actor="owner", priority="high")
            assert changed.status_code == 200 and changed.json()["version_number"] == 4
            assert (await detail(context, resource, record))["title"] == "Admin correction"

    asyncio.run(run())


@pytest.mark.parametrize(
    "resource,responsible", [("tasks", "assigned_to"), ("commitments", "owner_id")]
)
def test_assignment_and_active_caller_workspace_isolation(resource: str, responsible: str) -> None:
    async def run() -> None:
        async with scenario() as context:
            record = await create(context, resource)
            for actor in ("inactive_user", "inactive_member", "deleted_member", "outsider"):
                response = await context.client.get(
                    f"/api/v1/{resource}/{record['id']}",
                    params=context.params,
                    headers=context.headers(actor),
                )
                assert response.status_code == 404, (actor, response.text)
                response = await context.client.post(
                    f"/api/v1/{resource}",
                    headers=context.headers(),
                    json={
                        "workspace_id": context.params["workspace_id"],
                        "title": "Invalid responsible",
                        responsible: str(context.users[actor].id),
                    },
                )
                assert (
                    response.status_code == 404
                    and response.json()["code"] == "work_reference_not_found"
                )
                response = await patch(
                    context, resource, record, **{responsible: str(context.users[actor].id)}
                )
                assert response.status_code == 404
            for name in ("daily", "foreign", "archived", "deleted"):
                workspace_params = {"workspace_id": str(context.workspaces[name].id)}
                response = await context.client.get(
                    f"/api/v1/{resource}/{record['id']}",
                    params=workspace_params,
                    headers=context.headers(),
                )
                assert response.status_code == 404
                response = await context.client.patch(
                    f"/api/v1/{resource}/{record['id']}",
                    params=workspace_params,
                    headers=context.headers(),
                    json={"expected_version": 1, "title": "Cross-boundary"},
                )
                assert response.status_code == 404
            for name in ("archived", "deleted"):
                response = await context.client.post(
                    f"/api/v1/{resource}",
                    headers=context.headers(),
                    json={"workspace_id": str(context.workspaces[name].id), "title": "Unavailable"},
                )
                assert response.status_code == 404
            assert (await detail(context, resource, record))["version_number"] == 1

    asyncio.run(run())


@pytest.mark.parametrize(
    "resource,terminal,time_field",
    [("tasks", "completed", "completed_at"), ("commitments", "fulfilled", "fulfilled_at")],
)
def test_independent_status_timestamps_terminal_noops_and_stale_versions(
    resource: str, terminal: str, time_field: str
) -> None:
    async def run() -> None:
        async with scenario() as context:
            initial = await create(context, resource, due_at="2020-01-01T12:00:00Z")
            current = initial
            for status in ("in_progress", "pending", terminal):
                response = await patch(context, resource, current, status=status)
                assert response.status_code == 200, response.text
                assert response.json()["version_number"] == current["version_number"] + 1
                current = response.json()
                assert (current[time_field] is not None) is (status == terminal)
            timestamp = current[time_field]
            assert current["is_overdue"] is False
            async with context.factory() as session:
                audit_count = await session.scalar(select(func.count()).select_from(AuditEvent))
            no_op = await patch(context, resource, current, status=terminal)
            assert no_op.status_code == 200 and no_op.json() == current
            async with context.factory() as session:
                assert (
                    await session.scalar(select(func.count()).select_from(AuditEvent))
                    == audit_count
                )
            correction = await patch(
                context, resource, current, status=terminal, description="Correction"
            )
            assert correction.status_code == 200
            current = correction.json()
            assert current[time_field] == timestamp and current["version_number"] == 5
            for status in ("pending", "in_progress", "cancelled"):
                response = await patch(context, resource, current, status=status)
                assert response.status_code == 409
                assert (
                    response.json()["code"]
                    == f"invalid_{'task' if resource == 'tasks' else 'commitment'}_transition"
                )
            stale = await patch(context, resource, initial, title="Stale")
            assert stale.status_code == 409 and stale.json()["code"] == "stale_work_version"
            no_change = await patch(context, resource, current, title=current["title"])
            assert no_change.status_code == 422 and no_change.json()["code"] == "no_work_changes"
            for values in ({"status": None}, {"title": None}, {"priority": None}, {}):
                assert (await patch(context, resource, current, **values)).status_code == 422
            cancelled = await create(
                context, resource, title="Cancelled", due_at="2020-01-01T12:00:00Z"
            )
            response = await patch(context, resource, cancelled, status="cancelled")
            assert response.status_code == 200 and response.json()[time_field] is None
            assert response.json()["is_overdue"] is False
            assert (
                await patch(context, resource, response.json(), status=terminal)
            ).status_code == 409
            assert (await detail(context, resource, initial))[time_field] == timestamp

    asyncio.run(run())


def test_nullable_fields_clear_and_naive_dates_rejected_without_changes() -> None:
    async def run() -> None:
        async with scenario() as context:
            invalid = await context.client.post(
                "/api/v1/tasks",
                headers=context.headers(),
                json={
                    "workspace_id": context.params["workspace_id"],
                    "title": "Naive schedule",
                    "scheduled_at": "2020-01-02T00:00:00",
                    "due_at": "2020-01-01T00:00:00Z",
                },
            )
            assert invalid.status_code == 422
            task = await create(
                context,
                "tasks",
                description="Details",
                assigned_to=str(context.users["assignee"].id),
                scheduled_at="2020-01-01T00:00:00Z",
                due_at="2020-01-02T00:00:00Z",
            )
            invalid = await patch(
                context, "tasks", task, due_at="2019-01-01T00:00:00", description="Should rollback"
            )
            assert invalid.status_code == 422 and await detail(context, "tasks", task) == task
            invalid = await patch(
                context,
                "tasks",
                task,
                scheduled_at="2099-01-01T00:00:00",
                description="Should rollback",
            )
            assert invalid.status_code == 422 and await detail(context, "tasks", task) == task
            cleared = await patch(
                context,
                "tasks",
                task,
                description=None,
                assigned_to=None,
                scheduled_at=None,
                due_at=None,
            )
            assert cleared.status_code == 200, cleared.text
            assert all(
                cleared.json()[name] is None
                for name in ("description", "assigned_to", "scheduled_at", "due_at")
            )
            assert cleared.json()["version_number"] == 2 and cleared.json()["is_overdue"] is False
            commitment = await create(
                context,
                "commitments",
                description="Details",
                committed_to="Partner",
                due_at="2020-01-02T00:00:00Z",
            )
            cleared = await patch(
                context, "commitments", commitment, description=None, committed_to=None, due_at=None
            )
            assert cleared.status_code == 200
            assert all(
                cleared.json()[name] is None for name in ("description", "committed_to", "due_at")
            )
            assert (
                await patch(context, "commitments", cleared.json(), owner_id=None)
            ).status_code == 422
            owner_change = await patch(
                context, "commitments", cleared.json(), owner_id=str(context.users["assignee"].id)
            )
            assert owner_change.status_code == 200
            assert (await detail(context, "commitments", commitment, actor="assignee"))[
                "can_change_status"
            ] is True

    asyncio.run(run())


def test_catch_up_scheduling_preserves_dates_overdue_and_linked_commitment_state() -> None:
    async def run() -> None:
        async with scenario() as context:
            due = "2020-01-01T09:00:00Z"
            scheduled = "2099-01-01T10:00:00Z"
            commitment = await create(context, "commitments", due_at=due)
            task = await create(context, "tasks", due_at=due, scheduled_at=scheduled)
            assert task["due_at"] == due and task["scheduled_at"] == scheduled
            assert task["status"] == "pending" and task["is_overdue"] is True
            assert await detail(context, "tasks", task) == task
            linked = await link(context, commitment, task)
            assert linked.status_code == 200, linked.text
            task = linked.json()
            commitment = await detail(context, "commitments", commitment)
            assert commitment["status"] == "pending" and commitment["fulfilled_at"] is None
            assert commitment["due_at"] == due and commitment["is_overdue"] is True

            rescheduled = "2099-02-02T11:30:00Z"
            response = await patch(context, "tasks", task, scheduled_at=rescheduled)
            assert response.status_code == 200, response.text
            current = response.json()
            assert current["version_number"] == task["version_number"] + 1
            assert current["due_at"] == due and current["scheduled_at"] == rescheduled
            assert current["is_overdue"] is True and current["status"] == "pending"
            assert current["commitment_id"] == commitment["id"]
            assert await detail(context, "tasks", current) == current
            assert await detail(context, "commitments", commitment) == commitment

            earlier_due = "2019-01-01T09:00:00Z"
            response = await patch(context, "tasks", current, due_at=earlier_due)
            assert response.status_code == 200, response.text
            current = response.json()
            assert current["due_at"] == earlier_due and current["scheduled_at"] == rescheduled
            assert current["is_overdue"] is True and current["status"] == "pending"
            assert await detail(context, "commitments", commitment) == commitment

            future_due = "2098-01-01T09:00:00Z"
            response = await patch(context, "tasks", current, due_at=future_due)
            assert response.status_code == 200, response.text
            current = response.json()
            assert current["due_at"] == future_due and current["scheduled_at"] == rescheduled
            assert current["is_overdue"] is False and current["status"] == "pending"
            assert await detail(context, "commitments", commitment) == commitment

            response = await patch(context, "tasks", current, due_at=due)
            assert response.status_code == 200, response.text
            current = response.json()
            assert current["due_at"] == due and current["scheduled_at"] == rescheduled
            assert current["is_overdue"] is True
            response = await patch(context, "tasks", current, status="completed")
            assert response.status_code == 200, response.text
            current = response.json()
            assert current["due_at"] == due and current["scheduled_at"] == rescheduled
            assert current["status"] == "completed" and current["completed_at"] is not None
            assert current["is_overdue"] is False and current["commitment_id"] == commitment["id"]
            assert await detail(context, "tasks", current) == current
            assert await detail(context, "commitments", commitment) == commitment

    asyncio.run(run())


def test_content_free_audits_include_scope_versions_actor_and_changed_field_names_only() -> None:
    async def run() -> None:
        async with scenario() as context:
            task = await create(context, "tasks", title="ConfidentialXYZ", description="PrivateABC")
            commitment = await create(context, "commitments", committed_to="SecretRecipientDEF")
            response = await patch(context, "tasks", task, description="ReplacementGHI")
            assert response.status_code == 200
            assert (await link(context, commitment, response.json())).status_code == 200
            async with context.factory() as session:
                events = list(
                    await session.scalars(select(AuditEvent).order_by(AuditEvent.created_at))
                )
                assert len(events) == 5
                for event in events:
                    assert event.actor_user_id == context.users["creator"].id
                    assert event.organization_id == context.workspaces["general"].organization_id
                    assert event.details["workspace_id"] == context.params["workspace_id"]
                    assert event.details["version_number"] >= 1
                    assert event.details["status"] == "pending"
                metadata = json.dumps([event.details for event in events])
                for secret in (
                    "ConfidentialXYZ",
                    "PrivateABC",
                    "SecretRecipientDEF",
                    "ReplacementGHI",
                ):
                    assert secret not in metadata
                assert any(
                    event.details.get("changed_fields") == ["description"] for event in events
                )
            assert (
                datetime.fromisoformat((await detail(context, "tasks", task))["updated_at"]).tzinfo
                == UTC
            )

    asyncio.run(run())
