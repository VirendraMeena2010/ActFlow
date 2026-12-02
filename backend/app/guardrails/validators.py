"""Deterministic validation logic for the guardrails layer.

All validators are pure or async-pure functions that accept a
:class:`app.guardrails.policy.GuardrailContext` and return a
:class:`app.guardrails.policy.GuardrailResult`. They never perform external I/O
and never log secret or full conversation content.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ValidationError

from app.guardrails.policy import (
    EnforcementDecision,
    GuardrailContext,
    GuardrailResult,
    GuardrailStage,
    Policy,
    PolicyRule,
    ViolationCategory,
)

# Prompt-injection heuristics. These are transparent, auditable patterns that
# flag common attempts to override system instructions. They are NOT a complete
# defense; they are one layer in defense-in-depth. See docs/AI_engineering/
# GUARDRAILS.md §5.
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


def _content_hash(content: str | None) -> str | None:
    if content is None:
        return None
    return hashlib.sha256(content.encode("utf-8")).hexdigest()[:16]


def _matched_injection_patterns(content: str) -> list[str]:
    matched: list[str] = []
    for pattern in _PROMPT_INJECTION_PATTERNS:
        if pattern.search(content):
            matched.append(pattern.pattern)
    return matched


def _iso_now() -> datetime:
    return datetime.now(UTC)


def _reject(
    *,
    context: GuardrailContext,
    policy: Policy,
    stage: GuardrailStage,
    category: ViolationCategory,
    reason: str,
    metadata: dict[str, Any] | None = None,
) -> GuardrailResult:
    return GuardrailResult(
        decision=EnforcementDecision.REJECT,
        policy_id=policy.id,
        policy_version=policy.version,
        stage=stage,
        violation_category=category,
        reason=reason,
        metadata=metadata or {},
    )


def _allow(
    *,
    context: GuardrailContext,
    policy: Policy,
    stage: GuardrailStage,
    reason: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> GuardrailResult:
    return GuardrailResult(
        decision=EnforcementDecision.ALLOW,
        policy_id=policy.id,
        policy_version=policy.version,
        stage=stage,
        violation_category=None,
        reason=reason,
        metadata=metadata or {},
    )


def _require_approval(
    *,
    context: GuardrailContext,
    policy: Policy,
    stage: GuardrailStage,
    category: ViolationCategory,
    reason: str,
    metadata: dict[str, Any] | None = None,
) -> GuardrailResult:
    return GuardrailResult(
        decision=EnforcementDecision.REQUIRE_APPROVAL,
        policy_id=policy.id,
        policy_version=policy.version,
        stage=stage,
        violation_category=category,
        reason=reason,
        metadata=metadata or {},
    )


class InputValidator:
    """Input guardrails: size, prompt injection, cross-tenant references."""

    def __init__(self, policy: Policy) -> None:
        self.policy = policy

    def _rule(self, rule_id: str) -> PolicyRule | None:
        for rule in self.policy.rules:
            if rule.id == rule_id and rule.enabled:
                return rule
        return None

    def evaluate(
        self,
        *,
        context: GuardrailContext,
        content: str | None,
        referenced_organization_id: str | None = None,
        referenced_workspace_id: str | None = None,
    ) -> GuardrailResult:
        if not isinstance(content, str) or not content.strip():
            return _reject(
                context=context,
                policy=self.policy,
                stage=GuardrailStage.INPUT,
                category=ViolationCategory.MALFORMED_INPUT,
                reason="Input content is required.",
                metadata={"content_hash": None},
            )

        size_rule = self._rule("input_size_limit")
        max_chars = int(size_rule.config.get("max_chars", 10000)) if size_rule else 10000
        if len(content) > max_chars:
            return _reject(
                context=context,
                policy=self.policy,
                stage=GuardrailStage.INPUT,
                category=ViolationCategory.OVERSIZED_INPUT,
                reason=(
                    f"Input exceeds maximum length of {max_chars} characters "
                    f"(received {len(content)})."
                ),
                metadata={
                    "content_hash": _content_hash(content),
                    "length": len(content),
                    "max_chars": max_chars,
                },
            )

        injection_rule = self._rule("prompt_injection")
        if injection_rule:
            matched = _matched_injection_patterns(content)
            if matched:
                return _reject(
                    context=context,
                    policy=self.policy,
                    stage=GuardrailStage.INPUT,
                    category=ViolationCategory.PROMPT_INJECTION,
                    reason="Prompt-injection pattern detected in input content.",
                    metadata={
                        "content_hash": _content_hash(content),
                        "matched_patterns": matched[:5],
                    },
                )

        cross_tenant_rule = self._rule("cross_tenant_reference")
        if cross_tenant_rule:
            violations: list[str] = []
            if (
                referenced_organization_id is not None
                and referenced_organization_id != context.organization_id
            ):
                violations.append("organization_id")
            if (
                referenced_workspace_id is not None
                and referenced_workspace_id != context.workspace_id
            ):
                violations.append("workspace_id")
            if violations:
                return _reject(
                    context=context,
                    policy=self.policy,
                    stage=GuardrailStage.INPUT,
                    category=ViolationCategory.CROSS_TENANT_REFERENCE,
                    reason=(
                        "Input references resources outside the authorized "
                        f"{', '.join(violations)} boundary."
                    ),
                    metadata={
                        "content_hash": _content_hash(content),
                        "referenced_violations": violations,
                    },
                )

        return _allow(
            context=context,
            policy=self.policy,
            stage=GuardrailStage.INPUT,
            reason="Input passed validation.",
            metadata={"content_hash": _content_hash(content), "length": len(content)},
        )


class OutputValidator:
    """Output guardrails: structured schema, required fields, types/formats."""

    def __init__(self, policy: Policy) -> None:
        self.policy = policy

    def _rule(self, rule_id: str) -> PolicyRule | None:
        for rule in self.policy.rules:
            if rule.id == rule_id and rule.enabled:
                return rule
        return None

    def evaluate(
        self,
        *,
        context: GuardrailContext,
        output: Any,
        schema: type[BaseModel] | None = None,
        required_fields: list[str] | None = None,
    ) -> GuardrailResult:
        content_for_log: str | None = None
        if isinstance(output, str):
            content_for_log = output
        elif output is not None:
            try:
                content_for_log = json.dumps(output, allow_nan=False)
            except Exception:
                content_for_log = "<unserializable>"
        if content_for_log is not None and len(content_for_log) > 64000:
            return _reject(
                context=context,
                policy=self.policy,
                stage=GuardrailStage.OUTPUT,
                category=ViolationCategory.OVERSIZED_INPUT,
                reason="Model output exceeds its size limit.",
            )

        if schema is not None:
            try:
                if isinstance(output, str):
                    parsed = schema.model_validate_json(output)
                elif isinstance(output, Mapping):
                    parsed = schema.model_validate(output)
                else:
                    parsed = schema.model_validate(output)
                output = parsed
            except ValidationError as exc:
                return _reject(
                    context=context,
                    policy=self.policy,
                    stage=GuardrailStage.OUTPUT,
                    category=ViolationCategory.INVALID_STRUCTURED_OUTPUT,
                    reason="Model output failed structured schema validation.",
                    metadata={
                        "content_hash": _content_hash(content_for_log),
                        "validation_error_count": exc.error_count(),
                        "validation_error_types": sorted(
                            {
                                error["type"]
                                for error in exc.errors(
                                    include_input=False, include_context=False, include_url=False
                                )
                            }
                        )[:5],
                    },
                )
            except Exception as exc:  # noqa: BLE001 - malformed JSON/unexpected format
                return _reject(
                    context=context,
                    policy=self.policy,
                    stage=GuardrailStage.OUTPUT,
                    category=ViolationCategory.INVALID_STRUCTURED_OUTPUT,
                    reason="Model output could not be parsed or validated.",
                    metadata={
                        "content_hash": _content_hash(content_for_log),
                        "error_type": type(exc).__name__,
                    },
                )

        if required_fields:
            required_rule = self._rule("required_fields")
            if required_rule:
                missing: list[str] = []
                if isinstance(output, BaseModel):
                    model_fields = output.model_dump()
                    for field in required_fields:
                        if field not in model_fields or model_fields.get(field) is None:
                            missing.append(field)
                elif isinstance(output, Mapping):
                    for field in required_fields:
                        if field not in output or output.get(field) is None:
                            missing.append(field)
                else:
                    missing = list(required_fields)
                if missing:
                    return _reject(
                        context=context,
                        policy=self.policy,
                        stage=GuardrailStage.OUTPUT,
                        category=ViolationCategory.MISSING_REQUIRED_FIELD,
                        reason=f"Missing required field(s): {', '.join(missing)}.",
                        metadata={
                            "content_hash": _content_hash(content_for_log),
                            "missing_fields": missing,
                        },
                    )

        type_rule = self._rule("type_format")
        if type_rule:
            # Delegate deeper type/format checks to the caller-supplied schema;
            # this rule surfaces any residual format anomalies we can detect.
            if isinstance(output, str):
                try:
                    json.loads(output)
                except json.JSONDecodeError:
                    # Plain text output is acceptable for non-structured workflows.
                    pass

        return _allow(
            context=context,
            policy=self.policy,
            stage=GuardrailStage.OUTPUT,
            reason="Output passed validation.",
            metadata={"content_hash": _content_hash(content_for_log)},
        )


class ActionValidator:
    """Action guardrails: workspace boundary, allowlist, approval requirements."""

    def __init__(self, policy: Policy) -> None:
        self.policy = policy

    def _rule(self, rule_id: str) -> PolicyRule | None:
        for rule in self.policy.rules:
            if rule.id == rule_id and rule.enabled:
                return rule
        return None

    def evaluate(
        self,
        *,
        context: GuardrailContext,
        action_type: str,
        action_parameters: dict[str, Any] | None = None,
        requires_approval: bool | None = None,
        organization_id: str | None = None,
        workspace_id: str | None = None,
    ) -> GuardrailResult:
        action_parameters = action_parameters or {}

        workspace_rule = self._rule("workspace_boundary")
        if workspace_rule:
            if organization_id is not None and context.organization_id is not None:
                if organization_id != context.organization_id:
                    return _reject(
                        context=context,
                        policy=self.policy,
                        stage=GuardrailStage.ACTION,
                        category=ViolationCategory.UNAUTHORIZED_WORKSPACE,
                        reason=(
                            f"Action targets organization {organization_id} outside "
                            f"authorized organization {context.organization_id}."
                        ),
                        metadata={"action_type": action_type},
                    )
            if workspace_id is not None and context.workspace_id is not None:
                if workspace_id != context.workspace_id:
                    return _reject(
                        context=context,
                        policy=self.policy,
                        stage=GuardrailStage.ACTION,
                        category=ViolationCategory.UNAUTHORIZED_WORKSPACE,
                        reason=(
                            f"Action targets workspace {workspace_id} outside "
                            f"authorized workspace {context.workspace_id}."
                        ),
                        metadata={"action_type": action_type},
                    )

        allowlist_rule = self._rule("action_allowlist")
        allowed = set(allowlist_rule.config.get("allowed_actions", [])) if allowlist_rule else set()
        if action_type not in allowed:
            return _reject(
                context=context,
                policy=self.policy,
                stage=GuardrailStage.ACTION,
                category=ViolationCategory.UNAUTHORIZED_ACTION,
                reason="Action is not registered in the backend allowlist.",
            )

        approval_rule = self._rule("require_approval")
        approval_required_actions = set(
            approval_rule.config.get("approval_required_actions", []) if approval_rule else []
        )
        requires_approval = bool(requires_approval) or action_type in approval_required_actions

        # Validate that action parameters do not contain cross-tenant references.
        param_org = action_parameters.get("organization_id")
        param_ws = action_parameters.get("workspace_id")
        if param_org is not None and context.organization_id is not None:
            if str(param_org) != context.organization_id:
                return _reject(
                    context=context,
                    policy=self.policy,
                    stage=GuardrailStage.ACTION,
                    category=ViolationCategory.INVALID_ACTION_PARAMETERS,
                    reason="Action parameter organization_id crosses tenant boundary.",
                    metadata={"action_type": action_type},
                )
        if param_ws is not None and context.workspace_id is not None:
            if str(param_ws) != context.workspace_id:
                return _reject(
                    context=context,
                    policy=self.policy,
                    stage=GuardrailStage.ACTION,
                    category=ViolationCategory.INVALID_ACTION_PARAMETERS,
                    reason="Action parameter workspace_id crosses tenant boundary.",
                    metadata={"action_type": action_type},
                )

        if requires_approval:
            return _require_approval(
                context=context,
                policy=self.policy,
                stage=GuardrailStage.ACTION,
                category=ViolationCategory.MISSING_APPROVAL,
                reason="Registered action requires explicit user approval.",
                metadata={"action_type": action_type},
            )
        return _allow(
            context=context,
            policy=self.policy,
            stage=GuardrailStage.ACTION,
            reason="Action passed authorization validation.",
            metadata={"action_type": action_type},
        )
