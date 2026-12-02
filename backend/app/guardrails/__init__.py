"""Centralized AI Guardrails and Policy Enforcement Layer for ActFlow.

This module provides reusable input, output, and action guardrails that are
enforced by the backend independent of model-generated decisions. It is
intentionaly dependency-light: only the existing stdlib, pydantic, SQLAlchemy,
and structlog conventions already used by ActFlow.
"""

from app.guardrails.errors import GuardrailsError
from app.guardrails.policy import (
    EnforcementDecision,
    GuardrailContext,
    GuardrailResult,
    GuardrailStage,
    Policy,
    PolicyRegistry,
    PolicyRule,
    ViolationCategory,
    build_default_registry,
)
from app.guardrails.service import GuardrailsService

__all__ = [
    "GuardrailsError",
    "EnforcementDecision",
    "GuardrailContext",
    "GuardrailResult",
    "GuardrailStage",
    "Policy",
    "PolicyRegistry",
    "PolicyRule",
    "ViolationCategory",
    "build_default_registry",
    "GuardrailsService",
]
