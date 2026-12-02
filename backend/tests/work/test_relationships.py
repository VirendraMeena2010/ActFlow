from __future__ import annotations

import asyncio
import os
from uuid import UUID

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError

from app.db.models import Commitment, CommitmentTask, Task
from app.db.models.audit_event import AuditEvent
from app.services.work import WorkService
from tests.work.scenario import archive, create, detail, link, patch, scenario, unlink

pytestmark = pytest.mark.skipif(
    not os.environ.get("ACTFLOW_TEST_DATABASE_URL"),
    reason="Explicit isolated test database required",
)


def test_many_tasks_one_commitment_and_independent_terminal_lifecycles() -> None:
    async def run() -> None:
        async with scenario() as context:
            commitment = await create(context, "commitments")
            tasks = [await create(context, "tasks", title=f"Task {index}") for index in range(3)]
            for index, task in enumerate(tasks):
                response = await link(context, commitment, task)
                assert response.status_code == 200, response.text
                tasks[index] = response.json()
                assert tasks[index]["commitment_id"] == commitment["id"]
                assert tasks[index]["version_number"] == 2
                commitment = await detail(context, "commitments", commitment)
                assert (
                    commitment["version_number"] == index + 2 and commitment["status"] == "pending"
                )
            completed = await patch(context, "tasks", tasks[0], status="completed")
            cancelled = await patch(context, "tasks", tasks[1], status="cancelled")
            assert completed.status_code == cancelled.status_code == 200
            before = [await detail(context, "tasks", task) for task in tasks]
            assert (await detail(context, "commitments", commitment)) == commitment
            fulfilled = await patch(context, "commitments", commitment, status="fulfilled")
            assert fulfilled.status_code == 200 and fulfilled.json()["fulfilled_at"] is not None
            assert [await detail(context, "tasks", task) for task in tasks] == before
            assert [task["status"] for task in before] == ["completed", "cancelled", "pending"]
            assert before[2]["completed_at"] is None and before[2]["version_number"] == 2
            ids = []
            for offset in range(4):
                response = await context.client.get(
                    f"/api/v1/commitments/{commitment['id']}/tasks",
                    headers=context.headers("member"),
                    params={**context.params, "limit": 1, "offset": offset},
                )
                assert response.status_code == 200 and response.json()["total"] == 3
                ids.extend(item["id"] for item in response.json()["items"])
            assert len(ids) == 3 and set(ids) == {task["id"] for task in tasks}

    asyncio.run(run())


def test_duplicate_links_two_versions_and_explicit_unlink_before_reparenting() -> None:
    async def run() -> None:
        async with scenario() as context:
            first = await create(context, "commitments", title="First")
            second = await create(context, "commitments", title="Second")
            initial = await create(context, "tasks")
            response = await link(context, first, initial)
            assert response.status_code == 200
            task = response.json()
            current = await detail(context, "commitments", first)
            assert current["version_number"] == task["version_number"] == 2
            assert (await link(context, first, initial)).json()["code"] == "stale_work_version"
            duplicate = await link(context, current, task)
            assert duplicate.status_code == 409 and duplicate.json()["code"] == "work_link_conflict"
            steal = await link(context, second, task)
            assert steal.status_code == 409 and steal.json()["code"] == "work_link_conflict"
            assert await detail(context, "commitments", second) == second
            assert (await unlink(context, second, task)).status_code == 409
            assert (await unlink(context, first, task)).json()["code"] == "stale_work_version"
            assert (await unlink(context, current, initial)).json()["code"] == "stale_work_version"
            assert await detail(context, "tasks", task) == task
            removed = await unlink(context, current, task)
            assert removed.status_code == 204 and removed.content == b""
            task = await detail(context, "tasks", task)
            current = await detail(context, "commitments", current)
            assert (
                task["commitment_id"] is None
                and task["version_number"] == current["version_number"] == 3
            )
            assert task["status"] == current["status"] == "pending"
            assert (await unlink(context, current, task)).status_code == 409
            reparented = await link(context, second, task)
            assert (
                reparented.status_code == 200 and reparented.json()["commitment_id"] == second["id"]
            )
            assert reparented.json()["version_number"] == 4
            assert (await detail(context, "commitments", second))["version_number"] == 2
            async with context.factory() as session:
                assert await session.scalar(select(func.count()).select_from(CommitmentTask)) == 1

    asyncio.run(run())


def test_both_sides_require_management_for_links_but_archive_manages_selected_row_only() -> None:
    async def run() -> None:
        async with scenario() as context:
            commitment = await create(
                context, "commitments", owner_id=str(context.users["assignee"].id)
            )
            task = await create(
                context, "tasks", actor="member", assigned_to=str(context.users["creator"].id)
            )
            for actor in ("creator", "member", "assignee"):
                response = await link(context, commitment, task, actor=actor)
                assert response.status_code == 403
            linked = await link(context, commitment, task, actor="admin")
            assert linked.status_code == 200
            task = linked.json()
            commitment = await detail(context, "commitments", commitment)
            for actor in ("creator", "member", "assignee"):
                assert (await unlink(context, commitment, task, actor=actor)).status_code == 403
            assert (await unlink(context, commitment, task, actor="owner")).status_code == 204
            task = await detail(context, "tasks", task)
            commitment = await detail(context, "commitments", commitment)
            assert (await link(context, commitment, task, actor="admin")).status_code == 200
            task = await detail(context, "tasks", task, actor="member")
            commitment = await detail(context, "commitments", commitment)
            assert (await archive(context, "tasks", task, actor="member")).status_code == 204
            remaining = await detail(context, "commitments", commitment)
            assert remaining["version_number"] == commitment["version_number"] + 1
            assert remaining["status"] == "pending" and remaining["fulfilled_at"] is None

    asyncio.run(run())


def test_cross_workspace_and_tenant_relationship_references_are_not_disclosed() -> None:
    async def run() -> None:
        async with scenario() as context:
            commitment = await create(context, "commitments")
            local = await create(context, "tasks")
            daily = await create(context, "tasks", workspace_id=str(context.workspaces["daily"].id))
            foreign = await create(
                context,
                "tasks",
                actor="outsider",
                workspace_id=str(context.workspaces["foreign"].id),
            )
            hidden = await create(
                context,
                "commitments",
                actor="outsider",
                workspace_id=str(context.workspaces["foreign"].id),
            )
            for task in (daily, foreign):
                response = await link(context, commitment, task)
                assert response.status_code == 404 and response.json()["code"] == "work_not_found"
                response = await unlink(context, commitment, task)
                assert response.status_code == 404
            assert (await link(context, hidden, local)).status_code == 404
            for path, values in (
                ("/api/v1/tasks", {"commitment_id": hidden["id"]}),
                ("/api/v1/commitments", {"task_id": daily["id"]}),
                (f"/api/v1/commitments/{hidden['id']}/tasks", {}),
            ):
                response = await context.client.get(
                    path, params={**context.params, **values}, headers=context.headers()
                )
                assert response.status_code == 404
            assert await detail(context, "commitments", commitment) == commitment
            assert await detail(context, "tasks", local) == local
            async with context.factory() as session:
                assert await session.scalar(select(func.count()).select_from(CommitmentTask)) == 0

    asyncio.run(run())


def test_task_archive_preserves_completed_record_parent_lifecycle_and_unrelated_work() -> None:
    async def run() -> None:
        async with scenario() as context:
            task = await create(context, "tasks")
            completed = await patch(context, "tasks", task, status="completed")
            task = completed.json()
            commitment = await create(context, "commitments")
            response = await link(context, commitment, task)
            task = response.json()
            commitment = await detail(context, "commitments", commitment)
            fulfilled = await patch(context, "commitments", commitment, status="fulfilled")
            commitment = fulfilled.json()
            unrelated = await create(context, "tasks", title="Unrelated")
            assert (await archive(context, "tasks", task)).status_code == 204
            parent = await detail(context, "commitments", commitment)
            assert (
                parent["status"] == "fulfilled"
                and parent["fulfilled_at"] == commitment["fulfilled_at"]
            )
            assert parent["version_number"] == commitment["version_number"] + 1
            assert await detail(context, "tasks", unrelated) == unrelated
            assert (await archive(context, "tasks", task)).status_code == 404
            response = await context.client.get(
                f"/api/v1/tasks/{task['id']}", params=context.params, headers=context.headers()
            )
            assert response.status_code == 404
            response = await context.client.get(
                "/api/v1/tasks", params=context.params, headers=context.headers()
            )
            assert [item["id"] for item in response.json()["items"]] == [unrelated["id"]]
            async with context.factory() as session:
                archived = await session.get(Task, UUID(task["id"]))
                assert archived is not None and archived.deleted_at is not None
                assert archived.version_number == task["version_number"] + 1
                assert (
                    archived.status == "completed"
                    and archived.completed_at.isoformat().replace("+00:00", "Z")
                    == task["completed_at"]
                )
                assert await session.scalar(select(func.count()).select_from(CommitmentTask)) == 0

    asyncio.run(run())


def test_commitment_archive_unlinks_all_tasks_without_finishing_or_archiving_them() -> None:
    async def run() -> None:
        async with scenario() as context:
            commitment = await create(context, "commitments")
            tasks = [
                await create(context, "tasks", actor="member", title=f"Task {index}")
                for index in range(2)
            ]
            for index, task in enumerate(tasks):
                response = await link(context, commitment, task, actor="admin")
                assert response.status_code == 200
                tasks[index] = response.json()
                commitment = await detail(context, "commitments", commitment)
            progress = await patch(context, "tasks", tasks[0], actor="member", status="in_progress")
            tasks[0] = progress.json()
            fulfilled = await patch(context, "commitments", commitment, status="fulfilled")
            commitment = fulfilled.json()
            unrelated = await create(context, "commitments", title="Unrelated")
            assert (await archive(context, "commitments", commitment)).status_code == 204
            for task in tasks:
                current = await detail(context, "tasks", task)
                assert current["commitment_id"] is None
                assert current["version_number"] == task["version_number"] + 1
                assert current["status"] == task["status"] and current["completed_at"] is None
            assert await detail(context, "commitments", unrelated) == unrelated
            for path in (
                f"/api/v1/commitments/{commitment['id']}",
                f"/api/v1/commitments/{commitment['id']}/tasks",
            ):
                response = await context.client.get(
                    path, params=context.params, headers=context.headers()
                )
                assert response.status_code == 404
            async with context.factory() as session:
                archived = await session.get(Commitment, UUID(commitment["id"]))
                assert archived is not None and archived.deleted_at is not None
                assert (
                    archived.status == "fulfilled"
                    and archived.version_number == commitment["version_number"] + 1
                )
                assert (
                    archived.fulfilled_at.isoformat().replace("+00:00", "Z")
                    == commitment["fulfilled_at"]
                )
                assert await session.scalar(select(func.count()).select_from(CommitmentTask)) == 0
                for task in tasks:
                    assert (await session.get(Task, UUID(task["id"]))).deleted_at is None

    asyncio.run(run())


@pytest.mark.parametrize("resource", ["tasks", "commitments"])
def test_archive_failure_rolls_back_links_counterpart_versions_and_audits(
    resource: str, monkeypatch
) -> None:
    async def run() -> None:
        async with scenario() as context:
            commitment = await create(context, "commitments")
            task = await create(context, "tasks")
            task = (await link(context, commitment, task)).json()
            commitment = await detail(context, "commitments", commitment)
            async with context.factory() as session:
                count = await session.scalar(select(func.count()).select_from(AuditEvent))
            original = WorkService._audit
            calls = 0

            async def fail_second_audit(self, *args, **kwargs):
                nonlocal calls
                calls += 1
                if calls == 2:
                    raise SQLAlchemyError(
                        "PrivateContentABC and database password must be redacted"
                    )
                await original(self, *args, **kwargs)

            monkeypatch.setattr(WorkService, "_audit", fail_second_audit)
            response = await archive(context, resource, task if resource == "tasks" else commitment)
            assert response.status_code == 503 and response.json()["code"] == "work_unavailable"
            assert "PrivateContentABC" not in response.text and "password" not in response.text
            assert await detail(context, "tasks", task) == task
            assert await detail(context, "commitments", commitment) == commitment
            async with context.factory() as session:
                assert await session.scalar(select(func.count()).select_from(CommitmentTask)) == 1
                assert await session.scalar(select(func.count()).select_from(AuditEvent)) == count
                assert (await session.get(Task, UUID(task["id"]))).deleted_at is None
                assert (await session.get(Commitment, UUID(commitment["id"]))).deleted_at is None

    asyncio.run(run())
