"""Runtime boundary tests with fake sessions/clients; no production lifespan or services."""

import asyncio
import importlib
import logging
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.db import get_db_session
from app.db.session import db_health_check
from app.main import QueryFreeAccessLog, create_application


def settings(**overrides):
    return Settings(
        _env_file=None,
        database_url="postgresql+asyncpg://offline@127.0.0.1:1/disabled",
        jwt_secret_key="isolated-test-signing-key-not-production",
        **overrides,
    )


def test_validation_errors_do_not_echo_password_input_or_context():
    application = create_application(settings())

    async def session():
        yield MagicMock(spec=AsyncSession)

    application.dependency_overrides[get_db_session] = session
    marker = "isolated-private-input-" * 8
    # No TestClient context manager: production lifespan is deliberately not entered.
    client = TestClient(application)
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": "person@example.com",
            "password": marker,
            "display_name": "Person",
        },
    )
    assert response.status_code == 422
    assert marker not in response.text
    assert all(set(error).issubset({"type", "loc", "msg"}) for error in response.json()["detail"])
    assert response.headers["X-Request-ID"] == response.json()["request_id"]
    client.close()


def test_unexpected_error_is_generic_correlated_and_not_logged_with_its_values(capsys):
    application = create_application(settings())
    marker = "isolated-private-error-marker"

    @application.get("/test-boundary")
    async def failed():
        raise RuntimeError(marker)

    client = TestClient(application, raise_server_exceptions=False)
    response = client.get("/test-boundary?value=" + marker)
    assert response.status_code == 500 and marker not in response.text
    assert response.json()["code"] == "internal_error"
    assert response.headers["X-Request-ID"] == response.json()["request_id"]
    captured = capsys.readouterr()
    assert marker not in captured.out + captured.err
    client.close()


def test_request_id_is_canonical_and_invalid_header_is_not_reflected():
    application = create_application(settings())
    incoming = str(uuid4())
    client = TestClient(application)
    first = client.get("/absent", headers={"X-Request-ID": incoming})
    assert first.headers["X-Request-ID"] == incoming.replace("-", "")
    second = client.get("/absent", headers={"X-Request-ID": "not-an-identifier"})
    assert len(second.headers["X-Request-ID"]) == 32
    assert second.headers["X-Request-ID"] != "not-an-identifier"
    client.close()


def test_uvicorn_access_filter_removes_query_without_changing_request_data():
    path = "/api/v1/integrations/google/callback?code=isolated-code&state=isolated-state"
    record = logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        __file__,
        1,
        '%s - "%s %s HTTP/%s" %s',
        ("local", "GET", path, "1.1", 200),
        None,
    )
    assert QueryFreeAccessLog().filter(record)
    assert (
        "isolated-code" not in record.getMessage() and "isolated-state" not in record.getMessage()
    )
    assert "/callback" in record.getMessage() and "?code=" in path


@pytest.mark.parametrize(
    "origin",
    [
        "*",
        "https://name:pass@example.com",
        "https://example.com/path",
        "https://example.com?token=value",
    ],
)
def test_cors_configuration_rejects_non_origin_and_credential_values(origin):
    with pytest.raises(ValidationError):
        settings(frontend_origin=origin)


def test_cors_uses_one_origin_and_does_not_claim_cookie_authentication():
    application = create_application(settings(frontend_origin="https://app.example.com/"))
    client = TestClient(application)
    response = client.options(
        "/api/v1/auth/me",
        headers={
            "Origin": "https://app.example.com",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "Authorization",
        },
    )
    assert response.status_code == 200
    assert response.headers["Access-Control-Allow-Origin"] == "https://app.example.com"
    assert "Access-Control-Allow-Credentials" not in response.headers
    client.close()


@pytest.mark.parametrize("phase", ["acquisition", "query", "cleanup"])
def test_health_deadline_bounds_fake_acquisition_query_and_cleanup(phase):
    closed = False

    class Connection:
        async def execute(self, statement):
            if phase == "query":
                await asyncio.Future()

        async def close(self):
            nonlocal closed
            closed = True
            if phase == "cleanup":
                await asyncio.Future()

    class Session:
        async def connection(self):
            if phase == "acquisition":
                await asyncio.Future()
            return Connection()

    started = time.perf_counter()
    assert asyncio.run(db_health_check(Session(), timeout=0.03)) is False
    assert time.perf_counter() - started < 0.3
    assert closed is (phase != "acquisition")


def test_health_cancellation_propagates_and_closes_fake_connection():
    async def exercise():
        started = asyncio.Event()
        closed = False

        class Connection:
            async def execute(self, statement):
                started.set()
                await asyncio.Future()

            async def close(self):
                nonlocal closed
                closed = True

        class Session:
            async def connection(self):
                return Connection()

        task = asyncio.create_task(db_health_check(Session(), timeout=1))
        await started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert closed

    asyncio.run(exercise())


@pytest.mark.parametrize("timeout", [0, -1, float("inf"), float("nan")])
def test_health_rejects_invalid_budget_before_fake_connection(timeout):
    session = MagicMock(spec=AsyncSession)
    session.connection = AsyncMock()
    with pytest.raises(ValueError):
        asyncio.run(db_health_check(session, timeout=timeout))
    session.connection.assert_not_awaited()


def fake_startup(monkeypatch, *, redis_ready=False, required=False):
    lifecycle = importlib.import_module("app.lifespan")
    client = SimpleNamespace(initialize=AsyncMock(return_value=redis_ready), close=AsyncMock())
    application = FastAPI()
    # Exercise the production startup gate: no TESTING tolerance applies.
    application.state.settings = settings(
        redis_enabled=True,
        redis_url="redis://127.0.0.1:1/0",
        redis_required=required,
        testing=False,
    )
    application.state.redis_client = client
    state = SimpleNamespace(session_closed=False)

    async def sessions():
        try:
            yield object()
        finally:
            state.session_closed = True

    monkeypatch.setattr(lifecycle, "get_db_session", sessions)
    monkeypatch.setattr(lifecycle, "db_health_check", AsyncMock(return_value=True))
    disposal = AsyncMock()
    monkeypatch.setattr(lifecycle, "close_db_engine", disposal)
    return lifecycle, application, client, state, disposal


def test_optional_redis_failure_keeps_http_ready_with_fake_database_probe(monkeypatch):
    lifecycle, application, client, state, disposal = fake_startup(monkeypatch)

    async def exercise():
        async with lifecycle.lifespan(application):
            assert application.state.started and application.state.database_ready
            assert application.state.job_queue is None and state.session_closed

    asyncio.run(exercise())
    client.initialize.assert_awaited_once_with(required=False)
    client.close.assert_awaited_once()
    disposal.assert_awaited_once()
    assert not application.state.started and not application.state.database_ready


def test_required_redis_failure_aborts_and_cleans_up_fake_resources(monkeypatch):
    lifecycle, application, client, state, disposal = fake_startup(monkeypatch, required=True)

    async def exercise():
        async with lifecycle.lifespan(application):
            pytest.fail("required Redis failure must not start the application")

    with pytest.raises(RuntimeError, match="Required Redis"):
        asyncio.run(exercise())
    client.initialize.assert_awaited_once_with(required=True)
    client.close.assert_awaited_once()
    disposal.assert_awaited_once()
    assert state.session_closed


def test_cleanup_failures_do_not_replace_original_application_error(monkeypatch, capsys):
    lifecycle, application, client, _, disposal = fake_startup(monkeypatch, redis_ready=True)
    client.close.side_effect = RuntimeError("isolated-private-cleanup-marker")

    async def exercise():
        async with lifecycle.lifespan(application):
            raise ValueError("original application error")

    with pytest.raises(ValueError, match="original application error"):
        asyncio.run(exercise())
    disposal.assert_awaited_once()
    captured = capsys.readouterr()
    assert "isolated-private-cleanup-marker" not in captured.out + captured.err


def test_startup_failure_does_not_chain_or_log_fake_driver_values(monkeypatch, capsys):
    lifecycle, application, client, _, disposal = fake_startup(monkeypatch)
    lifecycle.db_health_check.side_effect = RuntimeError("isolated-private-driver-marker")

    async def exercise():
        async with lifecycle.lifespan(application):
            pytest.fail("failed probe must not start the application")

    with pytest.raises(RuntimeError, match="PostgreSQL is unavailable") as error:
        asyncio.run(exercise())
    assert error.value.__cause__ is None and error.value.__suppress_context__
    captured = capsys.readouterr()
    assert "isolated-private-driver-marker" not in captured.out + captured.err
    client.close.assert_awaited_once()
    disposal.assert_awaited_once()
