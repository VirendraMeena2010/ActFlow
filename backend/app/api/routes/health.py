"""Health check endpoints for ActFlow.

Two distinct endpoints:

* ``GET /health/live`` - Liveness probe. Returns quickly if the application
  process is running. Does NOT check dependencies (database, Redis, etc.).
  Used by orchestrators to decide whether to restart the container.

* ``GET /health/ready`` - Readiness probe. Checks that the application can
  serve requests by verifying database and (when configured) Redis
  connectivity. Used by orchestrators to decide whether to send traffic.

``GET /health`` is an alias for ``/health/live`` for backward compatibility.

An unavailable optional integration (e.g. Redis when not configured) does not
automatically make the entire application unhealthy - readiness degrades
gracefully.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel
from redis.exceptions import RedisError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db_session
from app.db.session import db_health_check

router = APIRouter(tags=["Health"])


class HealthResponse(BaseModel):
    status: str
    service: str
    timestamp: datetime
    checks: dict[str, str] | None = None


def _utc_now() -> datetime:
    return datetime.now(UTC)


@router.get("/health/live", response_model=HealthResponse)
async def health_live() -> HealthResponse:
    """Liveness probe.

    Returns immediately if the application process is running. Does not check
    external dependencies (database, Redis). Used by orchestrators to decide
    whether to restart the container.
    """
    return HealthResponse(
        status="ok",
        service="actflow-api",
        timestamp=_utc_now(),
    )


@router.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    """Health endpoint (alias for liveness)."""
    return HealthResponse(
        status="ok",
        service="actflow-api",
        timestamp=_utc_now(),
    )


@router.get("/health/ready", response_model=HealthResponse)
async def health_ready(
    request: Request, response: Response, session: AsyncSession = Depends(get_db_session)
) -> HealthResponse:
    """Readiness probe.

    Checks database connectivity and Redis connectivity (when Redis is
    configured). Returns ``ok`` only when all required dependencies are
    reachable. An unavailable optional integration does not automatically
    make the application unhealthy.
    """
    checks: dict[str, str] = {}
    state = request.app.state
    settings = state.settings
    if not state.started or state.shutting_down:
        response.status_code = 503
        return HealthResponse(
            status="unavailable",
            service="actflow-api",
            timestamp=_utc_now(),
            checks={"lifecycle": "not_ready"},
        )

    # Database check (required).
    db_ok = await db_health_check(session, timeout=settings.health_check_timeout)
    checks["database"] = "ok" if db_ok else "unavailable"

    # Redis check (optional - degrade gracefully if not configured).
    redis_ok = True
    worker_ok = True
    checks["redis"] = "disabled"
    if settings.redis_enabled:
        redis_ok = await state.redis_client.health_check(timeout=settings.health_check_timeout)
        checks["redis"] = "ok" if redis_ok else "unavailable"
    if settings.background_jobs_enabled:
        from app.background.settings import QUEUE_NAME

        worker_ok = False
        if redis_ok:
            try:
                async with asyncio.timeout(settings.health_check_timeout):
                    worker_ok = bool(
                        await state.redis_client.client.exists(QUEUE_NAME + ":health-check")
                    )
            except (RedisError, TimeoutError):
                worker_ok = False
        checks["worker"] = "ok" if worker_ok else "unavailable"
    ready = db_ok and (redis_ok or not settings.redis_required)
    ready = ready and (worker_ok or not settings.background_jobs_required)
    response.status_code = 200 if ready else 503
    overall = "ok" if ready else "unavailable"

    return HealthResponse(
        status=overall,
        service="actflow-api",
        timestamp=_utc_now(),
        checks=checks,
    )
