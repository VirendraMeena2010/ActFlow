import logging
import time
from typing import Protocol, cast
from uuid import UUID, uuid4

import structlog
import uvicorn
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from sqlalchemy.exc import SQLAlchemyError
from starlette.middleware.base import RequestResponseEndpoint
from structlog.contextvars import bind_contextvars, reset_contextvars

from app.api.routes.actions import router as actions_router
from app.api.routes.auth import router as auth_router
from app.api.routes.conversations import router as conversations_router
from app.api.routes.daily import router as daily_router
from app.api.routes.emails import router as emails_router
from app.api.routes.extraction import router as extraction_router
from app.api.routes.guardrails import router as guardrails_router
from app.api.routes.health import router as health_router
from app.api.routes.integrations import router as integrations_router
from app.api.routes.memories import router as memories_router
from app.api.routes.notifications import router as notifications_router
from app.api.routes.organizations import invitations_router
from app.api.routes.organizations import router as organizations_router
from app.api.routes.work import commitments_router, tasks_router
from app.api.routes.workspaces import router as workspaces_router
from app.core.config import Settings, get_settings
from app.domains.daily import DailyError
from app.domains.extraction import ExtractionError
from app.domains.guardrails import GuardrailsError
from app.domains.work import WorkError
from app.infrastructure.redis import RedisClient
from app.lifespan import lifespan
from app.memory.types import MemoryError
from app.observability.logfire import observer as logfire_observer
from app.services.action_execution import ActionExecutionError

logger = structlog.get_logger(__name__)


class DomainErrorLike(Protocol):
    """Structural type for domain errors carrying an HTTP status and code."""

    status_code: int
    code: str


class QueryFreeAccessLog(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if isinstance(args, tuple) and len(args) >= 3 and isinstance(args[2], str):
            arguments = list(args)
            arguments[2] = args[2].split("?", 1)[0]
            record.args = tuple(arguments)
        return True


def create_application(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    application = FastAPI(
        title=settings.application_name,
        version=settings.application_version,
        lifespan=lifespan,
    )
    application.state.settings = settings
    application.state.started = False
    application.state.shutting_down = False
    application.state.job_queue = None
    application.state.redis_client = RedisClient(
        url=settings.redis_url,
        max_connections=settings.redis_max_connections,
        socket_connect_timeout=settings.redis_socket_timeout,
        socket_timeout=settings.redis_socket_timeout,
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.frontend_origin],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    routers = [
        (actions_router, "/api/v1"),
        (health_router, "/api/v1"),
        (auth_router, "/api/v1"),
        (organizations_router, "/api/v1"),
        (invitations_router, "/api/v1"),
        (workspaces_router, "/api/v1"),
        (conversations_router, "/api/v1"),
        (memories_router, "/api/v1"),
        (tasks_router, "/api/v1"),
        (commitments_router, "/api/v1"),
        (daily_router, "/api/v1"),
        (extraction_router, "/api/v1"),
        (guardrails_router, "/api/v1"),
        (integrations_router, "/api/v1"),
        (emails_router, "/api/v1"),
        (notifications_router, "/api/v1"),
    ]
    for router, prefix in routers:
        application.include_router(router, prefix=prefix)

    access_logger = logging.getLogger("uvicorn.access")
    if not any(isinstance(item, QueryFreeAccessLog) for item in access_logger.filters):
        access_logger.addFilter(QueryFreeAccessLog())

    @application.middleware("http")
    async def correlate_request(request: Request, call_next: RequestResponseEndpoint) -> Response:
        try:
            request_id = UUID(request.headers.get("X-Request-ID", "")).hex
        except (ValueError, AttributeError):
            request_id = uuid4().hex
        request.state.request_id = request_id
        context = bind_contextvars(request_id=request_id)
        started = time.perf_counter()
        response_status = 500
        try:
            response = await call_next(request)
            response_status = response.status_code
            response.headers["X-Request-ID"] = request_id
            return response
        finally:
            logger.info(
                "request_completed",
                method=request.method,
                path=request.url.path,
                status_code=response_status,
                duration_ms=round((time.perf_counter() - started) * 1000, 2),
            )
            reset_contextvars(**context)

    @application.exception_handler(RequestValidationError)
    async def validation_error_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        errors = [
            {key: error[key] for key in ("type", "loc", "msg") if key in error}
            for error in exc.errors()
        ]
        return JSONResponse(
            status_code=422,
            content={
                "detail": errors,
                "code": "invalid_request",
                "request_id": request.state.request_id,
            },
        )

    @application.exception_handler(Exception)
    async def unexpected_error_handler(request: Request, exc: Exception) -> JSONResponse:
        request_id = getattr(request.state, "request_id", uuid4().hex)
        logger.error("request_failed", request_id=request_id, exception_type=type(exc).__name__)
        return JSONResponse(
            status_code=500,
            content={
                "detail": "The request could not be completed.",
                "code": "internal_error",
                "request_id": request_id,
            },
            headers={"X-Request-ID": request_id},
        )

    error_classes = [DailyError, MemoryError, ExtractionError, GuardrailsError, WorkError]
    for err_class in error_classes:

        @application.exception_handler(err_class)
        async def generic_domain_error_handler(_: Request, exc: Exception) -> JSONResponse:
            domain_error = cast(DomainErrorLike, exc)
            return JSONResponse(
                status_code=domain_error.status_code,
                content={"detail": str(exc), "code": domain_error.code},
            )

    @application.exception_handler(ActionExecutionError)
    async def action_execution_error_handler(_: Request, exc: ActionExecutionError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": str(exc.detail), "code": exc.code},
        )

    @application.exception_handler(SQLAlchemyError)
    async def database_error_handler(request: Request, exc: SQLAlchemyError) -> JSONResponse:
        request_id = getattr(request.state, "request_id", uuid4().hex)
        logger.error("database_error", request_id=request_id, exception_type=type(exc).__name__)
        return JSONResponse(
            status_code=500,
            content={
                "detail": "A database error occurred.",
                "code": "database_error",
                "request_id": request_id,
            },
            headers={"X-Request-ID": request_id},
        )

    logfire_observer.configure_from_settings(
        service_name=settings.logfire_service_name,
        environment=settings.logfire_environment or settings.environment,
        token=settings.logfire_token,
        enabled=settings.logfire_enabled,
    )
    if logfire_observer.enabled:
        logfire_observer.instrument_fastapi(application)

    return application


app = create_application()

if __name__ == "__main__":
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
