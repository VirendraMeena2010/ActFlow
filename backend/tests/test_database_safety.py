from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from typing import Any
from unittest.mock import MagicMock, Mock

import pytest
from fastapi import FastAPI
from sqlalchemy import Column, Enum, Integer, MetaData, Sequence, Table, create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.pool import NullPool

from app.db import Base, get_db_session
from tests import database
from tests.database import UnsafeTestDatabaseError

_URL = "postgresql+asyncpg://test_user@127.0.0.1:55439/fresh_test_db"
_SCHEMA = "actflow_test_" + "a" * 32
_MARKER = "actflow-test-owner:" + "b" * 32
_SYSTEM_IDENTIFIER = "7705392031989266556"


@pytest.fixture(autouse=True)
def clear_ci_binding_for_native_unit_fixtures(monkeypatch):
    monkeypatch.delenv(database.EXPECTED_SERVER_ADDRESS_ENV, raising=False)
    monkeypatch.delenv(database.EXPECTED_SYSTEM_IDENTIFIER_ENV, raising=False)


def _row(schema: str = _SCHEMA, marker: str = _MARKER, *, exists: bool = True):
    return {
        "database_name": "fresh_test_db",
        "database_oid": 123,
        "current_user_name": "test_user",
        "session_user_name": "test_user",
        "server_host": "127.0.0.1",
        "server_port": 55439,
        "current_schema_name": schema if exists else "pg_catalog",
        "schemas": [schema, "pg_catalog"] if exists else ["pg_catalog"],
        "search_path": f"{schema}, pg_catalog",
        "schema_oid": 456 if exists else None,
        "schema_owner": "test_user" if exists else None,
        "schema_marker": marker if exists else None,
    }


def test_explicit_test_url_is_required_without_falling_back(monkeypatch):
    monkeypatch.delenv(database.DATABASE_URL_ENV, raising=False)
    monkeypatch.setenv("DATABASE_URL", _URL)
    create_engine = Mock(side_effect=AssertionError("No engine should be created."))
    monkeypatch.setattr(database, "create_async_engine", create_engine)

    async def run():
        async with database.isolated_database():
            pytest.fail("Missing explicit test URL must be rejected.")

    with pytest.raises(UnsafeTestDatabaseError, match=database.DATABASE_URL_ENV):
        asyncio.run(run())
    create_engine.assert_not_called()


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "[::1]"])
def test_url_accepts_explicit_local_database_on_arbitrary_port(monkeypatch, host):
    monkeypatch.setenv(
        database.DATABASE_URL_ENV, f"postgresql://test_user@{host}:55439/fresh_test_db"
    )
    url = database._test_database_url()
    assert url.drivername == "postgresql+asyncpg"
    assert url.database == "fresh_test_db"
    assert url.port == 55439


@pytest.mark.parametrize(
    "url",
    [
        "",
        "not-a-url",
        "sqlite+aiosqlite:///:memory:",
        "postgresql+asyncpg://test_user@remote.example:5432/fresh_test_db",
        "postgresql+asyncpg://test_user@localhost.example:5432/fresh_test_db",
        "postgresql+asyncpg://test_user@/fresh_test_db",
        "postgresql+asyncpg://127.0.0.1/fresh_test_db",
        "postgresql+asyncpg://test_user@127.0.0.1/",
        "postgresql+asyncpg://test_user@127.0.0.1/postgres",
        "postgresql+asyncpg://test_user@127.0.0.1/template0",
        "postgresql+asyncpg://test_user@127.0.0.1/template1",
        "postgresql+asyncpg://test_user@127.0.0.1:0/fresh_test_db",
        "postgresql+asyncpg://test_user@127.0.0.1:65536/fresh_test_db",
        "postgresql+asyncpg://test_user@127.0.0.1:invalid/fresh_test_db",
        _URL + "?host=remote.example",
        _URL + "?options=-csearch_path%3Dpublic",
    ],
)
def test_unsafe_or_incomplete_urls_are_rejected(monkeypatch, url):
    monkeypatch.setenv(database.DATABASE_URL_ENV, url)
    with pytest.raises(UnsafeTestDatabaseError):
        database._test_database_url()


def test_actual_identity_is_verified_before_schema_creation():
    lease = database._SchemaLease(_SCHEMA, _MARKER)
    database._verify_connection(_row(exists=False), make_url(_URL), lease, schema_exists=False)
    assert lease.database_oid == 123


def test_native_inspection_does_not_require_cluster_control_access():
    assert database._expected_server_binding() is None
    assert "pg_control_system" not in database._inspection_query(None)
    binding = database.ServerBinding("127.0.0.1", _SYSTEM_IDENTIFIER)
    assert "pg_catalog.pg_control_system()" in database._inspection_query(binding)


@pytest.mark.parametrize(
    ("address", "identifier"),
    [
        ("172.18.0.2", None),
        (None, _SYSTEM_IDENTIFIER),
        ("", _SYSTEM_IDENTIFIER),
        ("172.18.0.2", ""),
        ("172.18.0.2/32", _SYSTEM_IDENTIFIER),
        ("postgres", _SYSTEM_IDENTIFIER),
        ("0.0.0.0", _SYSTEM_IDENTIFIER),
        ("224.0.0.1", _SYSTEM_IDENTIFIER),
        ("172.18.0.2", "0"),
        ("172.18.0.2", "01"),
        ("172.18.0.2", "-1"),
        ("172.18.0.2", "1;SELECT 1"),
        ("172.18.0.2", str(2**64)),
    ],
)
def test_partial_or_malformed_binding_fails_before_engine_creation(
    monkeypatch, address, identifier
):
    monkeypatch.setenv(database.DATABASE_URL_ENV, _URL)
    if address is not None:
        monkeypatch.setenv(database.EXPECTED_SERVER_ADDRESS_ENV, address)
    if identifier is not None:
        monkeypatch.setenv(database.EXPECTED_SYSTEM_IDENTIFIER_ENV, identifier)
    create_engine = Mock(side_effect=AssertionError("No engine should be created."))
    monkeypatch.setattr(database, "create_async_engine", create_engine)

    async def run():
        async with database.isolated_database():
            pytest.fail("Unverified binding must be rejected.")

    with pytest.raises(UnsafeTestDatabaseError):
        asyncio.run(run())
    create_engine.assert_not_called()


def test_ci_environment_or_private_address_alone_never_relaxes_native_guard(monkeypatch):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    row = {**_row(exists=False), "server_host": "172.18.0.2"}
    with pytest.raises(UnsafeTestDatabaseError, match="host differs"):
        database._verify_connection(
            row, make_url(_URL), database._SchemaLease(_SCHEMA, _MARKER), schema_exists=False
        )


def test_exact_ip_and_cluster_pair_can_bind_a_forwarded_server(monkeypatch):
    monkeypatch.setenv(database.EXPECTED_SERVER_ADDRESS_ENV, "172.18.0.2")
    monkeypatch.setenv(database.EXPECTED_SYSTEM_IDENTIFIER_ENV, _SYSTEM_IDENTIFIER)
    binding = database._expected_server_binding()
    assert binding == database.ServerBinding("172.18.0.2", _SYSTEM_IDENTIFIER)
    row = {
        **_row(exists=False),
        "server_host": "172.18.0.2",
        "system_identifier": _SYSTEM_IDENTIFIER,
    }
    lease = database._SchemaLease(_SCHEMA, _MARKER)
    database._verify_connection(row, make_url(_URL), lease, schema_exists=False, binding=binding)
    assert lease.database_oid == 123


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("server_host", "172.18.0.3"),
        ("system_identifier", "7705392031989266557"),
        ("system_identifier", None),
        ("database_name", "different_database"),
        ("database_oid", 999),
        ("server_port", 5432),
        ("schema_marker", "not-this-test"),
        ("schemas", [_SCHEMA, "public", "pg_catalog"]),
    ],
)
def test_explicit_cluster_binding_preserves_all_other_identity_and_schema_guards(field, value):
    binding = database.ServerBinding("172.18.0.2", _SYSTEM_IDENTIFIER)
    row = {
        **_row(),
        "server_host": binding.address,
        "system_identifier": binding.system_identifier,
        field: value,
    }
    with pytest.raises(UnsafeTestDatabaseError):
        database._verify_connection(
            row,
            make_url(_URL),
            database._SchemaLease(_SCHEMA, _MARKER, oid=456, database_oid=123),
            schema_exists=True,
            binding=binding,
        )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("database_name", "different_database"),
        ("database_oid", 999),
        ("server_host", "192.0.2.1"),
        ("server_host", "127.0.0.2"),
        ("server_host", "127.0.0.1/32"),
        ("server_host", None),
        ("server_port", 5432),
        ("current_user_name", "different_role"),
        ("session_user_name", "different_role"),
        ("current_schema_name", "public"),
        ("schemas", [_SCHEMA, "public", "pg_catalog"]),
        ("search_path", f"{_SCHEMA}, public"),
        ("schema_oid", None),
        ("schema_oid", 999),
        ("schema_owner", "different_role"),
        ("schema_marker", "unowned"),
    ],
)
def test_changed_target_scope_or_ownership_is_rejected(field, value):
    lease = database._SchemaLease(_SCHEMA, _MARKER, oid=456, database_oid=123)
    row = {**_row(), field: value}
    with pytest.raises(UnsafeTestDatabaseError):
        database._verify_connection(row, make_url(_URL), lease, schema_exists=True)


@pytest.mark.parametrize("name", ["public", "pg_catalog", _SCHEMA + '";DROP SCHEMA public;--'])
def test_non_generated_schema_names_are_rejected(name):
    lease = database._SchemaLease(name, _MARKER, oid=456)
    with pytest.raises(UnsafeTestDatabaseError, match="generated schema"):
        database._verify_connection(_row(name), make_url(_URL), lease, schema_exists=True)


class _FakeResult:
    def __init__(self, row):
        self.row = row

    def mappings(self):
        return self

    def one(self):
        return self.row


class _FakeConnection:
    def __init__(self, engine):
        self.engine = engine

    async def exec_driver_sql(self, statement, parameters=None):
        self.engine.statements.append(statement)
        if statement.startswith("CREATE SCHEMA"):
            self.engine.exists = True
        elif statement.startswith("COMMENT ON SCHEMA"):
            self.engine.marker = statement.split("'")[1]
        elif statement.startswith("DROP SCHEMA"):
            self.engine.exists = False
        return _FakeResult(self.engine.row())

    async def run_sync(self, function, *args):
        self.engine.initialization.append((function, args))
        if self.engine.fail_setup:
            raise RuntimeError("Table setup failed.")


class _FakeEngine:
    def __init__(self):
        self.sync_engine = object()
        self.schema = ""
        self.marker = ""
        self.exists = False
        self.fail_setup = False
        self.disposals = 0
        self.statements: list[str] = []
        self.initialization: list[Any] = []
        self.connect_listener = None
        self.kwargs: dict[str, Any] = {}

    def row(self):
        return _row(self.schema, self.marker, exists=self.exists)

    @asynccontextmanager
    async def begin(self):
        yield _FakeConnection(self)

    async def dispose(self):
        self.disposals += 1


@pytest.fixture
def fake_engine(monkeypatch):
    monkeypatch.setenv(database.DATABASE_URL_ENV, _URL)
    engine = _FakeEngine()

    def create_engine(url, **kwargs):
        assert url == make_url(_URL)
        engine.kwargs = kwargs
        engine.schema = kwargs["execution_options"]["schema_translate_map"][None]
        return engine

    def listen(target, name, callback):
        assert target is engine.sync_engine
        assert name == "connect"
        engine.connect_listener = callback

    monkeypatch.setattr(database, "create_async_engine", create_engine)
    monkeypatch.setattr(database.event, "listen", listen)
    return engine


@pytest.mark.parametrize("migrate", [False, True])
def test_context_scopes_all_connections_and_removes_only_its_schema(fake_engine, migrate):
    async def run():
        async with database.isolated_database(migrate=migrate) as engine:
            assert engine is fake_engine
            assert database._SCHEMA_NAME.fullmatch(fake_engine.schema)
            assert fake_engine.kwargs["poolclass"] is NullPool
            settings = fake_engine.kwargs["connect_args"]["server_settings"]
            assert settings["search_path"] == f"{fake_engine.schema}, pg_catalog"
            assert fake_engine.initialization == [
                (
                    database._apply_migrations if migrate else database._create_tables,
                    (engine.schema,),
                )
            ]
            adapted_connection = Mock()
            adapted_connection.run_async.return_value = fake_engine.row()
            for _ in range(2):
                fake_engine.connect_listener(adapted_connection, None)
            assert adapted_connection.run_async.call_count == 2

    asyncio.run(run())
    drops = [sql for sql in fake_engine.statements if sql.startswith("DROP ")]
    assert drops == [f'DROP SCHEMA "{fake_engine.schema}" CASCADE']
    assert fake_engine.disposals == 1
    adapted_connection = Mock()
    adapted_connection.run_async.return_value = fake_engine.row()
    with pytest.raises(UnsafeTestDatabaseError, match="already closed"):
        fake_engine.connect_listener(adapted_connection, None)


@pytest.mark.parametrize("fail_setup", [False, True])
def test_context_cleans_up_on_setup_or_body_exception(fake_engine, fail_setup):
    fake_engine.fail_setup = fail_setup

    async def run():
        async with database.isolated_database():
            raise RuntimeError("Test body failed.")

    with pytest.raises(RuntimeError, match="failed"):
        asyncio.run(run())
    assert f'DROP SCHEMA "{fake_engine.schema}" CASCADE' in fake_engine.statements
    assert fake_engine.disposals == 1


def test_each_context_gets_a_new_schema_and_ownership_marker(fake_engine):
    async def run():
        schemas = []
        markers = []
        for _ in range(2):
            async with database.isolated_database():
                schemas.append(fake_engine.schema)
                markers.append(fake_engine.marker)
        assert len(set(schemas)) == 2
        assert len(set(markers)) == 2

    asyncio.run(run())
    assert fake_engine.disposals == 2


def test_bound_context_checks_cluster_identity_on_every_connection_and_before_cleanup(
    fake_engine, monkeypatch
):
    monkeypatch.setenv(database.EXPECTED_SERVER_ADDRESS_ENV, "172.18.0.2")
    monkeypatch.setenv(database.EXPECTED_SYSTEM_IDENTIFIER_ENV, _SYSTEM_IDENTIFIER)
    row = fake_engine.row
    monkeypatch.setattr(
        fake_engine,
        "row",
        lambda: {**row(), "server_host": "172.18.0.2", "system_identifier": _SYSTEM_IDENTIFIER},
    )

    async def run():
        async with database.isolated_database():
            adapted = Mock()
            adapted.run_async.return_value = fake_engine.row()
            fake_engine.connect_listener(adapted, None)
            adapted.run_async.return_value = {
                **fake_engine.row(),
                "system_identifier": "7705392031989266557",
            }
            with pytest.raises(UnsafeTestDatabaseError, match="cluster binding"):
                fake_engine.connect_listener(adapted, None)

    asyncio.run(run())
    inspections = [sql for sql in fake_engine.statements if sql.startswith("\nSELECT")]
    assert inspections and all("pg_control_system" in sql for sql in inspections)
    assert f'DROP SCHEMA "{fake_engine.schema}" CASCADE' in fake_engine.statements
    assert fake_engine.disposals == 1


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("database_name", "different_database"),
        ("server_host", "192.0.2.1"),
        ("server_port", 5432),
        ("current_schema_name", "public"),
    ],
)
def test_wrong_actual_target_prevents_all_mutations(fake_engine, monkeypatch, field, value):
    row = fake_engine.row
    monkeypatch.setattr(fake_engine, "row", lambda: {**row(), field: value})

    async def run():
        async with database.isolated_database():
            pytest.fail("The actual connection target must be verified first.")

    with pytest.raises(UnsafeTestDatabaseError):
        asyncio.run(run())
    assert not any(
        sql.startswith(("CREATE ", "COMMENT ", "DROP ")) for sql in fake_engine.statements
    )
    assert fake_engine.disposals == 1


def test_cleanup_refuses_changed_ownership_and_still_disposes(fake_engine):
    async def run():
        async with database.isolated_database():
            fake_engine.marker = "not-this-test"

    with pytest.raises(UnsafeTestDatabaseError, match="ownership"):
        asyncio.run(run())
    assert not any(sql.startswith("DROP ") for sql in fake_engine.statements)
    assert fake_engine.disposals == 1


def test_preexisting_schema_is_never_reused_or_removed(fake_engine):
    fake_engine.exists = True

    async def run():
        async with database.isolated_database():
            pytest.fail("The schema already exists.")

    with pytest.raises(UnsafeTestDatabaseError):
        asyncio.run(run())
    assert not any(
        sql.startswith(("CREATE ", "COMMENT ", "DROP ")) for sql in fake_engine.statements
    )
    assert fake_engine.disposals == 1


def test_migrations_receive_the_existing_connection_and_owned_version_schema(monkeypatch):
    connection = Mock()
    upgrade = Mock()
    monkeypatch.setattr(database.command, "upgrade", upgrade)
    database._apply_migrations(connection, _SCHEMA)
    config, revision = upgrade.call_args.args
    assert revision == "head"
    assert config.attributes["connection"] is connection
    assert config.attributes["version_table_schema"] == _SCHEMA


def test_migration_environment_cannot_open_another_engine_and_guard_is_removed(monkeypatch):
    unscoped_engine = create_engine(_URL)

    def upgrade(config, revision):
        unscoped_engine.dialect.dispatch.do_connect(None, None, [], {})

    monkeypatch.setattr(database.command, "upgrade", upgrade)
    try:
        with pytest.raises(UnsafeTestDatabaseError, match="supplied isolated connection"):
            database._apply_migrations(Mock(), _SCHEMA)
        # Dispatching a guard is not a connection attempt; no DBAPI connect is called.
        unscoped_engine.dialect.dispatch.do_connect(None, None, [], {})
    finally:
        unscoped_engine.dispose()


@pytest.mark.parametrize("external_object", ["metadata", "table", "type", "sequence"])
def test_metadata_cannot_create_objects_in_an_external_schema(monkeypatch, external_object):
    metadata = MetaData(schema="public" if external_object == "metadata" else None)
    column_type = (
        Enum("value", name="example", schema="public") if external_object == "type" else Integer
    )
    default = Sequence("example", schema="public") if external_object == "sequence" else None
    Table(
        "example",
        metadata,
        Column("id", column_type, default, primary_key=True),
        schema="public" if external_object == "table" else None,
    )
    create_tables = Mock()
    monkeypatch.setattr(metadata, "create_all", create_tables)
    monkeypatch.setattr(Base, "metadata", metadata)
    with pytest.raises(UnsafeTestDatabaseError):
        database._create_tables(Mock(), _SCHEMA)
    create_tables.assert_not_called()


def test_app_sessions_use_the_same_scoped_engine_and_close(monkeypatch):
    engine = object()
    session = object()
    manager = MagicMock()
    manager.__aenter__.return_value = session
    factory = Mock(return_value=manager)
    sessionmaker = Mock(return_value=factory)
    monkeypatch.setattr(database, "async_sessionmaker", sessionmaker)
    app = FastAPI()
    assert database.bind_database(app, engine) is app

    async def run():
        dependency = app.dependency_overrides[get_db_session]()
        assert await anext(dependency) is session
        await dependency.aclose()

    asyncio.run(run())
    sessionmaker.assert_called_once_with(engine, expire_on_commit=False)
    manager.__aexit__.assert_awaited_once()


def test_unscoped_default_application_engine_is_blocked_before_connecting():
    from app.db.session import engine

    with pytest.raises(UnsafeTestDatabaseError, match="bind an isolated engine"):
        engine.sync_engine.dialect.dispatch.do_connect(None, None, [], {})
