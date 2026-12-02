from __future__ import annotations

import ipaddress
import os
import re
import uuid
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from alembic import command
from alembic.config import Config
from sqlalchemy import Sequence, event
from sqlalchemy.engine import URL, Connection, Engine, make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

if TYPE_CHECKING:
    from fastapi import FastAPI

DATABASE_URL_ENV = "ACTFLOW_TEST_DATABASE_URL"
EXPECTED_SERVER_ADDRESS_ENV = "ACTFLOW_TEST_EXPECTED_SERVER_ADDRESS"
EXPECTED_SYSTEM_IDENTIFIER_ENV = "ACTFLOW_TEST_EXPECTED_SYSTEM_IDENTIFIER"
_SCHEMA_NAME = re.compile(r"actflow_test_[0-9a-f]{32}\Z")
_OWNER_MARKER = re.compile(r"actflow-test-owner:[0-9a-f]{32}\Z")
_INSPECT_CONNECTION = """
SELECT current_database() AS database_name, d.oid AS database_oid,
       current_user AS current_user_name, session_user AS session_user_name,
       pg_catalog.host(pg_catalog.inet_server_addr()) AS server_host,
       pg_catalog.inet_server_port() AS server_port,
       pg_catalog.current_schema() AS current_schema_name,
       pg_catalog.current_schemas(false) AS schemas,
       pg_catalog.current_setting('search_path') AS search_path,
       n.oid AS schema_oid,
       pg_catalog.pg_get_userbyid(n.nspowner) AS schema_owner,
       pg_catalog.obj_description(n.oid, 'pg_namespace') AS schema_marker
FROM pg_catalog.pg_database AS d
LEFT JOIN pg_catalog.pg_namespace AS n ON n.nspname = $1
WHERE d.datname = current_database()
"""


class UnsafeTestDatabaseError(RuntimeError):
    """The database target or schema cannot be proven safe for this test."""


@dataclass(frozen=True)
class ServerBinding:
    address: str
    system_identifier: str


def _parse_server_binding(address: str, system_identifier: str) -> ServerBinding:
    try:
        parsed_address = ipaddress.ip_address(address)
    except ValueError:
        raise UnsafeTestDatabaseError("Expected server address must be one literal IP.") from None
    if parsed_address.is_unspecified or parsed_address.is_multicast:
        raise UnsafeTestDatabaseError("Expected server address must identify one server.")
    if (
        not re.fullmatch(r"[1-9][0-9]{0,19}", system_identifier)
        or int(system_identifier) > 2**64 - 1
    ):
        raise UnsafeTestDatabaseError(
            "Expected cluster system identifier must be a positive uint64."
        )
    return ServerBinding(str(parsed_address), system_identifier)


def _expected_server_binding() -> ServerBinding | None:
    address = os.environ.get(EXPECTED_SERVER_ADDRESS_ENV)
    identifier = os.environ.get(EXPECTED_SYSTEM_IDENTIFIER_ENV)
    if address is None and identifier is None:
        return None
    if not address or not identifier:
        raise UnsafeTestDatabaseError(
            "Expected server address and system identifier require a pair."
        )
    return _parse_server_binding(address, identifier)


def _inspection_query(binding: ServerBinding | None) -> str:
    if binding is None:
        return _INSPECT_CONNECTION
    return _INSPECT_CONNECTION.replace(
        "d.oid AS database_oid,",
        "d.oid AS database_oid,\n"
        "       (SELECT system_identifier::text FROM pg_catalog.pg_control_system()) "
        "AS system_identifier,",
    )


@dataclass
class _SchemaLease:
    name: str
    marker: str
    oid: int | None = None
    database_oid: int | None = None
    closed: bool = False


def _loopback_address(host: object) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    if not isinstance(host, str):
        return None
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return None
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        address = address.ipv4_mapped
    return address if address.is_loopback else None


def _test_database_url() -> URL:
    raw_url = os.environ.get(DATABASE_URL_ENV)
    if not raw_url:
        raise UnsafeTestDatabaseError(
            f"Set {DATABASE_URL_ENV} explicitly to a local test database."
        )
    try:
        url = make_url(raw_url)
        port = url.port if url.port is not None else 5432
    except (ArgumentError, ValueError, TypeError):
        raise UnsafeTestDatabaseError("Invalid test database URL.") from None
    if url.drivername not in {"postgresql", "postgresql+asyncpg"}:
        raise UnsafeTestDatabaseError("Database tests require PostgreSQL with asyncpg.")
    if url.host is None or (
        url.host.lower() != "localhost" and _loopback_address(url.host) is None
    ):
        raise UnsafeTestDatabaseError(
            "Database tests require an explicit loopback PostgreSQL host."
        )
    if (
        not url.username
        or not url.database
        or url.database in {"postgres", "template0", "template1"}
    ):
        raise UnsafeTestDatabaseError("Specify a user and a non-maintenance test database name.")
    if not 0 < port <= 65535 or url.query:
        raise UnsafeTestDatabaseError(
            "Use a valid local port and no connection URL query overrides."
        )
    return url.set(drivername="postgresql+asyncpg", port=port)


def _verify_connection(
    row: Mapping[Any, Any],
    url: URL,
    lease: _SchemaLease,
    *,
    schema_exists: bool,
    binding: ServerBinding | None = None,
) -> None:
    if lease.closed:
        raise UnsafeTestDatabaseError("The isolated database context has already closed.")
    if not _SCHEMA_NAME.fullmatch(lease.name) or not _OWNER_MARKER.fullmatch(lease.marker):
        raise UnsafeTestDatabaseError(
            "Refusing an invalid generated schema name or ownership marker."
        )
    if row["database_name"] != url.database or row["server_port"] != url.port:
        raise UnsafeTestDatabaseError(
            "The actual PostgreSQL database or port differs from the URL."
        )
    if binding is not None:
        if (
            row["server_host"] != binding.address
            or row.get("system_identifier") != binding.system_identifier
        ):
            raise UnsafeTestDatabaseError(
                "The actual server differs from the verified cluster binding."
            )
    else:
        actual_address = _loopback_address(row["server_host"])
        if actual_address is None or (
            url.host is not None
            and url.host.lower() != "localhost"
            and actual_address != _loopback_address(url.host)
        ):
            raise UnsafeTestDatabaseError(
                "The actual PostgreSQL host differs from the local target."
            )
    if row["session_user_name"] != url.username or row["current_user_name"] != url.username:
        raise UnsafeTestDatabaseError("The actual PostgreSQL role differs from the URL.")
    database_oid = row["database_oid"]
    if not isinstance(database_oid, int) or database_oid <= 0:
        raise UnsafeTestDatabaseError("Cannot establish the actual database identity.")
    if lease.database_oid is not None and database_oid != lease.database_oid:
        raise UnsafeTestDatabaseError("The database identity changed during the test.")
    expected_schemas = [lease.name, "pg_catalog"] if schema_exists else ["pg_catalog"]
    if (
        row["search_path"] != f"{lease.name}, pg_catalog"
        or row["schemas"] != expected_schemas
        or row["current_schema_name"] != expected_schemas[0]
    ):
        raise UnsafeTestDatabaseError(
            "The connection is not scoped exclusively to the test schema."
        )
    if schema_exists:
        if (
            not isinstance(row["schema_oid"], int)
            or row["schema_oid"] <= 0
            or row["schema_owner"] != url.username
            or row["schema_marker"] != lease.marker
            or (lease.oid is not None and row["schema_oid"] != lease.oid)
        ):
            raise UnsafeTestDatabaseError(
                "Refusing a schema whose exact ownership cannot be verified."
            )
    elif row["schema_oid"] is not None:
        raise UnsafeTestDatabaseError("Refusing to reuse an existing schema.")
    lease.database_oid = database_oid


def _create_tables(connection: Connection, schema: str) -> None:
    from app.db import Base

    if Base.metadata.schema not in (None, schema):
        raise UnsafeTestDatabaseError("ORM metadata specifies a schema outside the test schema.")
    for table in Base.metadata.tables.values():
        if table.schema not in (None, schema):
            raise UnsafeTestDatabaseError(
                "An ORM table specifies a schema outside the test schema."
            )
        for column in table.columns:
            if getattr(column.type, "schema", None) not in (None, schema):
                raise UnsafeTestDatabaseError(
                    "An ORM type specifies a schema outside the test schema."
                )
            if isinstance(column.default, Sequence) and column.default.schema not in (None, schema):
                raise UnsafeTestDatabaseError("An ORM sequence specifies an external schema.")
            if any(key.column.table.schema not in (None, schema) for key in column.foreign_keys):
                raise UnsafeTestDatabaseError("An ORM foreign key references an external schema.")
    Base.metadata.create_all(connection)


def _apply_migrations(connection: Connection, schema: str) -> None:
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.attributes["connection"] = connection
    config.attributes["version_table_schema"] = schema

    def refuse_new_connection(*_: Any, **__: Any) -> None:
        raise UnsafeTestDatabaseError("Alembic must use the supplied isolated connection.")

    # A migration environment that ignores the supplied connection must fail closed.
    event.listen(Engine, "do_connect", refuse_new_connection)
    try:
        command.upgrade(config, "head")
    finally:
        event.remove(Engine, "do_connect", refuse_new_connection)


@asynccontextmanager
async def isolated_database(*, migrate: bool = False) -> AsyncIterator[AsyncEngine]:
    """Yield an engine in a unique owned schema on ACTFLOW_TEST_DATABASE_URL.

    The URL must name a local PostgreSQL test database explicitly. No database is
    created or reset. migrate=True upgrades Alembic using the same scoped connection;
    otherwise ORM tables are created. Only the verified owned schema is removed.
    An explicit address/system-identifier pair can pin a verified local Docker
    service behind NAT; without that pair the strict native loopback checks remain.
    """
    url = _test_database_url()
    binding = _expected_server_binding()
    inspection_query = _inspection_query(binding)
    lease = _SchemaLease(
        name=f"actflow_test_{uuid.uuid4().hex}",
        marker=f"actflow-test-owner:{uuid.uuid4().hex}",
    )
    engine = create_async_engine(
        url,
        echo=False,
        poolclass=NullPool,
        connect_args={
            "timeout": 5,
            "server_settings": {
                "search_path": f"{lease.name}, pg_catalog",
                "lock_timeout": "5s",
                "statement_timeout": "30s",
            },
        },
        execution_options={"schema_translate_map": {None: lease.name}},
    )

    def verify_new_connection(dbapi_connection: Any, _: Any) -> None:
        row = dbapi_connection.run_async(
            lambda driver: driver.fetchrow(inspection_query, lease.name)
        )
        _verify_connection(row, url, lease, schema_exists=lease.oid is not None, binding=binding)

    try:
        event.listen(engine.sync_engine, "connect", verify_new_connection)
        async with engine.begin() as connection:
            row = (
                (await connection.exec_driver_sql(inspection_query, (lease.name,))).mappings().one()
            )
            _verify_connection(row, url, lease, schema_exists=False, binding=binding)
            await connection.exec_driver_sql(f'CREATE SCHEMA "{lease.name}"')
            await connection.exec_driver_sql(
                f"COMMENT ON SCHEMA \"{lease.name}\" IS '{lease.marker}'"
            )
            row = (
                (await connection.exec_driver_sql(inspection_query, (lease.name,))).mappings().one()
            )
            _verify_connection(row, url, lease, schema_exists=True, binding=binding)
            schema_oid = row["schema_oid"]
        lease.oid = schema_oid
        async with engine.begin() as connection:
            row = (
                (await connection.exec_driver_sql(inspection_query, (lease.name,))).mappings().one()
            )
            _verify_connection(row, url, lease, schema_exists=True, binding=binding)
            await connection.run_sync(_apply_migrations if migrate else _create_tables, lease.name)
        yield engine
    finally:
        try:
            if lease.oid is not None:
                async with engine.begin() as connection:
                    row = (
                        (await connection.exec_driver_sql(inspection_query, (lease.name,)))
                        .mappings()
                        .one()
                    )
                    _verify_connection(row, url, lease, schema_exists=True, binding=binding)
                    await connection.exec_driver_sql(f'DROP SCHEMA "{lease.name}" CASCADE')
        finally:
            lease.closed = True
            await engine.dispose()


def bind_database(app: FastAPI, engine: AsyncEngine) -> FastAPI:
    """Route this test application's database sessions through the isolated engine."""
    from app.db import get_db_session

    factory = async_sessionmaker(engine, expire_on_commit=False)

    async def scoped_session() -> AsyncIterator[AsyncSession]:
        async with factory() as session:
            yield session

    app.dependency_overrides[get_db_session] = scoped_session
    return app
