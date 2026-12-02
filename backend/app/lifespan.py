"""Application lifespan management.

Handles startup and shutdown of infrastructure connections (database, Redis,
LangGraph checkpointer) with reliable cleanup. Database readiness is verified
before the application accepts requests, and a missing required dependency
aborts startup rather than degrading silently.

Two explicit exceptions, both impossible in production:

* ``TESTING`` skips the live database gate because the test suite binds an
  isolated engine per test (``TESTING`` is rejected by configuration
  validation in production).
* A non-production/staging environment may start without a durable checkpointer.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI

from app.checkpoint.postgres import get_checkpointer, reset_checkpointer
from app.core.config import Settings
from app.db.session import (
    close_db_engine,
    db_health_check,
    get_db_session,
)
from app.db.session import (
    engine as database_engine,
)
from app.infrastructure.redis import RedisClient
from app.observability.langfuse import observer as langfuse_observer
from app.observability.logfire import observer as logfire_observer

logger = structlog.get_logger(__name__)


def _safe_error_fields(exc: BaseException) -> dict[str, str | None]:
    """Loggable error classification without messages or values."""
    return {
        "exception_type": type(exc).__name__,
        "cause_type": type(exc.__cause__).__name__ if exc.__cause__ is not None else None,
        "context_type": (
            type(exc.__context__).__name__ if exc.__context__ is not None else None
        ),
    }


def _validate_startup_configuration(settings: Settings) -> None:
    if (
        settings.redis_required or settings.background_jobs_enabled
    ) and not settings.redis_enabled:
        raise RuntimeError("Selected infrastructure capabilities require Redis to be enabled.")

    if settings.background_jobs_required and not settings.background_jobs_enabled:
        raise RuntimeError("Required background processing must be enabled.")

    if settings.environment in {"production", "staging"} and len(settings.jwt_secret_key) < 32:
        raise RuntimeError("Production requires a signing secret of at least 32 characters.")


async def _verify_database_ready(
    app: FastAPI, settings: Settings, *, required: bool = True
) -> None:
    """Probe PostgreSQL at startup.

    The session provider honours FastAPI dependency overrides so tests can
    supply an isolated engine. With ``required`` false (TESTING only) an
    unreachable database is recorded for readiness without aborting startup,
    because the suite binds isolated engines per test; ``TESTING`` is rejected
    by configuration validation in production.
    """
    logger.info("database_startup_check_started")
    provider = app.dependency_overrides.get(get_db_session, get_db_session)
    try:
        sessions = provider()
        try:
            async for session in sessions:
                database_ready = await db_health_check(
                    session, timeout=settings.database_connect_timeout
                )
                break
            else:
                raise RuntimeError("Database session dependency did not provide a session.")
        finally:
            await asyncio.wait_for(sessions.aclose(), timeout=settings.health_check_timeout)

        if not database_ready:
            raise RuntimeError(
                "PostgreSQL startup readiness check failed. "
                "Verify DATABASE_URL, availability, credentials, network "
                "connectivity, and SSL configuration."
            )

        app.state.database_ready = True
        logger.info("database_startup_check_succeeded", database_ready=True)
    except Exception as exc:
        app.state.database_ready = False
        logger.error("database_startup_check_failed", **_safe_error_fields(exc))
        if not required:
            logger.warning(
                "database_startup_check_degraded",
                reason="testing: isolated engines are bound per test",
            )
            return
        raise RuntimeError("Application startup aborted: PostgreSQL is unavailable.") from None


async def _start_checkpointer(app: FastAPI, settings: Settings) -> None:
    logger.info("checkpointer_startup_started")
    try:
        checkpointer = get_checkpointer()
        await checkpointer.setup()
        app.state.checkpointer = checkpointer
        logger.info(
            "checkpointer_startup_succeeded",
            test_mode=settings.langgraph_checkpointer_test_mode,
            initialized=checkpointer.is_initialized,
        )
    except Exception as exc:
        app.state.checkpointer = None
        logger.error("checkpointer_startup_failed", **_safe_error_fields(exc))
        if settings.environment in {"production", "staging"}:
            raise RuntimeError(
                "Application startup aborted: durable checkpointer unavailable."
            ) from None
        logger.warning(
            "checkpointer_startup_degraded",
            reason="continuing without durable checkpoints outside production",
        )


async def _shutdown(
    app: FastAPI, settings: Settings, client: RedisClient
) -> None:
    """Release infrastructure. Cleanup errors are logged, never masked."""
    app.state.shutting_down = True
    logger.info("application_shutting_down")

    try:
        logfire_observer.shutdown()
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("logfire_shutdown_failed", **_safe_error_fields(exc))

    # Flush buffered telemetry before the process exits; without this the final
    # traces of a shutdown are never exported. Safe when telemetry is disabled.
    try:
        await langfuse_observer.shutdown()
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("langfuse_shutdown_failed", **_safe_error_fields(exc))

    job_queue = app.state.job_queue
    if job_queue is not None:
        try:
            close_fn = getattr(job_queue, "close", None)
            if callable(close_fn):
                result = close_fn()
                if asyncio.iscoroutine(result):
                    await result
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("job_queue_shutdown_failed", **_safe_error_fields(exc))
        finally:
            app.state.job_queue = None

    # Always release the Redis client: close() is safe when it was never
    # initialized, and conditional cleanup leaks handshakes on partial startup.
    try:
        await client.close()
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("redis_shutdown_failed", **_safe_error_fields(exc))

    try:
        reset_checkpointer()
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("checkpointer_shutdown_failed", **_safe_error_fields(exc))

    try:
        await close_db_engine()
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("database_shutdown_failed", **_safe_error_fields(exc))

    app.state.started = False
    app.state.database_ready = False
    logger.info("application_shutdown_complete")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Application lifespan: initialize and cleanly shut down infrastructure."""
    settings: Settings = app.state.settings
    client: RedisClient = app.state.redis_client

    app.state.started = False
    app.state.shutting_down = False
    app.state.database_ready = False
    app.state.job_queue = None

    logger.info("application_starting")

    try:
        _validate_startup_configuration(settings)

        await _verify_database_ready(app, settings, required=not settings.testing)

        await _start_checkpointer(app, settings)

        # Initialize Redis when enabled.
        redis_ready = False
        if settings.redis_enabled:
            required = settings.redis_required or settings.background_jobs_required
            redis_ready = await client.initialize(required=required)
            if required and not redis_ready:
                raise RuntimeError("Required Redis connection is unavailable.")
            logger.info(
                "redis_startup_succeeded" if redis_ready else "redis_startup_unavailable"
            )

        # Initialize background job processing when enabled.
        if settings.background_jobs_enabled and redis_ready:
            from app.background.settings import queue_client

            app.state.job_queue = queue_client(client, settings)

        try:
            if logfire_observer.enabled:
                logfire_observer.instrument_sqlalchemy(database_engine)
                logfire_observer.instrument_httpx()
                logfire_observer.instrument_requests()
                logger.info("logfire_enabled")
        except Exception as exc:
            logger.warning("logfire_startup_failed", **_safe_error_fields(exc))

        try:
            langfuse_observer.configure_from_settings(
                public_key=settings.langfuse_public_key,
                secret_key=settings.langfuse_secret_key,
                host=settings.langfuse_host,
                enabled=settings.langfuse_enabled,
                capture_content=settings.langfuse_capture_content,
            )
            if langfuse_observer.enabled:
                logger.info("langfuse_enabled")
        except Exception as exc:
            logger.warning("langfuse_startup_failed", **_safe_error_fields(exc))

        app.state.started = True
        logger.info(
            "application_started",
            database_ready=app.state.database_ready,
            redis_enabled=settings.redis_enabled,
            background_jobs_enabled=bool(app.state.job_queue),
        )

        yield
    finally:
        await _shutdown(app, settings, client)
