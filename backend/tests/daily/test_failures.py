from __future__ import annotations

import asyncio
import json
import os
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from structlog.testing import capture_logs

from app.db.models import DailyWorkspace
from app.db.models.audit_event import AuditEvent
from app.services import daily
from tests.daily.helpers import daily_request, initialize
from tests.work.scenario import scenario

pytestmark = pytest.mark.skipif(
    not os.environ.get("ACTFLOW_TEST_DATABASE_URL"),
    reason="Explicit isolated test database required",
)


@pytest.mark.parametrize("boundary", ["commit", "audit", "rollback"])
def test_failed_initialization_commits_neither_day_nor_audit_and_can_be_retried(
    boundary: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def run() -> None:
        async with scenario() as context:
            original_audit = daily.record_audit_event
            original_rollback = AsyncSession.rollback
            rollbacks = 0

            async def fail(*_: Any, **__: Any) -> None:
                raise SQLAlchemyError("Synthetic private parameters XYZ and connection password")

            async def fail_audit(*args: Any, **kwargs: Any) -> None:
                await original_audit(*args, **kwargs)
                await fail()

            async def track_rollback(self: AsyncSession) -> None:
                nonlocal rollbacks
                rollbacks += 1
                if boundary == "rollback":
                    await fail()
                await original_rollback(self)

            with monkeypatch.context() as injection, capture_logs() as logs:
                injection.setattr(AsyncSession, "rollback", track_rollback)
                if boundary == "audit":
                    injection.setattr(daily, "record_audit_event", fail_audit)
                else:
                    injection.setattr(AsyncSession, "commit", fail)
                response = await daily_request(
                    context, "2026-11-07", method="POST", suffix="/initialize"
                )
            assert response.status_code == 503
            assert response.json() == {
                "detail": "Daily Workspace is temporarily unavailable. Please try again.",
                "code": "daily_workspace_unavailable",
            }
            assert rollbacks == 1
            assert "XYZ" not in response.text and "password" not in response.text
            assert "XYZ" not in json.dumps(logs) and "password" not in json.dumps(logs)
            async with context.factory() as session:
                assert await session.scalar(select(func.count()).select_from(DailyWorkspace)) == 0
                assert await session.scalar(select(func.count()).select_from(AuditEvent)) == 0
            day = await initialize(context, "2026-11-07")
            assert (await initialize(context, "2026-11-07"))["id"] == day["id"]
            async with context.factory() as session:
                assert await session.scalar(select(func.count()).select_from(DailyWorkspace)) == 1
                assert await session.scalar(select(func.count()).select_from(AuditEvent)) == 1

    asyncio.run(run())
