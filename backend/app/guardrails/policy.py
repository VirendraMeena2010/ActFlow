"""Core policy models, enforcement decisions, and the policy registry.

The guardrails layer is policy-driven: every evaluation runs against a named,
versioned policy composed of typed rules. Policies are versionable so that
behavior changes are explicit and auditable rather than silently drifted.

Decisions use three outcomes:

* ``allow`` — the request/output/action may proceed.
* ``reject`` — the request/output/action is blocked.
* ``require_approval`` — the item may proceed only after explicit user approval.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any


class EnforcementDecision(StrEnum):
    ALLOW = "allow"
    REJECT = "reject"
    REQUIRE_APPROVAL = "require_approval"


class ViolationCategory(StrEnum):
    MALFORMED_INPUT = "malformed_input"
    OVERSIZED_INPUT = "oversized_input"
    PROMPT_INJECTION = "prompt_injection"
    CROSS_TENANT_REFERENCE = "cross_tenant_reference"
    UNAUTHORIZED_WORKSPACE = "unauthorized_workspace"
    INVALID_STRUCTURED_OUTPUT = "invalid_structured_output"
    MISSING_REQUIRED_FIELD = "missing_required_field"
    INVALID_TYPE_FORMAT = "invalid_type_format"
    UNSUPPORTED_CLAIM = "unsupported_claim"
    UNAUTHORIZED_ACTION = "unauthorized_action"
    MISSING_APPROVAL = "missing_approval"
    INVALID_ACTION_PARAMETERS = "invalid_action_parameters"
    PROVIDER_FAILURE = "provider_failure"
    TIMEOUT = "timeout"
    UNEXPECTED_ERROR = "unexpected_error"


class GuardrailStage(StrEnum):
    INPUT = "input"
    OUTPUT = "output"
    ACTION = "action"


@dataclass(frozen=True)
class PolicyRule:
    """A single rule within a policy."""

    id: str
    type: str
    enabled: bool = True
    config: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Policy:
    """A versionable policy definition composed of typed rules."""

    id: str
    version: int
    name: str
    description: str
    rules: tuple[PolicyRule, ...]
    enabled: bool = True
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass(frozen=True)
class GuardrailResult:
    """The outcome of evaluating a guardrail stage."""

    decision: EnforcementDecision
    policy_id: str
    policy_version: int
    stage: GuardrailStage
    violation_category: ViolationCategory | None
    reason: str | None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class GuardrailContext:
    """Authoritative context used for every guardrail evaluation.

    Identity and workspace fields are supplied by the application backend from
    the authenticated session; they are never derived from model output or
    caller-supplied claims.
    """

    request_id: str
    correlation_id: str
    workflow: str
    user_id: str | None = None
    organization_id: str | None = None
    workspace_id: str | None = None
    timestamp: datetime = field(default_factory=lambda: datetime.now(UTC))


class PolicyRegistry:
    """In-memory registry of versioned policies keyed by policy id."""

    def __init__(self) -> None:
        self._policies: dict[str, Policy] = {}

    def register(self, policy: Policy) -> None:
        """Register (or replace) a policy. Registration is idempotent by id."""
        self._policies[policy.id] = policy

    def get(self, policy_id: str) -> Policy | None:
        return self._policies.get(policy_id)

    def list(self) -> list[Policy]:
        return list(self._policies.values())


def _rule(rule_id: str, rule_type: str, *, enabled: bool = True, **config: Any) -> PolicyRule:
    return PolicyRule(id=rule_id, type=rule_type, enabled=enabled, config=dict(config))


def build_default_registry() -> PolicyRegistry:
    """Build the default policy registry.

    These policies encode the MVP guardrail surface described in
    ``docs/AI_engineering/GUARDRAILS.md``. They are intentionally conservative
    and fail-closed: unknown or missing policies result in rejection rather
    than silent bypass.
    """
    registry = PolicyRegistry()

    registry.register(
        Policy(
            id="input_validation_policy",
            version=1,
            name="AI input validation",
            description=(
                "Validates user/AI inputs for size, prompt injection, and cross-tenant references."
            ),
            rules=(
                _rule("input_size_limit", "input_size_limit", max_chars=10000),
                _rule("prompt_injection", "prompt_injection"),
                _rule("cross_tenant_reference", "cross_tenant_reference"),
            ),
        )
    )

    registry.register(
        Policy(
            id="output_validation_policy",
            version=1,
            name="AI output validation",
            description=(
                "Validates model structured outputs for schema, required fields, and types."
            ),
            rules=(
                _rule("structured_output", "structured_output"),
                _rule("required_fields", "required_fields"),
                _rule("type_format", "type_format"),
            ),
        )
    )

    registry.register(
        Policy(
            id="action_authorization_policy",
            version=2,
            name="AI action authorization",
            description=(
                "Enforces server-side authorization, workspace boundaries, and "
                "approval requirements for AI-proposed actions."
            ),
            rules=(
                _rule("workspace_boundary", "workspace_boundary"),
                _rule("action_allowlist", "action_allowlist", allowed_actions=[]),
                _rule(
                    "require_approval",
                    "require_approval",
                    approval_required_actions=[
                        "send_email",
                        "create_calendar_event",
                        "update_calendar_event",
                        "delete_calendar_event",
                    ],
                ),
            ),
        )
    )

    return registry
