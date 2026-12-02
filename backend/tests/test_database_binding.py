"""Opt-in live checks of an explicitly proven cluster, never an inferred database."""

from __future__ import annotations

import asyncio
import os

import pytest

from tests.database import (
    DATABASE_URL_ENV,
    EXPECTED_SERVER_ADDRESS_ENV,
    EXPECTED_SYSTEM_IDENTIFIER_ENV,
    UnsafeTestDatabaseError,
    isolated_database,
)

pytestmark = pytest.mark.skipif(
    not all(
        os.environ.get(key)
        for key in (DATABASE_URL_ENV, EXPECTED_SERVER_ADDRESS_ENV, EXPECTED_SYSTEM_IDENTIFIER_ENV)
    ),
    reason="Explicit database URL and paired cluster proof required for live binding checks.",
)


def test_bound_migration_and_independent_connections_are_owned_and_cleaned() -> None:
    async def run() -> None:
        async with isolated_database(migrate=True) as engine:
            schema = engine.sync_engine.get_execution_options()["schema_translate_map"][None]
            for _ in range(2):
                async with engine.connect() as connection:
                    assert (
                        await connection.exec_driver_sql("SELECT current_schema()")
                    ).scalar_one() == schema
                    assert (
                        await connection.exec_driver_sql("SELECT version_num FROM alembic_version")
                    ).scalar_one()
        async with isolated_database() as engine:
            async with engine.connect() as connection:
                assert (
                    await connection.exec_driver_sql(
                        "SELECT count(*) FROM pg_catalog.pg_namespace WHERE nspname = $1", (schema,)
                    )
                ).scalar_one() == 0

    asyncio.run(run())


@pytest.mark.parametrize("mismatched_field", ["address", "system_identifier"])
def test_wrong_cluster_binding_fails_closed_before_schema_mutation(
    monkeypatch, mismatched_field
) -> None:
    if mismatched_field == "address":
        actual = os.environ[EXPECTED_SERVER_ADDRESS_ENV]
        monkeypatch.setenv(
            EXPECTED_SERVER_ADDRESS_ENV, "127.0.0.2" if actual != "127.0.0.2" else "127.0.0.1"
        )
    else:
        actual = os.environ[EXPECTED_SYSTEM_IDENTIFIER_ENV]
        monkeypatch.setenv(EXPECTED_SYSTEM_IDENTIFIER_ENV, "1" if actual != "1" else "2")

    async def run() -> None:
        async with isolated_database():
            pytest.fail("A different server binding must never create a schema.")

    with pytest.raises(UnsafeTestDatabaseError, match="cluster binding"):
        asyncio.run(run())
