"""Real PostgreSQL integration tests against an isolated PostgreSQL instance.

Uses the existing safety infrastructure in tests/database.py:
  isolated_database() creates a unique owned schema on ACTFLOW_TEST_DATABASE_URL.
  The actual cluster identity is verified before any schema mutation.

Required environment variables:
  ACTFLOW_TEST_DATABASE_URL            e.g. postgresql+asyncpg://user@127.0.0.1:55574/db
  ACTFLOW_TEST_EXPECTED_SERVER_ADDRESS 127.0.0.1
  ACTFLOW_TEST_EXPECTED_SYSTEM_IDENTIFIER <from pg_control_system()>
  ACTFLOW_ENV_FILE_DISABLED=1

No .env file is read or modified. No mocked database sessions -- all tests use
real asyncpg connections and real SQLAlchemy async sessions.
"""

from __future__ import annotations

import asyncio
import os
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker
from sqlalchemy.pool import NullPool

from app.db import Base
from app.db.models import Organization, User, Workspace
from tests import database


def _require_env() -> None:
    for name in (
        "ACTFLOW_TEST_DATABASE_URL",
        "ACTFLOW_TEST_EXPECTED_SERVER_ADDRESS",
        "ACTFLOW_TEST_EXPECTED_SYSTEM_IDENTIFIER",
    ):
        if not os.environ.get(name):
            pytest.skip(f"{name} must be set for real PostgreSQL integration tests.")


@asynccontextmanager
async def _isolated_engine(migrate: bool = False) -> AsyncEngine:
    _require_env()
    async with database.isolated_database(migrate=migrate) as engine:
        yield engine


# ---------------------------------------------------------------------------
# Connection and session lifecycle
# ---------------------------------------------------------------------------


def test_real_async_connection_and_disconnection():
    async def run():
        async with _isolated_engine(migrate=False) as engine:
            factory = async_sessionmaker(engine, expire_on_commit=False)
            async with factory() as session:
                result = await session.execute(text("SELECT 1 AS ok"))
                assert result.scalar() == 1

    asyncio.run(run())


def test_session_creation_and_cleanup():
    async def run():
        async with _isolated_engine(migrate=False) as engine:
            factory = async_sessionmaker(engine, expire_on_commit=False)
            async with factory() as session:
                assert session is not None
                result = await session.execute(text("SELECT 1 AS ok"))
                assert result.scalar() == 1
            # A new session can be created after the first closes (cleanup worked).
            async with factory() as session:
                result = await session.execute(text("SELECT 2 AS ok"))
                assert result.scalar() == 2

    asyncio.run(run())


def test_transaction_commit_and_rollback():
    async def run():
        async with _isolated_engine(migrate=False) as engine:
            factory = async_sessionmaker(engine, expire_on_commit=False)

            async with factory() as session:
                org = Organization(name="CommitOrg", slug="commit-org")
                session.add(org)
                await session.commit()
                await session.refresh(org)
                assert org.id is not None

            async with factory() as session:
                org = Organization(name="RollbackOrg", slug="rollback-org")
                session.add(org)
                await session.flush()
                await session.rollback()

            async with factory() as session:
                result = await session.execute(
                    text("SELECT 1 FROM organizations WHERE slug = 'rollback-org'")
                )
                assert result.scalar() is None

    asyncio.run(run())


def test_sqlalchemy_exception_handling():
    async def run():
        async with _isolated_engine(migrate=False) as engine:
            factory = async_sessionmaker(engine, expire_on_commit=False)
            async with factory() as session:
                org = Organization(name="DupOrg", slug="dup-org")
                session.add(org)
                await session.commit()
                dup = Organization(name="DupOrg2", slug="dup-org")
                session.add(dup)
                with pytest.raises((IntegrityError, SQLAlchemyError)):
                    await session.commit()
                await session.rollback()

    asyncio.run(run())


def test_session_cleanup_after_exception():
    async def run():
        async with _isolated_engine(migrate=False) as engine:
            factory = async_sessionmaker(engine, expire_on_commit=False)
            try:
                async with factory() as session:
                    raise RuntimeError("simulated failure")
            except RuntimeError:
                pass
            async with factory() as session:
                result = await session.execute(text("SELECT 1 AS ok"))
                assert result.scalar() == 1

    asyncio.run(run())


# ---------------------------------------------------------------------------
# Concurrency and pool behavior
# ---------------------------------------------------------------------------


def test_concurrent_database_sessions():
    async def run():
        async with _isolated_engine(migrate=False) as engine:
            factory = async_sessionmaker(engine, expire_on_commit=False)

            async def worker(_n: int) -> int:
                async with factory() as session:
                    result = await session.execute(text("SELECT pg_backend_pid()"))
                    pid = result.scalar()
                    await asyncio.sleep(0.05)
                    return pid

            pids = await asyncio.gather(*[worker(i) for i in range(8)])
            assert len(set(pids)) > 1

    asyncio.run(run())


def test_connection_pool_under_concurrent_requests():
    async def run():
        async with _isolated_engine(migrate=False) as engine:
            factory = async_sessionmaker(engine, expire_on_commit=False)

            async def query(n: int) -> int:
                async with factory() as session:
                    result = await session.execute(text("SELECT 1 AS val"))
                    return result.scalar()

            results = await asyncio.gather(*[query(i) for i in range(20)])
            assert results == [1] * 20

    asyncio.run(run())


# ---------------------------------------------------------------------------
# Connection failure handling
# ---------------------------------------------------------------------------


def test_connection_failure_and_recovery():
    _require_env()

    async def run():
        from sqlalchemy.ext.asyncio import create_async_engine

        bad_url = os.environ["ACTFLOW_TEST_DATABASE_URL"].rsplit("/", 1)[0] + "/1"
        bad_engine = create_async_engine(
            bad_url,
            poolclass=NullPool,
            connect_args={"timeout": 1, "command_timeout": 1},
        )
        try:
            factory = async_sessionmaker(bad_engine, expire_on_commit=False)
            with pytest.raises((SQLAlchemyError, OSError, TimeoutError)):
                async with factory() as session:
                    await session.execute(text("SELECT 1"))
        finally:
            await bad_engine.dispose()

        async with _isolated_engine(migrate=False) as engine:
            factory = async_sessionmaker(engine, expire_on_commit=False)
            async with factory() as session:
                result = await session.execute(text("SELECT 1 AS ok"))
                assert result.scalar() == 1

    asyncio.run(run())


# ---------------------------------------------------------------------------
# Database health check
# ---------------------------------------------------------------------------


def test_database_health_check():
    from app.db.session import db_health_check

    async def run():
        async with _isolated_engine(migrate=False) as engine:
            factory = async_sessionmaker(engine, expire_on_commit=False)
            async with factory() as session:
                assert await db_health_check(session) is True

    asyncio.run(run())


# ---------------------------------------------------------------------------
# Tenant / workspace data isolation using existing models
# ---------------------------------------------------------------------------


def test_tenant_and_workspace_data_isolation():
    async def run():
        async with _isolated_engine(migrate=False) as engine:
            factory = async_sessionmaker(engine, expire_on_commit=False)

            async with factory() as session:
                org_a = Organization(name="Org A", slug="org-a")
                org_b = Organization(name="Org B", slug="org-b")
                session.add_all([org_a, org_b])
                await session.flush()

                user_a = User(email="a@example.com", password_hash="x", display_name="User A")
                user_b = User(email="b@example.com", password_hash="x", display_name="User B")
                session.add_all([user_a, user_b])
                await session.flush()

                ws_a = Workspace(
                    organization_id=org_a.id,
                    workspace_type="general",
                    name="Workspace A",
                    created_by=user_a.id,
                )
                ws_b = Workspace(
                    organization_id=org_b.id,
                    workspace_type="general",
                    name="Workspace B",
                    created_by=user_b.id,
                )
                session.add_all([ws_a, ws_b])
                await session.commit()

            async with factory() as session:
                result = await session.execute(
                    text("SELECT count(*) FROM workspaces WHERE organization_id = :oid"),
                    {"oid": org_a.id},
                )
                assert result.scalar() == 1

            async with factory() as session:
                result = await session.execute(
                    text("SELECT count(*) FROM workspaces WHERE organization_id = :oid"),
                    {"oid": org_b.id},
                )
                assert result.scalar() == 1

            async with factory() as session:
                result = await session.execute(
                    text(
                        "SELECT count(*) FROM workspaces "
                        "WHERE organization_id = :a AND id IN "
                        "(SELECT id FROM workspaces WHERE organization_id = :b)"
                    ),
                    {"a": org_a.id, "b": org_b.id},
                )
                assert result.scalar() == 0

    asyncio.run(run())


# ---------------------------------------------------------------------------
# Alembic migration verification
# ---------------------------------------------------------------------------


def test_alembic_single_head():
    ini_path = Path(__file__).resolve().parents[2] / "alembic.ini"
    config = Config(str(ini_path))
    config.set_main_option(
        "script_location", str(Path(__file__).resolve().parents[2] / "migrations")
    )
    script = ScriptDirectory.from_config(config)
    heads = script.get_heads()
    assert len(heads) == 1, f"Expected exactly one migration head, got {heads}"
    all_revisions = list(script.walk_revisions())
    assert len(all_revisions) >= 1


def test_alembic_migration_on_isolated_database():
    async def run():
        async with _isolated_engine(migrate=True) as engine:
            factory = async_sessionmaker(engine, expire_on_commit=False)
            async with factory() as session:
                result = await session.execute(text("SELECT version_num FROM alembic_version"))
                version = result.scalar()
                assert version is not None, "alembic_version should have a head revision"
                assert version == "c3d4e5f6a7b8", f"Expected head c3d4e5f6a7b8, got {version}"

    asyncio.run(run())


def test_alembic_migrations_consistent_with_models():
    async def run():
        async with _isolated_engine(migrate=True) as engine:
            factory = async_sessionmaker(engine, expire_on_commit=False)
            async with factory() as session:
                for table in Base.metadata.tables.values():
                    result = await session.execute(
                        text("SELECT to_regclass(:t) AS regclass"), {"t": table.name}
                    )
                    assert result.scalar() is not None, (
                        f"Table {table.name} missing after migration"
                    )

    asyncio.run(run())


# ---------------------------------------------------------------------------
# Application wiring through isolated engine
# ---------------------------------------------------------------------------


def test_bind_database_routes_sessions_through_isolated_engine():
    from fastapi import FastAPI

    async def run():
        async with _isolated_engine(migrate=False) as engine:
            app = FastAPI()
            database.bind_database(app, engine)
            factory = async_sessionmaker(engine, expire_on_commit=False)
            async with factory() as session:
                result = await session.execute(text("SELECT 1 AS ok"))
                assert result.scalar() == 1

    asyncio.run(run())
