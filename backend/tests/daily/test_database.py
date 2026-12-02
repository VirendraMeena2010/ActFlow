from __future__ import annotations

import asyncio
import os
from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import CheckConstraint, UniqueConstraint, func, insert, inspect, select, update
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError

from app.db.models import DailyWorkspace, Workspace
from tests.work.scenario import scenario

pytestmark = pytest.mark.skipif(
    not os.environ.get("ACTFLOW_TEST_DATABASE_URL"),
    reason="Explicit isolated test database required",
)


def verify_daily_schema(connection: Connection) -> None:
    schema = connection.exec_driver_sql("SELECT current_schema()").scalar_one()
    assert isinstance(schema, str) and schema.startswith("actflow_test_")
    inspector = inspect(connection)
    table = DailyWorkspace.__table__
    columns = {
        column["name"]: column for column in inspector.get_columns(table.name, schema=schema)
    }
    assert set(columns) == set(table.columns.keys())
    for column in table.columns:
        assert columns[column.name]["nullable"] == column.nullable
        assert columns[column.name]["type"].compile(
            dialect=connection.dialect
        ) == column.type.compile(dialect=connection.dialect)
    assert inspector.get_pk_constraint(table.name, schema=schema)["constrained_columns"] == ["id"]
    assert {key["name"] for key in inspector.get_check_constraints(table.name, schema=schema)} == {
        key.name for key in table.constraints if isinstance(key, CheckConstraint)
    }
    assert {
        (key["name"], tuple(key["column_names"]))
        for key in inspector.get_unique_constraints(table.name, schema=schema)
    } == {
        (key.name, tuple(key.columns.keys()))
        for key in table.constraints
        if isinstance(key, UniqueConstraint)
    }
    assert {
        (index["name"], tuple(index["column_names"]), bool(index["unique"]))
        for index in inspector.get_indexes(table.name, schema=schema)
        if not index.get("duplicates_constraint")
    } == {(index.name, tuple(index.columns.keys()), bool(index.unique)) for index in table.indexes}
    actual_fks = inspector.get_foreign_keys(table.name, schema=schema)
    assert {
        (
            tuple(key["constrained_columns"]),
            key["referred_table"],
            tuple(key["referred_columns"]),
            key["options"].get("ondelete"),
        )
        for key in actual_fks
    } == {
        (
            tuple(key.column_keys),
            next(iter(key.elements)).column.table.name,
            tuple(element.column.name for element in key.elements),
            key.ondelete,
        )
        for key in table.foreign_key_constraints
    }
    assert all(key["referred_schema"] in (None, schema) for key in actual_fks)
    scoped = next(key for key in actual_fks if key["name"] == "fk_daily_workspaces_workspace_scope")
    assert scoped["constrained_columns"] == ["workspace_id", "organization_id", "workspace_type"]
    assert scoped["referred_columns"] == ["id", "organization_id", "workspace_type"]
    workspace_unique = {
        key["name"]: key["column_names"]
        for key in inspector.get_unique_constraints("workspaces", schema=schema)
    }
    assert workspace_unique["uq_workspaces_id_organization"] == ["id", "organization_id"]
    assert workspace_unique["uq_workspaces_id_organization_type"] == [
        "id",
        "organization_id",
        "workspace_type",
    ]


def test_migrated_daily_schema_matches_orm_types_indexes_and_scope_constraints() -> None:
    async def run() -> None:
        async with scenario() as context:
            async with context.engine.connect() as connection:
                await connection.run_sync(verify_daily_schema)
                assert (
                    await connection.exec_driver_sql("SELECT version_num FROM alembic_version")
                ).scalar_one() == "b8c1d4e6f2a3"

    asyncio.run(run())


def test_database_rejects_invalid_type_scope_uniqueness_and_bounds_with_transaction_rollback() -> (
    None
):
    async def run() -> None:
        async with scenario() as context:
            start = datetime(2026, 11, 7, tzinfo=UTC)
            values = {
                "id": uuid4(),
                "organization_id": context.workspaces["daily"].organization_id,
                "workspace_id": context.workspaces["daily"].id,
                "workspace_type": "daily",
                "user_id": context.users["creator"].id,
                "operational_date": start.date(),
                "timezone": "UTC",
                "day_start_at": start,
                "day_end_at": start + timedelta(days=1),
                "initialized_at": start,
            }
            async with context.factory() as session:
                await session.execute(insert(DailyWorkspace).values(**values))
                await session.commit()
            invalid = [
                ({"operational_date": start.date()}, "23505"),
                ({"workspace_id": context.workspaces["general"].id}, "23503"),
                ({"organization_id": context.workspaces["foreign"].organization_id}, "23503"),
                (
                    {"workspace_id": context.workspaces["general"].id, "workspace_type": "general"},
                    "23514",
                ),
                ({"user_id": uuid4()}, "23503"),
                ({"workspace_id": uuid4()}, "23503"),
                ({"day_end_at": start + timedelta(days=1)}, "23514"),
                ({"day_end_at": start}, "23514"),
                ({"timezone": ""}, "23514"),
                ({"timezone": "x" * 65}, "22001"),
            ]
            invalid.extend(
                ({field: None}, "23502")
                for field in (
                    "operational_date",
                    "timezone",
                    "day_start_at",
                    "day_end_at",
                    "initialized_at",
                    "user_id",
                )
            )
            for changes, state in invalid:
                async with context.factory() as session:
                    with pytest.raises(DBAPIError) as error:
                        await session.execute(
                            insert(DailyWorkspace).values(
                                **{
                                    **values,
                                    "id": uuid4(),
                                    "operational_date": date(2026, 11, 8),
                                    "day_start_at": start + timedelta(days=1),
                                    "day_end_at": start + timedelta(days=2),
                                    **changes,
                                }
                            )
                        )
                    assert error.value.orig.sqlstate == state
                    await session.rollback()
            for changes in (
                {"workspace_type": "general"},
                {"organization_id": context.workspaces["foreign"].organization_id},
            ):
                async with context.factory() as session:
                    with pytest.raises(DBAPIError) as error:
                        await session.execute(
                            update(Workspace)
                            .where(Workspace.id == context.workspaces["daily"].id)
                            .values(**changes)
                        )
                    assert error.value.orig.sqlstate == "23503"
                    await session.rollback()
            async with context.factory() as session:
                assert await session.scalar(select(func.count()).select_from(DailyWorkspace)) == 1
                record = await session.get(DailyWorkspace, values["id"])
                assert record is not None and record.operational_date == start.date()
                assert record.day_start_at == start and record.day_end_at == start + timedelta(
                    days=1
                )

    asyncio.run(run())
