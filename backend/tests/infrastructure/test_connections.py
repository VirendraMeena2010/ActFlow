import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.pool import AsyncAdaptedQueuePool, NullPool
from structlog.testing import capture_logs

from app.background.settings import JobSettings, deserialize_job, queue_client, serialize_job
from app.core.config import Settings, get_settings
from app.db import get_db_session
from app.db.session import build_engine
from app.infrastructure.redis import RedisClient
from app.main import create_application


def config(**kwargs):
    return Settings(
        _env_file=None,
        jwt_secret_key="test-only-infrastructure-signing-key",
        database_url="postgresql+asyncpg://disabled@127.0.0.1:1/disabled",
        # Enabling Redis requires a configured URL; the readiness tests replace
        # the client with a fake, so no connection is attempted.
        redis_url="redis://127.0.0.1:1/0",
        testing=True,
        **kwargs,
    )


def test_dotenv_loading_is_explicitly_disabled(monkeypatch):
    import pydantic_settings.sources.providers.dotenv as dotenv

    monkeypatch.setenv("ACTFLOW_ENV_FILE_DISABLED", "1")
    read = Mock(side_effect=AssertionError("A dotenv file must not be opened"))
    monkeypatch.setattr(dotenv, "dotenv_values", read)
    get_settings.cache_clear()
    try:
        assert get_settings().jwt_algorithm == "HS256"
        read.assert_not_called()
    finally:
        get_settings.cache_clear()


def test_real_async_pool_selection_and_limits_without_connecting():
    async def run():
        settings = config(database_pool_size=2, database_max_overflow=0)
        production = build_engine(settings.model_copy(update={"testing": False}))
        testing = build_engine(settings)
        try:
            assert isinstance(production.pool, AsyncAdaptedQueuePool)
            assert production.pool.size() == 2
            assert production.pool._max_overflow == 0
            assert production.sync_engine.hide_parameters
            assert isinstance(testing.pool, NullPool)
        finally:
            await production.dispose()
            await testing.dispose()

    asyncio.run(run())


def test_redis_failed_startup_recovers_without_leaking_pools_or_credentials(monkeypatch):
    async def run():
        manager = RedisClient(url="redis://synthetic:private-value@127.0.0.1:1/0")
        pool = Mock(disconnect=AsyncMock())
        client = Mock(
            ping=AsyncMock(side_effect=[RedisConnectionError("private-value"), True]),
            aclose=AsyncMock(),
        )
        build = Mock(return_value=pool)
        monkeypatch.setattr(manager, "_build_pool", build)
        monkeypatch.setattr("app.infrastructure.redis.Redis", Mock(return_value=client))
        with capture_logs() as logs:
            assert await manager.initialize() is False
            assert manager.is_initialized is False
            assert await manager.initialize() is True
            assert manager.is_initialized is True
            await manager.close()
        build.assert_called_once()
        client.aclose.assert_awaited_once_with(close_connection_pool=False)
        pool.disconnect.assert_awaited_once()
        assert "private-value" not in str(logs) and "redis://" not in str(logs)
        assert manager._pool is None and manager._client is None

    asyncio.run(run())


def test_namespaces_are_canonical_and_cannot_expand_bulk_deletion():
    manager = RedisClient(url="redis://127.0.0.1:1/0")
    org, workspace = uuid4(), uuid4()
    namespace = manager.workspace_namespace(org, workspace)
    assert namespace != manager.workspace_namespace(uuid4(), workspace)
    assert namespace != manager.workspace_namespace(org, uuid4())
    assert "%2A" in manager._make_key(namespace, "*")
    for invalid in ("cache", "*", namespace + ":*", namespace.replace(org.hex, "other")):
        with pytest.raises(ValueError):
            manager._make_key(invalid, "key")


@pytest.mark.parametrize("ttl", [0, -1, 86401, True, 1.5])
def test_cache_expiration_is_bounded(ttl):
    with pytest.raises(ValueError):
        RedisClient._ttl(ttl)


def test_json_queue_serialization_is_safe_and_does_not_export_exception_content():
    value = {"f": "process_extraction", "a": [], "k": {"user_id": str(uuid4())}}
    assert deserialize_job(serialize_job(value)) == value
    encoded = serialize_job({"result": RuntimeError("private-provider-diagnostic")})
    assert "private-provider-diagnostic" not in encoded.decode()
    assert json.loads(encoded)["result"] == {"error_type": "RuntimeError"}
    for payload in (b"\x80\x04pickle", b"[]", b"x" * 65537):
        with pytest.raises((ValueError, UnicodeError)):
            deserialize_job(payload)
    assert {fn.name for fn in JobSettings.functions} == {
        "process_extraction",
        "sync_gmail_job",
        "sync_calendar_job",
        "sync_email_records_job",
        "sync_all_email_records",
    }
    # Durable email records are refreshed by a conservative periodic sweep that
    # can be removed from the worker configuration without touching the read path.
    assert [job.name for job in JobSettings.cron_jobs] == [
        "cron:sync_all_email_records"
    ]


def test_queue_facade_reuses_the_same_redis_pool():
    client = RedisClient(url="redis://127.0.0.1:1/0")
    client._pool = Mock()
    queue = queue_client(client, config())
    assert queue.connection_pool is client.pool
    assert queue.job_serializer is serialize_job
    assert queue.job_deserializer is deserialize_job


@pytest.mark.parametrize(
    "db_ok,redis_ok,required,status",
    [
        (True, True, True, 200),
        (False, True, True, 503),
        # A required dependency that is unavailable aborts startup instead of
        # serving 503 forever; see test_required_redis_failure_aborts_startup.
        (True, False, False, 200),
        (False, False, False, 503),
    ],
)

def test_readiness_distinguishes_required_optional_and_failed_dependencies(
    db_ok,
    redis_ok,
    required,
    status,
):
    async def run():
        settings = config(redis_enabled=True, redis_required=required)
        app = create_application(settings)
        # db_health_check probes through session.connection().execute().
        fake_connection = SimpleNamespace(
            execute=AsyncMock(
                side_effect=None if db_ok else SQLAlchemyError("private-sql-diagnostic")
            ),
            close=AsyncMock(),
        )
        fake_session = SimpleNamespace(
            connection=AsyncMock(return_value=fake_connection),
            execute=AsyncMock(),
        )

        async def session():
            yield fake_session

        app.dependency_overrides[get_db_session] = session
        app.state.redis_client = SimpleNamespace(
            initialize=AsyncMock(return_value=redis_ok),
            health_check=AsyncMock(return_value=redis_ok),
            close=AsyncMock(),
        )
        async with app.router.lifespan_context(app):
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as http:
                for path in ("/api/v1/health", "/api/v1/health/live"):
                    response = await http.get(path)
                    assert response.status_code == 200
                    assert response.json()["status"] == "ok"
                fake_session.execute.assert_not_awaited()
                response = await http.get("/api/v1/health/ready")
                assert response.status_code == status
                assert response.json()["checks"] == {
                    "database": "ok" if db_ok else "unavailable",
                    "redis": "ok" if redis_ok else "unavailable",
                }
                assert "private" not in response.text
        assert app.state.shutting_down and not app.state.started
        app.state.redis_client.close.assert_awaited_once()
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
            assert (await http.get("/api/v1/health/ready")).status_code == 503

    asyncio.run(run())


def test_required_redis_failure_aborts_startup():
    """A required Redis dependency must fail startup, not degrade silently."""

    async def run():
        settings = config(redis_enabled=True, redis_required=True)
        app = create_application(settings)
        app.state.redis_client = SimpleNamespace(
            initialize=AsyncMock(return_value=False),
            health_check=AsyncMock(return_value=False),
            close=AsyncMock(),
        )
        with pytest.raises(RuntimeError, match="Required Redis"):
            async with app.router.lifespan_context(app):
                pytest.fail("startup must not complete without required Redis")

    asyncio.run(run())


def test_lifespan_cleans_up_when_application_body_raises(monkeypatch):
    async def run():
        app = create_application(config())
        close_db = AsyncMock()
        monkeypatch.setattr("app.lifespan.close_db_engine", close_db)
        app.state.redis_client.close = AsyncMock()
        with pytest.raises(RuntimeError, match="synthetic"):
            async with app.router.lifespan_context(app):
                raise RuntimeError("synthetic")
        close_db.assert_awaited_once()
        app.state.redis_client.close.assert_awaited_once()
        assert app.state.shutting_down and not app.state.started

    asyncio.run(run())
