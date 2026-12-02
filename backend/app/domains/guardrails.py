"""Guardrails domain error type.

Re-exports the guardrails error so the domain layer follows the same
``app.domains.<module>.<Module>Error`` convention used by daily, extraction, and
work.
"""

from app.guardrails.errors import GuardrailsError

__all__ = ["GuardrailsError"]
