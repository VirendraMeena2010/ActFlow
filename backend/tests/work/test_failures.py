from __future__ import annotations

import asyncio
import os
from uuid import UUID

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import CommitmentTask, Task
from app.db.models.audit_event import AuditEvent
from app.services.work import WorkService
from tests.work.scenario import create, detail, link, patch, scenario, unlink

pytestmark = pytest.mark.skipif(
    not os.environ.get("ACTFLOW_TEST_DATABASE_URL"),
    reason="Explicit isolated test database required",
)


@pytest.mark.parametrize("operation", ["create", "update", "link", "unlink"])
def test_commit_failure_rolls_back_every_part_of_the_operation(operation: str, monkeypatch) -> None:
    async def run() -> None:
        async with scenario() as context:
            task = await create(context, "tasks")
            commitment = await create(context, "commitments")
            if operation == "unlink":
                task = (await link(context, commitment, task)).json()
                commitment = await detail(context, "commitments", commitment)
            async with context.factory() as session:
                count = await session.scalar(select(func.count()).select_from(AuditEvent))
            rollbacks = 0
            original_rollback = AsyncSession.rollback

            async def fail_commit(self):
                raise SQLAlchemyError("Secret database parameters and content XYZ must not escape")

            async def track_rollback(self):
                nonlocal rollbacks
                rollbacks += 1
                await original_rollback(self)

            monkeypatch.setattr(AsyncSession, "commit", fail_commit)
            monkeypatch.setattr(AsyncSession, "rollback", track_rollback)
            if operation == "create":
                response = await context.client.post(
                    "/api/v1/tasks",
                    headers=context.headers(),
                    json={"workspace_id": context.params["workspace_id"], "title": "Uncommitted"},
                )
            elif operation == "update":
                response = await patch(
                    context, "tasks", task, status="completed", description="Uncommitted"
                )
            elif operation == "link":
                response = await link(context, commitment, task)
            else:
                response = await unlink(context, commitment, task)
            assert response.status_code == 503 and response.json()["code"] == "work_unavailable"
            assert "Secret" not in response.text and "XYZ" not in response.text
            assert rollbacks == 1
            assert await detail(context, "tasks", task) == task
            assert await detail(context, "commitments", commitment) == commitment
            async with context.factory() as session:
                assert await session.scalar(select(func.count()).select_from(Task)) == 1
                assert await session.scalar(select(func.count()).select_from(CommitmentTask)) == (
                    1 if operation == "unlink" else 0
                )
                assert await session.scalar(select(func.count()).select_from(AuditEvent)) == count
                assert (await session.get(Task, UUID(task["id"]))).completed_at is None

    asyncio.run(run())


@pytest.mark.parametrize("failure_boundary", ["authentication_read", "work_read", "rollback"])
def test_database_failures_are_redacted_at_work_route_boundaries(
    failure_boundary: str, monkeypatch
) -> None:
    async def run() -> None:
        async with scenario() as context:

            async def fail(*args, **kwargs):
                raise SQLAlchemyError("Private source text XYZ and connection password")

            if failure_boundary == "authentication_read":
                monkeypatch.setattr(AsyncSession, "execute", fail)
            else:
                monkeypatch.setattr(WorkService, "_workspace", fail)
                if failure_boundary == "rollback":
                    monkeypatch.setattr(AsyncSession, "rollback", fail)
            response = await context.client.get(
                "/api/v1/tasks", params=context.params, headers=context.headers()
            )
            assert response.status_code == 503
            assert response.json() == {
                "detail": "Work is temporarily unavailable. Please try again.",
                "code": "work_unavailable",
            }
            assert "XYZ" not in response.text and "password" not in response.text

    asyncio.run(run())
