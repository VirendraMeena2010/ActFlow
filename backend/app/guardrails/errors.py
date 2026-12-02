"""Guardrails error types.

All guardrail failures surface through :class:`GuardrailsError` so callers and
HTTP exception handlers can map them to consistent, redacted responses without
exposing internal diagnostics.
"""

from typing import Any


class GuardrailsError(Exception):
    """Raised when a guardrail evaluation or enforcement fails."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 400,
        code: str = "guardrails_error",
        details: dict[str, Any] | None = None,
    ) -> None:
        self.message = message
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.details = details or {}
