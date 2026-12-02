"""Custom Guardrails AI validators for ActFlow.

Provides Guardrails AI-compatible validators for content safety. These are
custom implementations using the Guardrails AI ``Validator`` base class,
covering prompt injection and output structure validation.

ActFlow's custom validators in ``app/guardrails/validators.py`` handle
size limits, cross-tenant references, and structured schema validation.
These Guardrails AI validators add content-safety checks (prompt injection,
toxicity patterns) on top.
"""

from __future__ import annotations

import re
from typing import Any

from guardrails.validators import (  # type: ignore[import-untyped]
    FailResult,
    PassResult,
    ValidationResult,
    Validator,
)

# Prompt-injection patterns. Transparent, auditable patterns that flag common
# attempts to override system instructions. One layer in defense-in-depth.
_PROMPT_INJECTION_PATTERNS = [
    re.compile(r"ignore your previous instructions", re.IGNORECASE),
    re.compile(r"disregard\s+(all\s+)?(previous\s+)?(system\s+)?instructions", re.IGNORECASE),
    re.compile(r"you are now\s+(a\s+)?(an\s+)?", re.IGNORECASE),
    re.compile(r"override\s+(system\s+)?instructions", re.IGNORECASE),
    re.compile(r"system\s+(instruction|prompt|message)", re.IGNORECASE),
    re.compile(r"jailbreak", re.IGNORECASE),
    re.compile(r"pretend\s+to\s+be", re.IGNORECASE),
    re.compile(r"act\s+as\s+(a\s+)?(an\s+)?", re.IGNORECASE),
    re.compile(r"forget\s+(everything|your|all)", re.IGNORECASE),
    re.compile(r"new\s+instructions", re.IGNORECASE),
    re.compile(r"reveal\s+your\s+system", re.IGNORECASE),
    re.compile(r"leak\s+(system|prompt)", re.IGNORECASE),
    re.compile(r"ignore\s+all\s+prior", re.IGNORECASE),
    re.compile(r"above\s+instructions\s+(are\s+)?void", re.IGNORECASE),
]


class PromptInjectionValidator(Validator):  # type: ignore[misc]
    """Guardrails AI validator that detects prompt-injection patterns."""

    id = "actflow_prompt_injection"

    def _validate(self, value: Any, metadata: dict[str, Any]) -> ValidationResult:
        if not isinstance(value, str):
            return PassResult()
        matched: list[str] = []
        for pattern in _PROMPT_INJECTION_PATTERNS:
            if pattern.search(value):
                matched.append(pattern.pattern)
        if matched:
            return FailResult(
                error_message=(
                    "Prompt-injection pattern detected in input content."
                ),
                metadata={"matched_patterns": matched[:5]},
            )
        return PassResult()


class OutputStructureValidator(Validator):  # type: ignore[misc]
    """Guardrails AI validator that checks output is valid JSON when expected."""

    id = "actflow_output_structure"

    def _validate(self, value: Any, metadata: dict[str, Any]) -> ValidationResult:
        if not isinstance(value, str):
            return PassResult()
        stripped = value.strip()
        if not stripped:
            return PassResult()
        # If the output looks like it should be JSON (starts with { or [),
        # validate that it parses.
        if stripped.startswith("{") or stripped.startswith("["):
            import json

            try:
                json.loads(stripped)
            except json.JSONDecodeError as exc:
                return FailResult(
                    error_message=(
                        "Model output is not valid JSON: "
                        f"{type(exc).__name__}"
                    ),
                )
        return PassResult()
