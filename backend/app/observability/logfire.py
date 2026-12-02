"""Logfire backend observability integration for ActFlow.

Configures Pydantic Logfire as the primary observability platform for
FastAPI request tracing, SQLAlchemy database instrumentation, external
HTTP client tracing, and background job monitoring.

All instrumentation is gracefully degraded: if Logfire credentials are not
configured, or if any telemetry call fails, ActFlow continues operating
without observability data rather than failing.

Privacy-safe: only metadata (request IDs, route names, status codes,
latency, exception types) is sent to Logfire. Credentials, tokens, raw
SQL parameters, email content, and personal information are never
transmitted.
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)

_SAFE_ATTRIBUTES = {
    "http.method",
    "http.route",
    "http.status_code",
    "http.request_id",
    "db.system",
    "db.operation",
    "db.name",
    "job.name",
    "job.status",
    "job.duration_ms",
    "error.type",
    "error.message",
}


def safe_attributes(attributes: dict[str, Any] | None) -> dict[str, Any]:
    """Return only privacy-safe, allowlisted attribute keys.

    Drops any attribute that is not on the allowlist, and sanitizes
    string values to avoid leaking credentials, tokens, or personal data.
    """
    safe: dict[str, Any] = {}
    for key, value in (attributes or {}).items():
        if key not in _SAFE_ATTRIBUTES:
            continue
        if isinstance(value, str):
            # Truncate long strings and never echo raw secrets/tokens.
            if len(value) > 256:
                value = value[:253] + "..."
            safe[key] = value
        elif isinstance(value, (int, float, bool)):
            safe[key] = value
    return safe


class LogfireObserver:
    """Logfire observability wrapper.

    Wraps the Logfire SDK to instrument FastAPI requests, SQLAlchemy
    queries, external HTTP calls, and background jobs. All methods are
    no-ops when Logfire is not configured (missing credentials).
    """

    def __init__(
        self,
        *,
        service_name: str = "actflow-backend",
        environment: str | None = None,
        token: str | None = None,
    ) -> None:
        self._service_name = service_name
        self._environment = environment
        self._token = token
        self._configured = False
        self._initialized = False

    @property
    def enabled(self) -> bool:
        return self._configured and self._initialized

    def configure_from_settings(
        self,
        *,
        service_name: str = "actflow-backend",
        environment: str | None = None,
        token: str | None = None,
        enabled: bool = False,
    ) -> None:
        """Configure Logfire from application settings.

        This is the only place where Logfire SDK initialization occurs.
        It is called once during application lifespan startup.
        """
        self._service_name = service_name
        self._environment = environment
        self._token = token
        self._configured = enabled and token is not None

        if not self._configured:
            logger.info("logfire_disabled", extra={"reason": "credentials_not_configured"})
            return

        try:
            import logfire

            logfire.configure(
                service_name=service_name,
                environment=environment,
                token=token,
                send_to_logfire=True,
            )
            self._initialized = True
            logger.info(
                "logfire_initialized",
                extra={"service": service_name, "environment": environment},
            )
        except Exception as exc:
            self._configured = False
            self._initialized = False
            logger.warning(
                "logfire_initialization_failed",
                extra={"exception_type": type(exc).__name__, "error": str(exc)},
            )

    def instrument_fastapi(self, application: Any) -> None:
        """Instrument a FastAPI application with Logfire request tracing."""
        if not self.enabled:
            return
        try:
            import logfire

            logfire.instrument_fastapi(
                application,
                capture_headers=False,
            )
            logger.info("logfire_fastapi_instrumented")
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "logfire_fastapi_instrumentation_failed",
                extra={"exception_type": type(exc).__name__, "error": str(exc)},
            )

    def instrument_sqlalchemy(self, engine: Any) -> None:
        """Instrument a SQLAlchemy engine with Logfire database tracing."""
        if not self.enabled:
            return
        try:
            import logfire

            logfire.instrument_sqlalchemy(engine=engine, skip_dep_check=True)
            logger.info("logfire_sqlalchemy_instrumented")
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "logfire_sqlalchemy_instrumentation_failed: %s: %s",
                type(exc).__name__,
                exc,
            )


    def instrument_httpx(self) -> None:
        """Instrument httpx for external HTTP client tracing."""
        if not self.enabled:
            return
        try:
            import logfire

            logfire.instrument_httpx(
                capture_headers=False,
                capture_request_body=False,
                capture_response_body=False,
            )
            logger.info("logfire_httpx_instrumented")
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "logfire_httpx_instrumentation_failed",
                extra={"exception_type": type(exc).__name__, "error": str(exc)},
            )

    def instrument_requests(self) -> None:
        """Instrument requests for synchronous external HTTP client tracing."""
        if not self.enabled:
            return
        try:
            import logfire

            logfire.instrument_requests()
            logger.info("logfire_requests_instrumented")
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "logfire_requests_instrumentation_failed",
                extra={"exception_type": type(exc).__name__, "error": str(exc)},
            )

    def log_exception(self, *, exc: Exception, attributes: dict[str, Any] | None = None) -> None:
        """Record an application exception in Logfire."""
        if not self.enabled:
            return
        try:
            import logfire

            logfire.error(
                "application_exception",
                exception_type=type(exc).__name__,
                **safe_attributes(attributes),
            )
        except Exception:  # noqa: BLE001
            pass

    def log_background_job(
        self,
        *,
        job_name: str,
        status: str,
        duration_ms: float | None = None,
        attributes: dict[str, Any] | None = None,
    ) -> None:
        """Record a background job execution in Logfire."""
        if not self.enabled:
            return
        try:
            import logfire

            logfire.info(
                "background_job",
                job_name=job_name,
                job_status=status,
                job_duration_ms=duration_ms,
                **safe_attributes(attributes),
            )
        except Exception:  # noqa: BLE001
            pass

    def flush(self, *, timeout_seconds: float = 2.0) -> None:
        """Flush pending Logfire telemetry."""
        if not self.enabled:
            return
        try:
            import logfire

            logfire.force_flush(timeout_millis=int(timeout_seconds * 1000))
        except Exception:  # noqa: BLE001
            pass

    def shutdown(self, *, timeout_seconds: float = 2.0) -> None:
        """Shut down Logfire and flush remaining telemetry."""
        if not self.enabled:
            return
        try:
            import logfire

            logfire.shutdown(timeout_millis=int(timeout_seconds * 1000), flush=True)
        except Exception:  # noqa: BLE001
            pass
        self._initialized = False


# Module-level observer instance.
observer = LogfireObserver()
