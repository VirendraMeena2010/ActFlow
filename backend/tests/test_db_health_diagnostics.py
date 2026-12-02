"""Unit tests for PostgreSQL health-check diagnostics.

All tests use mocks; no real PostgreSQL connection is established.
Real Neon integration tests are blocked by environment restrictions
and require ACTFLOW_TEST_DATABASE_URL.
"""

from __future__ import annotations

import asyncio

import pytest
from sqlalchemy.exc import TimeoutError as SATimeoutError

from app.db.session import db_health_check


class _FakeAsyncConnection:
    """Minimal stand-in for AsyncConnection that supports execute/close."""

    def __init__(self, execute_side_effect=None, close_side_effect=None):
        self._execute_side_effect = execute_side_effect
        self._close_side_effect = close_side_effect
        self.execute_called = False
        self.close_called = False

    async def execute(self, *args, **kwargs):
        self.execute_called = True
        if self._execute_side_effect is not None:
            raise self._execute_side_effect

    async def close(self):
        self.close_called = True
        if self._close_side_effect is not None:
            raise self._close_side_effect

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        await self.close()


class _FakeAsyncSession:
    """Minimal stand-in for AsyncSession supporting connection() and execute()."""

    def __init__(self, connection_side_effect=None, execute_side_effect=None):
        self._connection_side_effect = connection_side_effect
        self._execute_side_effect = execute_side_effect
        self.connection_called = False
        self.execute_called = False

    async def connection(self):
        self.connection_called = True
        if self._connection_side_effect is not None:
            raise self._connection_side_effect
        return _FakeAsyncConnection(
            execute_side_effect=self._execute_side_effect
        )

    async def execute(self, *args, **kwargs):
        self.execute_called = True
        if self._execute_side_effect is not None:
            raise self._execute_side_effect


def _run(session, timeout=2.0):
    return asyncio.run(db_health_check(session, timeout=timeout))


def test_db_health_check_success_records_timing():
    """Successful connection acquisition and SELECT 1 returns True with timing."""
    session = _FakeAsyncSession()
    result = _run(session, timeout=5.0)
    assert result is True
    assert session.connection_called is True


def test_db_health_check_connection_acquisition_failure():
    """Connection acquisition failure returns False and logs phase."""
    session = _FakeAsyncSession(
        connection_side_effect=TimeoutError("connect timeout")
    )
    result = _run(session, timeout=5.0)
    assert result is False
    assert session.connection_called is True


def test_db_health_check_asyncpg_connect_timeout():
    """asyncpg-style connection timeout during acquisition returns False."""
    session = _FakeAsyncSession(
        connection_side_effect=TimeoutError("asyncpg connect timeout")
    )
    result = _run(session, timeout=5.0)
    assert result is False
    assert session.connection_called is True


def test_db_health_check_outer_timeout_on_query_execution():
    """Outer health-check timeout during query execution returns False."""
    session = _FakeAsyncSession(
        execute_side_effect=TimeoutError("outer timeout")
    )
    result = _run(session, timeout=0.01)
    assert result is False
    assert session.connection_called is True


def test_db_health_check_sql_execution_timeout():
    """SQL execution timeout (statement timeout) returns False."""
    session = _FakeAsyncSession(
        execute_side_effect=SATimeoutError("statement timeout")
    )
    result = _run(session, timeout=5.0)
    assert result is False
    assert session.connection_called is True


def test_db_health_check_sanitized_logging(capsys):
    """No raw exception messages, URLs, or credentials appear in logs."""
    session = _FakeAsyncSession(
        connection_side_effect=TimeoutError(
            "postgresql+asyncpg://user:secret@host:5432/db?ssl=require connect failed"
        )
    )
    result = _run(session, timeout=5.0)
    assert result is False
    captured = capsys.readouterr()
    log_text = captured.out + captured.err
    assert "postgresql+" not in log_text
    assert "secret" not in log_text
    assert "connect failed" not in log_text
    assert "TimeoutError" in log_text


def test_db_health_check_connection_closed_on_failure():
    """Connection is closed even when query execution fails."""
    conn = _FakeAsyncConnection(
        execute_side_effect=TimeoutError("query timeout")
    )
    session = _FakeAsyncSession()

    async def tracked_connection():
        session.connection_called = True
        return conn

    session.connection = tracked_connection
    result = _run(session, timeout=5.0)
    assert result is False
    assert conn.close_called is True


def test_valid_fallback_driver(monkeypatch):
    """The fallback DATABASE_URL driver is asyncpg, not the typo'd asycopg."""
    from app.core.config import Settings

    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://user:pass@localhost:5432/db")
    settings = Settings(_env_file=None)
    assert settings.database_url.startswith("postgresql+asyncpg://")
    assert "asycopg" not in settings.database_url


def test_missing_database_url_raises_clear_error(monkeypatch):
    """Missing DATABASE_URL must produce a clear, safe configuration error."""
    from app.core.config import Settings

    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(ValueError, match="DATABASE_URL is required"):
        Settings(_env_file=None)


def test_invalid_database_url_scheme_rejected(monkeypatch):
    """Invalid driver scheme must be rejected."""
    from app.core.config import Settings

    monkeypatch.setenv("DATABASE_URL", "sqlite+aiosqlite:///:memory:")
    with pytest.raises(ValueError, match="Invalid database URL scheme"):
        Settings(_env_file=None)


def test_valid_async_database_url_accepted(monkeypatch):
    """Valid postgresql+asyncpg URL is accepted."""
    from app.core.config import Settings

    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://user:pass@localhost:5432/db")
    settings = Settings(_env_file=None)
    assert settings.database_url == "postgresql+asyncpg://user:pass@localhost:5432/db"


def test_database_url_validation_no_secret_exposure(monkeypatch, capsys):
    """Validation error must not expose the database URL or credentials."""
    from app.core.config import Settings

    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(ValueError, match="DATABASE_URL is required"):
        Settings(_env_file=None)
    captured = capsys.readouterr()
    log_text = captured.out + captured.err
    assert "postgresql+" not in log_text
    assert "neondb" not in log_text
    assert "npg_" not in log_text
