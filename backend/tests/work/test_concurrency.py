from __future__ import annotations

import asyncio
import os
from uuid import UUID

import pytest
from sqlalchemy import func, select

from app.db.models import Commitment, CommitmentTask, Task
from app.db.models.audit_event import AuditEvent
from tests.work.scenario import archive, create, detail, link, patch, scenario, unlink

pytestmark = pytest.mark.skipif(
    not os.environ.get("ACTFLOW_TEST_DATABASE_URL"),
    reason="Explicit isolated test database required",
)


def test_concurrent_updates_with_one_expected_version_have_one_winner() -> None:
    async def run() -> None:
        async with scenario() as context:
            task = await create(context, "tasks")
            responses = await asyncio.wait_for(
                asyncio.gather(
                    patch(context, "tasks", task, title="First change"),
                    patch(context, "tasks", task, title="Second change"),
                ),
                timeout=15,
            )
            assert sorted(response.status_code for response in responses) == [200, 409]
            winner = next(response.json() for response in responses if response.status_code == 200)
            loser = next(response.json() for response in responses if response.status_code == 409)
            assert loser["code"] == "stale_work_version"
            assert await detail(context, "tasks", task) == winner
            assert winner["version_number"] == 2
            async with context.factory() as session:
                assert await session.scalar(select(func.count()).select_from(AuditEvent)) == 2

    asyncio.run(run())


@pytest.mark.parametrize("same_commitment", [False, True])
def test_concurrent_links_never_duplicate_or_steal_a_task(same_commitment: bool) -> None:
    async def run() -> None:
        async with scenario() as context:
            task = await create(context, "tasks")
            first = await create(context, "commitments", title="First")
            second = (
                first if same_commitment else await create(context, "commitments", title="Second")
            )
            responses = await asyncio.wait_for(
                asyncio.gather(link(context, first, task), link(context, second, task)), timeout=15
            )
            assert sorted(response.status_code for response in responses) == [200, 409]
            winner = next(response.json() for response in responses if response.status_code == 200)
            assert await detail(context, "tasks", task) == winner
            assert winner["version_number"] == 2 and winner["status"] == "pending"
            for commitment in (first, second):
                current = await detail(context, "commitments", commitment)
                assert current["version_number"] == (
                    2 if current["id"] == winner["commitment_id"] else 1
                )
                assert current["status"] == "pending" and current["fulfilled_at"] is None
            async with context.factory() as session:
                assert await session.scalar(select(func.count()).select_from(CommitmentTask)) == 1
                assert await session.scalar(select(func.count()).select_from(AuditEvent)) == (
                    4 if same_commitment else 5
                )

    asyncio.run(run())


def test_concurrent_task_and_commitment_archives_share_lock_order_without_deadlock() -> None:
    async def run() -> None:
        async with scenario() as context:
            task = await create(context, "tasks")
            commitment = await create(context, "commitments")
            task = (await link(context, commitment, task)).json()
            commitment = await detail(context, "commitments", commitment)
            responses = await asyncio.wait_for(
                asyncio.gather(
                    archive(context, "tasks", task), archive(context, "commitments", commitment)
                ),
                timeout=15,
            )
            assert sorted(response.status_code for response in responses) == [204, 409]
            async with context.factory() as session:
                current_task = await session.get(Task, UUID(task["id"]))
                current_commitment = await session.get(Commitment, UUID(commitment["id"]))
                assert (current_task.deleted_at is None) != (current_commitment.deleted_at is None)
                assert current_task.version_number == current_commitment.version_number == 3
                assert current_task.status == current_commitment.status == "pending"
                assert current_task.completed_at is None and current_commitment.fulfilled_at is None
                assert await session.scalar(select(func.count()).select_from(CommitmentTask)) == 0

    asyncio.run(run())


def test_link_racing_task_archive_cannot_leave_an_archived_task_linked() -> None:
    async def run() -> None:
        async with scenario() as context:
            task = await create(context, "tasks")
            commitment = await create(context, "commitments")
            responses = await asyncio.wait_for(
                asyncio.gather(link(context, commitment, task), archive(context, "tasks", task)),
                timeout=15,
            )
            assert [response.status_code for response in responses] in ([200, 409], [404, 204])
            async with context.factory() as session:
                current_task = await session.get(Task, UUID(task["id"]))
                current_commitment = await session.get(Commitment, UUID(commitment["id"]))
                count = await session.scalar(select(func.count()).select_from(CommitmentTask))
                assert current_task.version_number == 2 and current_task.status == "pending"
                if current_task.deleted_at is not None:
                    assert count == 0 and current_commitment.version_number == 1
                else:
                    assert count == 1 and current_commitment.version_number == 2

    asyncio.run(run())


def test_unlink_racing_task_completion_never_loses_versions_or_changes_commitment_status() -> None:
    async def run() -> None:
        async with scenario() as context:
            task = await create(context, "tasks")
            commitment = await create(context, "commitments")
            task = (await link(context, commitment, task)).json()
            commitment = await detail(context, "commitments", commitment)
            responses = await asyncio.wait_for(
                asyncio.gather(
                    unlink(context, commitment, task),
                    patch(context, "tasks", task, status="completed"),
                ),
                timeout=15,
            )
            assert sorted(response.status_code for response in responses) in (
                [204, 409],
                [200, 409],
            )
            current_task = await detail(context, "tasks", task)
            parent = await detail(context, "commitments", commitment)
            assert current_task["version_number"] == 3 and parent["status"] == "pending"
            if responses[0].status_code == 204:
                assert current_task["commitment_id"] is None and current_task["status"] == "pending"
                assert parent["version_number"] == 3
            else:
                assert (
                    current_task["commitment_id"] == parent["id"]
                    and current_task["status"] == "completed"
                )
                assert current_task["completed_at"] is not None and parent["version_number"] == 2
            assert parent["fulfilled_at"] is None

    asyncio.run(run())
