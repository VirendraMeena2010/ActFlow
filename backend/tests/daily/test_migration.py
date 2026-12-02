from __future__ import annotations

import asyncio
import os
from hashlib import sha256
from typing import Any

import pytest
from sqlalchemy import func, inspect, select, text

from app.db.models import (
    Commitment,
    CommitmentTask,
    Conversation,
    DailyWorkspace,
    LLMUsage,
    MemoryRecord,
    MemoryVersion,
    Message,
    Organization,
    OrganizationMembership,
    Task,
    User,
    Workspace,
)
from app.db.models.audit_event import AuditEvent
from tests.daily.helpers import initialize
from tests.daily.test_database import verify_daily_schema
from tests.work.scenario import Scenario, create, link, scenario
from tests.work.test_migration import change_revision

pytestmark = pytest.mark.skipif(
    not os.environ.get("ACTFLOW_TEST_DATABASE_URL"),
    reason="Explicit isolated test database required",
)
PROTECTED = (
    User,
    Organization,
    OrganizationMembership,
    Workspace,
    Conversation,
    Message,
    Task,
    Commitment,
    CommitmentTask,
    MemoryRecord,
    MemoryVersion,
    AuditEvent,
    LLMUsage,
)


async def protected_snapshot(context: Scenario) -> dict[str, list[dict[str, Any]]]:
    async with context.factory() as session:
        return {
            model.__tablename__: [
                dict(row)
                for row in (
                    await session.execute(select(model.__table__).order_by(model.id))
                ).mappings()
            ]
            for model in PROTECTED
        }


def test_daily_downgrade_to_work_head_and_reupgrade_preserve_all_existing_records_and_links() -> (
    None
):
    async def run() -> None:
        async with scenario() as context:
            task = await create(context, "tasks")
            commitment = await create(context, "commitments")
            assert (await link(context, commitment, task)).status_code == 200
            original_day = await initialize(context, "2026-11-07")
            content = "Authoritative memory survives the Daily Workspace migration."
            async with context.factory() as session:
                memory = MemoryRecord(
                    organization_id=context.workspaces["general"].organization_id,
                    workspace_id=context.workspaces["general"].id,
                    created_by=context.users["creator"].id,
                    scope="workspace",
                    memory_type="business_knowledge",
                    content=content,
                    content_hash=sha256(content.encode()).hexdigest(),
                    source_type="user_input",
                    source_reference=str(context.users["creator"].id),
                )
                session.add(memory)
                await session.flush()
                session.add(
                    MemoryVersion(
                        memory_record_id=memory.id,
                        version_number=1,
                        content_snapshot=content,
                        change_type="created",
                        changed_by=context.users["creator"].id,
                    )
                )
                await session.commit()
            before = await protected_snapshot(context)
            async with context.engine.begin() as connection:
                await connection.run_sync(change_revision, "a7b9d3e5f1c2", downgrade=True)
                names = set(await connection.run_sync(lambda conn: inspect(conn).get_table_names()))
                assert "daily_workspaces" not in names
                assert {model.__tablename__ for model in PROTECTED} <= names
                workspace_keys = await connection.run_sync(
                    lambda conn: inspect(conn).get_unique_constraints("workspaces")
                )
                assert "uq_workspaces_id_organization_type" not in {
                    key["name"] for key in workspace_keys
                }
            assert await protected_snapshot(context) == before
            async with context.factory() as session:
                assert (
                    await session.scalar(text("SELECT version_num FROM alembic_version"))
                    == "a7b9d3e5f1c2"
                )
            async with context.engine.begin() as connection:
                await connection.run_sync(change_revision, "head", downgrade=False)
                await connection.run_sync(verify_daily_schema)
            assert await protected_snapshot(context) == before
            async with context.factory() as session:
                assert (
                    await session.scalar(text("SELECT version_num FROM alembic_version"))
                    == "b8c1d4e6f2a3"
                )
                assert await session.scalar(select(func.count()).select_from(DailyWorkspace)) == 0
            day = await initialize(context, "2026-11-07")
            assert day["id"] != original_day["id"]
            after = await protected_snapshot(context)
            assert {key: value for key, value in after.items() if key != "audit_events"} == {
                key: value for key, value in before.items() if key != "audit_events"
            }
            assert len(after["audit_events"]) == len(before["audit_events"]) + 1

    asyncio.run(run())
