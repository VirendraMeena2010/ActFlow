from __future__ import annotations

import asyncio
import os
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import CheckConstraint, UniqueConstraint, delete, func, insert, inspect, select
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.db.models import Commitment, CommitmentTask, Task, User
from tests.work.scenario import create, link, scenario

pytestmark = pytest.mark.skipif(
    not os.environ.get("ACTFLOW_TEST_DATABASE_URL"),
    reason="Explicit isolated test database required",
)


def verify_work_schema(connection: Connection) -> None:
    schema = connection.exec_driver_sql("SELECT current_schema()").scalar_one()
    assert isinstance(schema, str) and schema.startswith("actflow_test_")
    inspector = inspect(connection)
    for model in (Task, Commitment, CommitmentTask):
        table = model.__table__
        columns = {
            column["name"]: column for column in inspector.get_columns(table.name, schema=schema)
        }
        assert set(columns) == set(table.columns.keys())
        for column in table.columns:
            assert columns[column.name]["nullable"] == column.nullable
            assert columns[column.name]["type"].compile(
                dialect=connection.dialect
            ) == column.type.compile(dialect=connection.dialect)
        checks = {
            constraint["name"]
            for constraint in inspector.get_check_constraints(table.name, schema=schema)
        }
        assert checks == {
            constraint.name
            for constraint in table.constraints
            if isinstance(constraint, CheckConstraint)
        }
        if model is Task:
            assert "ck_tasks_schedule" not in checks
        unique = {
            constraint["name"]
            for constraint in inspector.get_unique_constraints(table.name, schema=schema)
        }
        assert unique == {
            constraint.name
            for constraint in table.constraints
            if isinstance(constraint, UniqueConstraint)
        }
        indexes = {
            index["name"]
            for index in inspector.get_indexes(table.name, schema=schema)
            if not index.get("duplicates_constraint")
        }
        assert indexes == {index.name for index in table.indexes}
        actual_fks = {
            (
                tuple(key["constrained_columns"]),
                key["referred_table"],
                tuple(key["referred_columns"]),
                key["options"].get("ondelete"),
            )
            for key in inspector.get_foreign_keys(table.name, schema=schema)
        }
        expected_fks = {
            (
                tuple(key.column_keys),
                next(iter(key.elements)).column.table.name,
                tuple(element.column.name for element in key.elements),
                key.ondelete,
            )
            for key in table.foreign_key_constraints
        }
        assert actual_fks == expected_fks
    workspace_unique = inspector.get_unique_constraints("workspaces", schema=schema)
    assert any(key["name"] == "uq_workspaces_id_organization" for key in workspace_unique)


def test_migrated_work_tables_match_models_and_foreign_key_policies() -> None:
    async def run() -> None:
        async with scenario() as context:
            async with context.engine.connect() as connection:
                await connection.run_sync(verify_work_schema)
                expected_head = ScriptDirectory.from_config(
                    Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))
                ).get_current_head()
                assert (
                    await connection.exec_driver_sql("SELECT version_num FROM alembic_version")
                ).scalar_one() == expected_head

    asyncio.run(run())


@pytest.mark.parametrize("model", [Task, Commitment])
def test_database_status_timestamp_bounds_versions_and_workspace_constraints(model) -> None:
    async def run() -> None:
        async with scenario() as context:
            now = datetime.now(UTC)
            values = {
                "organization_id": context.workspaces["general"].organization_id,
                "workspace_id": context.workspaces["general"].id,
                "created_by": context.users["creator"].id,
                "title": "Valid",
                "source_type": "user_input",
                "source_reference": str(context.users["creator"].id),
            }
            if model is Commitment:
                values["owner_id"] = context.users["creator"].id
            terminal = "completed" if model is Task else "fulfilled"
            time_field = "completed_at" if model is Task else "fulfilled_at"
            invalid = [
                {"status": "overdue"},
                {"status": terminal, time_field: None},
                {"status": "pending", time_field: now},
                {"status": "cancelled", time_field: now},
                {"priority": "important"},
                {"version_number": 0},
                {"title": "   "},
                {"description": "x" * 4001},
                {"source_type": "ai"},
                {"source_type": "conversation", "source_reference": None},
                {"organization_id": context.workspaces["foreign"].organization_id},
            ]
            if model is Commitment:
                invalid.extend(({"owner_id": None}, {"committed_to": "x" * 241}))
            for changes in invalid:
                async with context.factory() as session:
                    with pytest.raises(DBAPIError) as error:
                        await session.execute(insert(model).values(**{**values, **changes}))
                    expected_state = (
                        "22001"
                        if "committed_to" in changes
                        else "23502"
                        if "owner_id" in changes
                        else "23503"
                        if "organization_id" in changes
                        else "23514"
                    )
                    assert error.value.orig.sqlstate == expected_state
                    await session.rollback()
            async with context.factory() as session:
                assert await session.scalar(select(func.count()).select_from(model)) == 0
                if model is Task:
                    due = datetime(2020, 1, 1, tzinfo=UTC)
                    scheduled = datetime(2099, 1, 1, tzinfo=UTC)
                    task = Task(**values, due_at=due, scheduled_at=scheduled)
                    session.add(task)
                    await session.commit()
                    await session.refresh(task)
                    assert task.due_at == due and task.scheduled_at == scheduled
                    assert task.status == "pending" and task.completed_at is None

    asyncio.run(run())


def test_database_link_cardinality_and_both_composite_scope_constraints() -> None:
    async def run() -> None:
        async with scenario() as context:
            task = await create(context, "tasks")
            unlinked_task = await create(context, "tasks", title="Unlinked task")
            local = await create(context, "commitments")
            daily = await create(
                context, "commitments", workspace_id=str(context.workspaces["daily"].id)
            )
            assert (await link(context, local, task)).status_code == 200
            values = {
                "organization_id": context.workspaces["general"].organization_id,
                "workspace_id": context.workspaces["general"].id,
                "task_id": UUID(unlinked_task["id"]),
                "commitment_id": UUID(local["id"]),
            }
            for changes in (
                {"task_id": UUID(task["id"])},
                {"commitment_id": UUID(daily["id"])},
                {
                    "workspace_id": context.workspaces["daily"].id,
                    "commitment_id": UUID(daily["id"]),
                },
                {"organization_id": context.workspaces["foreign"].organization_id},
            ):
                async with context.factory() as session:
                    with pytest.raises(IntegrityError) as error:
                        await session.execute(
                            insert(CommitmentTask).values(**{**values, **changes})
                        )
                    assert error.value.orig.sqlstate == (
                        "23505" if "task_id" in changes else "23503"
                    )
                    await session.rollback()
            async with context.factory() as session:
                assert await session.scalar(select(func.count()).select_from(CommitmentTask)) == 1

    asyncio.run(run())


def test_creator_and_commitment_owner_restrict_deletion_while_task_assignee_can_null() -> None:
    async def run() -> None:
        async with scenario() as context:
            task = await create(context, "tasks", assigned_to=str(context.users["assignee"].id))
            await create(context, "commitments", owner_id=str(context.users["member"].id))
            for actor in ("creator", "member"):
                async with context.factory() as session:
                    with pytest.raises(IntegrityError):
                        await session.execute(
                            delete(User).where(User.id == context.users[actor].id)
                        )
                    await session.rollback()
            async with context.factory() as session:
                await session.execute(delete(User).where(User.id == context.users["assignee"].id))
                await session.commit()
            async with context.factory() as session:
                record = await session.get(Task, UUID(task["id"]))
                assert record is not None and record.assigned_to is None
                assert record.deleted_at is None and record.status == "pending"
                assert await session.get(User, context.users["creator"].id) is not None
                assert await session.get(User, context.users["member"].id) is not None

    asyncio.run(run())
