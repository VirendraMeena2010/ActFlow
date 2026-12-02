from __future__ import annotations

import asyncio
import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import CheckConstraint, UniqueConstraint, inspect, select, text
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.db.models import MemoryRecord, MemoryVersion, Organization, User, Workspace
from tests.database import isolated_database

pytestmark = pytest.mark.skipif(
    not os.environ.get("ACTFLOW_TEST_DATABASE_URL"),
    reason="Explicit isolated test database required",
)


def change_revision(connection: Connection, revision: str, *, downgrade: bool) -> None:
    config = Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))
    config.attributes["connection"] = connection
    config.attributes["version_table_schema"] = connection.scalar(text("SELECT current_schema()"))
    if downgrade:
        command.downgrade(config, revision)
    else:
        command.upgrade(config, revision)


def verify_new_schema(connection: Connection) -> None:
    schema = connection.scalar(text("SELECT current_schema()"))
    assert isinstance(schema, str) and schema.startswith("actflow_test_")
    inspector = inspect(connection)
    for model in (MemoryRecord, MemoryVersion):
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
        actual_indexes = {
            index["name"]: index
            for index in inspector.get_indexes(table.name, schema=schema)
            if not index.get("duplicates_constraint")
        }
        assert set(actual_indexes) == {index.name for index in table.indexes}
        actual_checks = {
            constraint["name"]
            for constraint in inspector.get_check_constraints(table.name, schema=schema)
        }
        expected_checks = {
            constraint.name
            for constraint in table.constraints
            if isinstance(constraint, CheckConstraint)
        }
        assert actual_checks == expected_checks
        actual_unique = {
            constraint["name"]
            for constraint in inspector.get_unique_constraints(table.name, schema=schema)
        }
        assert actual_unique == {
            constraint.name
            for constraint in table.constraints
            if isinstance(constraint, UniqueConstraint)
        }
    search_column = {
        column["name"]: column for column in inspector.get_columns("memory_records", schema=schema)
    }["search_document"]
    assert search_column["computed"]["persisted"] is True
    indexes = {
        index["name"]: index for index in inspector.get_indexes("memory_records", schema=schema)
    }
    assert indexes["ix_memory_search_document"]["dialect_options"]["postgresql_using"] == "gin"
    assert (
        indexes["uq_memory_active_content"]["dialect_options"]["postgresql_nulls_not_distinct"]
        is True
    )
    keys = inspector.get_foreign_keys("memory_records", schema=schema)
    workspace_key = next(key for key in keys if key["name"] == "fk_memory_workspace_organization")
    assert workspace_key["constrained_columns"] == ["workspace_id", "organization_id"]
    assert workspace_key["referred_columns"] == ["id", "organization_id"]
    assert workspace_key["options"]["ondelete"] == "CASCADE"


def test_memory_migration_matches_models_and_preserves_foundations_on_roundtrip() -> None:
    async def run() -> None:
        async with isolated_database(migrate=True) as engine:
            async with engine.connect() as connection:
                await connection.run_sync(verify_new_schema)
            factory = async_sessionmaker(engine, expire_on_commit=False)
            async with factory() as session:
                user = User(
                    email="migration@example.com",
                    display_name="Migration",
                    password_hash="test-only",
                )
                organization = Organization(
                    name="Existing data", slug="existing-data", timezone="UTC"
                )
                session.add_all([user, organization])
                await session.flush()
                workspace = Workspace(
                    organization_id=organization.id,
                    workspace_type="general",
                    name="Preserved workspace",
                    created_by=user.id,
                )
                session.add(workspace)
                await session.commit()
                user_id, organization_id, workspace_id = user.id, organization.id, workspace.id
            async with engine.begin() as connection:
                await connection.run_sync(change_revision, "e4c7b1d5f6a8", downgrade=True)
            async with factory() as session:
                assert await session.get(User, user_id) is not None
                assert await session.get(Organization, organization_id) is not None
                assert await session.get(Workspace, workspace_id) is not None
                assert (
                    await session.scalar(text("SELECT version_num FROM alembic_version"))
                    == "e4c7b1d5f6a8"
                )
            async with engine.begin() as connection:
                await connection.run_sync(change_revision, "head", downgrade=False)
                await connection.run_sync(verify_new_schema)
            async with factory() as session:
                assert (
                    await session.scalar(select(User.email).where(User.id == user_id))
                    == "migration@example.com"
                )
                assert (
                    await session.scalar(select(Workspace.name).where(Workspace.id == workspace_id))
                    == "Preserved workspace"
                )

    asyncio.run(run())
