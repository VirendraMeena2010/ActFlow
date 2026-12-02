"""PostgreSQL async database session management.

Configures the SQLAlchemy async engine with production-appropriate connection
pooling, timeouts, and recycling to prevent connection exhaustion under load.
"""

import asyncio
import math
import time
from collections.abc import AsyncGenerator
from dataclasses import dataclass

import structlog
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import (
    AsyncConnection,
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from app.core.config import Settings, get_settings
from app.observability.logfire import observer as logfire_observer

logger = structlog.get_logger(__name__)


@dataclass(frozen=True)
class DatabaseProbeResult:
    """Structured, credential-safe diagnostic result for a database probe.

    Only allowlisted fields are logged. Raw exception messages, connection URLs,
    passwords, tokens, and query parameters are intentionally excluded.
    """

    ok: bool
    phase: str  # "connection_acquisition" | "query_execution" | "unknown" | "success"
    exception_type: str | None = None
    cause_type: str | None = None
    context_type: str | None = None
    connection_acquisition_ms: float = 0.0
    query_execution_ms: float = 0.0
    total_ms: float = 0.0


def _safe_exception_fields(exc: BaseException) -> dict[str, str | None]:
    """Return allowlisted, credential-safe exception diagnostic fields.

    Never returns raw exception messages, connection URLs, passwords, tokens,
    or arbitrary query parameters.
    """
    fields: dict[str, str | None] = {
        "exception_type": type(exc).__name__,
        "cause_type": type(exc.__cause__).__name__ if exc.__cause__ is not None else None,
        "context_type": type(exc.__context__).__name__ if exc.__context__ is not None else None,
    }
    return fields


def build_engine(settings: Settings) -> AsyncEngine:
    kwargs: dict[str, object] = {
        "pool_pre_ping": True,
        "pool_recycle": settings.database_pool_recycle,
        "hide_parameters": True,
        "connect_args": {
            "timeout": settings.database_connect_timeout,
            "command_timeout": settings.database_command_timeout,
        },
    }
    if settings.testing:
        kwargs["poolclass"] = NullPool
    else:
        # create_async_engine selects AsyncAdaptedQueuePool. A synchronous
        # QueuePool is incompatible with asyncio engines.
        kwargs.update(
            pool_size=settings.database_pool_size,
            max_overflow=settings.database_max_overflow,
            pool_timeout=settings.database_pool_timeout,
        )
    return create_async_engine(settings.database_url, **kwargs)


engine = build_engine(get_settings())
session_factory = async_sessionmaker(engine, expire_on_commit=False)

# Instrument SQLAlchemy engine with Logfire (safe no-op if not configured).
logfire_observer.instrument_sqlalchemy(engine)


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    async with session_factory() as session:
        yield session


async def db_health_check(session: AsyncSession, *, timeout: float = 2) -> bool:
    """Probe the caller's bound database session, with a bounded deadline.

    Connection acquisition and SQL execution are timed independently so that
    timeout sources can be attributed to a phase. Only credential-safe,
    structured exception fields are logged.

    Returns ``True`` when both connection acquisition and ``SELECT 1`` succeed
    within the deadline, ``False`` otherwise.
    """
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("health-check timeout must be finite and positive")
    deadline = asyncio.get_running_loop().time() + timeout
    cleanup_reserve = min(timeout * 0.2, 0.5)
    connection: AsyncConnection | None = None
    healthy = False
    connection_acquisition_ms = 0.0
    query_execution_ms = 0.0
    phase = "connection_acquisition"

    try:
        async with asyncio.timeout_at(deadline - cleanup_reserve):
            t0 = time.perf_counter()
            try:
                connection = await session.connection()
            finally:
                connection_acquisition_ms = (time.perf_counter() - t0) * 1000.0
            phase = "query_execution"
            t2 = time.perf_counter()
            try:
                await connection.execute(text("SELECT 1"))
            finally:
                query_execution_ms = (time.perf_counter() - t2) * 1000.0
        healthy = True
    except (SQLAlchemyError, TimeoutError, OSError) as exc:
        total_ms = connection_acquisition_ms + query_execution_ms
        safe_fields = _safe_exception_fields(exc)
        logger.warning(
            "database_probe_unavailable",
            phase=phase,
            connection_acquisition_ms=round(connection_acquisition_ms, 2),
            query_execution_ms=round(query_execution_ms, 2),
            total_ms=round(total_ms, 2),
            **safe_fields,
        )
    finally:
        if connection is not None:
            try:
                await asyncio.wait_for(
                    connection.close(),
                    timeout=max(deadline - asyncio.get_running_loop().time(), 0.001),
                )
            except (SQLAlchemyError, TimeoutError, OSError) as exc:
                healthy = False
                logger.warning("database_probe_cleanup_failed", **_safe_exception_fields(exc))
    return healthy


async def close_db_engine() -> None:
    """Dispose of the database engine connection pool."""
    await engine.dispose()
