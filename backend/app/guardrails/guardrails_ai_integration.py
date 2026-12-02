"""Guardrails AI integration for ActFlow.

Wraps Guardrails AI ``Validator`` classes to provide content-safety validation
on top of ActFlow's custom guardrails. Guardrails AI's ``Validator`` base
class and ``PassResult``/``FailResult`` types are used for structured,
typed validation results. ActFlow retains authorization, tenant isolation,
workspace boundaries, and approval rules.

Guardrails AI's ``Guard`` class is designed for RAIL-formatted structured
output validation (field-mapped validators), not raw string validation.
ActFlow therefore invokes validators directly via their ``_validate`` method,
which is the supported extension point for custom validators.

All Guardrails AI evaluations are fail-closed: a Guardrails AI rejection or
error results in a ``GuardrailResult`` with decision ``reject``.
"""

from __future__ import annotations

import json
from typing import Any

from guardrails.validators import ValidationResult  # type: ignore[import-untyped]
from pydantic import BaseModel

from app.guardrails.guardrails_ai_validators import (
    OutputStructureValidator,
    PromptInjectionValidator,
)
from app.guardrails.policy import (
    EnforcementDecision,
    GuardrailContext,
    GuardrailResult,
    GuardrailStage,
    Policy,
    ViolationCategory,
)


def _reject_result(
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
        metadata=metadata or {"source": "guardrails_ai"},
    )


def _allow_result(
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
        metadata=metadata or {"source": "guardrails_ai"},
    )


class GuardrailsAIGuard:
    """Wrapper around Guardrails AI validators for ActFlow guardrail policies.

    Provides two validation entry points:

    * ``validate_input`` - checks user/AI input for prompt injection using
      Guardrails AI's ``PromptInjectionValidator``.
    * ``validate_output`` - validates model output against a Pydantic schema
      using Guardrails AI's ``OutputStructureValidator`` plus Pydantic model
      validation via ``Guard.for_pydantic()`` when a schema is provided.

    Fail-closed: any Guardrails AI rejection or exception produces a rejected
    :class:`GuardrailResult`.
    """

    def __init__(self) -> None:
        # Register custom Guardrails AI validators with the framework registry.
        from guardrails.validators import register_validator

        register_validator("actflow_prompt_injection", ["string"])(PromptInjectionValidator)
        register_validator("actflow_output_structure", ["string"])(OutputStructureValidator)
        self._input_validator = PromptInjectionValidator()
        self._output_structure_validator = OutputStructureValidator()

    def validate_input(
        self,
        *,
        context: GuardrailContext,
        policy: Policy,
        content: str | None,
    ) -> GuardrailResult:
        if not isinstance(content, str) or not content.strip():
            return _reject_result(
                context=context,
                policy=policy,
                stage=GuardrailStage.INPUT,
                category=ViolationCategory.MALFORMED_INPUT,
                reason="Input content is required.",
            )
        try:
            result = self._input_validator._validate(content, {})
        except Exception as exc:  # noqa: BLE001 - fail-closed on Guardrails AI error
            return _reject_result(
                context=context,
                policy=policy,
                stage=GuardrailStage.INPUT,
                category=ViolationCategory.UNEXPECTED_ERROR,
                reason=f"Guardrails AI input validation error: {type(exc).__name__}",
            )
        if not self._is_pass(result):
            return _reject_result(
                context=context,
                policy=policy,
                stage=GuardrailStage.INPUT,
                category=ViolationCategory.PROMPT_INJECTION,
                reason="Guardrails AI input validation failed.",
            )
        return _allow_result(
            context=context,
            policy=policy,
            stage=GuardrailStage.INPUT,
            reason="Guardrails AI input validation passed.",
        )

    def validate_output(
        self,
        *,
        context: GuardrailContext,
        policy: Policy,
        output: Any,
        schema: type[BaseModel] | None = None,
    ) -> GuardrailResult:
        # Schema-based structured output validation via Guard.for_pydantic.
        if schema is not None:
            try:
                from guardrails import Guard  # type: ignore[import-untyped]

                guard = Guard.for_pydantic(output_class=schema)
                guard.configure(allow_metrics_collection=False)
                raw_output = (
                    output
                    if isinstance(output, str)
                    else output.model_dump_json()
                    if isinstance(output, BaseModel)
                    else json.dumps(output, allow_nan=False)
                )
                result = guard.validate(raw_output, num_reasks=0)
                if getattr(result, "validation_passed", False) is not True:
                    return _reject_result(
                        context=context,
                        policy=policy,
                        stage=GuardrailStage.OUTPUT,
                        category=ViolationCategory.INVALID_STRUCTURED_OUTPUT,
                        reason="Guardrails AI structured output validation failed.",
                    )
            except Exception as exc:  # noqa: BLE001 - fail-closed
                return _reject_result(
                    context=context,
                    policy=policy,
                    stage=GuardrailStage.OUTPUT,
                    category=ViolationCategory.INVALID_STRUCTURED_OUTPUT,
                    reason=f"Guardrails AI output validation error: {type(exc).__name__}",
                )
            return _allow_result(
                context=context,
                policy=policy,
                stage=GuardrailStage.OUTPUT,
                reason="Guardrails AI structured output validation passed.",
            )

        # No schema: use structure validator only.
        try:
            result = self._output_structure_validator._validate(
                output if isinstance(output, str) else json.dumps(output, allow_nan=False), {}
            )
        except Exception as exc:  # noqa: BLE001 - fail-closed
            return _reject_result(
                context=context,
                policy=policy,
                stage=GuardrailStage.OUTPUT,
                category=ViolationCategory.INVALID_STRUCTURED_OUTPUT,
                reason=f"Guardrails AI output validation error: {type(exc).__name__}",
            )
        if not self._is_pass(result):
            return _reject_result(
                context=context,
                policy=policy,
                stage=GuardrailStage.OUTPUT,
                category=ViolationCategory.INVALID_STRUCTURED_OUTPUT,
                reason="Guardrails AI output validation failed.",
            )
        return _allow_result(
            context=context,
            policy=policy,
            stage=GuardrailStage.OUTPUT,
            reason="Guardrails AI output validation passed.",
        )

    @staticmethod
    def _is_pass(result: ValidationResult) -> bool:
        from guardrails.validators import PassResult

        return isinstance(result, PassResult)
