from __future__ import annotations

import asyncio
import os
from hashlib import sha256
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import func, inspect, select, text
from sqlalchemy.engine import Connection

from app.db.models import (
    Commitment,
    CommitmentTask,
    Conversation,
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
from tests.work.scenario import create, link, scenario
from tests.work.test_database import verify_work_schema

pytestmark = pytest.mark.skipif(
    not os.environ.get("ACTFLOW_TEST_DATABASE_URL"),
    reason="Explicit isolated test database required",
)


def change_revision(connection: Connection, revision: str, *, downgrade: bool) -> None:
    schema = connection.exec_driver_sql("SELECT current_schema()").scalar_one()
    assert isinstance(schema, str) and schema.startswith("actflow_test_")
    config = Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))
    config.attributes["connection"] = connection
    config.attributes["version_table_schema"] = schema
    if downgrade:
        command.downgrade(config, revision)
    else:
        command.upgrade(config, revision)


def test_work_migration_roundtrip_preserves_memory_and_foundations() -> None:
    async def run() -> None:
        async with scenario() as context:
            task = await create(context, "tasks")
            commitment = await create(context, "commitments")
            assert (await link(context, commitment, task)).status_code == 200
            content = "Existing authoritative memory is preserved across the work migration."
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
                usage = LLMUsage(
                    request_id="preserved-fixture-no-provider-call",
                    organization_id=context.workspaces["general"].organization_id,
                    workspace_id=context.workspaces["general"].id,
                    provider="test-double",
                    model="no-model-call",
                    task_type="general_chat",
                    status="success",
                    input_tokens=1,
                    output_tokens=1,
                    total_tokens=2,
                )
                session.add_all([memory, usage])
                await session.flush()
                version = MemoryVersion(
                    memory_record_id=memory.id,
                    version_number=1,
                    content_snapshot=content,
                    change_type="created",
                    changed_by=context.users["creator"].id,
                )
                session.add(version)
                await session.commit()
                memory_id, version_id, usage_id = memory.id, version.id, usage.id
            protected = (
                User,
                Organization,
                OrganizationMembership,
                Workspace,
                Conversation,
                Message,
                LLMUsage,
                AuditEvent,
                MemoryRecord,
                MemoryVersion,
            )
            async with context.factory() as session:
                counts = {
                    model: await session.scalar(select(func.count()).select_from(model))
                    for model in protected
                }
            async with context.engine.begin() as connection:
                await connection.run_sync(change_revision, "f6a8c2d4e9b1", downgrade=True)
                names = await connection.run_sync(lambda conn: inspect(conn).get_table_names())
                assert not {"tasks", "commitments", "commitment_tasks"} & set(names)
            for upgraded in (False, True):
                if upgraded:
                    async with context.engine.begin() as connection:
                        await connection.run_sync(change_revision, "a7b9d3e5f1c2", downgrade=False)
                        await connection.run_sync(verify_work_schema)
                async with context.factory() as session:
                    expected_revision = "a7b9d3e5f1c2" if upgraded else "f6a8c2d4e9b1"
                    assert (
                        await session.scalar(text("SELECT version_num FROM alembic_version"))
                        == expected_revision
                    )
                    assert {
                        model: await session.scalar(select(func.count()).select_from(model))
                        for model in protected
                    } == counts
                    assert (await session.get(MemoryRecord, memory_id)).content == content
                    assert (
                        await session.get(MemoryVersion, version_id)
                    ).content_snapshot == content
                    assert (
                        await session.get(LLMUsage, usage_id)
                    ).request_id == "preserved-fixture-no-provider-call"
                    assert (
                        await session.get(User, context.users["creator"].id)
                    ).email == "creator@example.test"
                    assert (
                        await session.get(Message, context.messages["own"])
                    ).content == "Maybe we should send a proposal to someone next month."
                    if upgraded:
                        for model in (Task, Commitment, CommitmentTask):
                            assert (
                                await session.scalar(select(func.count()).select_from(model)) == 0
                            )

    asyncio.run(run())
