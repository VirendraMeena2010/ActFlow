"""Central guardrails service.

The service orchestrates input, output, and action validation against versioned
policies and emits structured observability events for every decision. It is
reusable across conversations, extraction, memory, and future email/calendar/tool
workflows.
"""

from __future__ import annotations

from typing import Any

import structlog

from app.guardrails.errors import GuardrailsError
from app.guardrails.guardrails_ai_integration import GuardrailsAIGuard
from app.guardrails.policy import (
    EnforcementDecision,
    GuardrailContext,
    GuardrailResult,
    GuardrailStage,
    Policy,
    PolicyRegistry,
    ViolationCategory,
)
from app.guardrails.validators import ActionValidator, InputValidator, OutputValidator
from app.observability.langfuse import observer

logger = structlog.get_logger(__name__)


class GuardrailsService:
    def __init__(
        self,
        registry: PolicyRegistry,
        guardrails_ai: GuardrailsAIGuard | None = None,
    ) -> None:
        self.registry = registry
        self.input_validators: dict[str, InputValidator] = {}
        self.output_validators: dict[str, OutputValidator] = {}
        self.action_validators: dict[str, ActionValidator] = {}
        self.guardrails_ai = guardrails_ai or GuardrailsAIGuard()

    def _policy(self, policy_id: str) -> Policy:
        policy = self.registry.get(policy_id)
        if policy is None:
            raise KeyError("Guardrail policy not found")
        if not policy.enabled:
            raise KeyError("Guardrail policy disabled")
        return policy

    def _input_validator(self, policy_id: str) -> InputValidator:
        policy = self._policy(policy_id)
        if (
            policy_id not in self.input_validators
            or self.input_validators[policy_id].policy is not policy
        ):
            self.input_validators[policy_id] = InputValidator(policy)
        return self.input_validators[policy_id]

    def _output_validator(self, policy_id: str) -> OutputValidator:
        policy = self._policy(policy_id)
        if (
            policy_id not in self.output_validators
            or self.output_validators[policy_id].policy is not policy
        ):
            self.output_validators[policy_id] = OutputValidator(policy)
        return self.output_validators[policy_id]

    def _action_validator(self, policy_id: str) -> ActionValidator:
        policy = self._policy(policy_id)
        if (
            policy_id not in self.action_validators
            or self.action_validators[policy_id].policy is not policy
        ):
            self.action_validators[policy_id] = ActionValidator(policy)
        return self.action_validators[policy_id]

    @staticmethod
    def _log_fields(
        *,
        context: GuardrailContext,
        result: GuardrailResult,
        duration_ms: float | None = None,
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        fields: dict[str, Any] = {
            "event_type": "guardrail_decision",
            "request_id": context.request_id,
            "correlation_id": context.correlation_id,
            "workflow": context.workflow,
            "stage": result.stage.value,
            "policy_id": result.policy_id,
            "policy_version": result.policy_version,
            "decision": result.decision.value,
            "violation_category": (
                result.violation_category.value if result.violation_category else None
            ),
            "duration_ms": duration_ms,
        }
        if context.user_id is not None:
            fields["user_id"] = context.user_id
        if context.organization_id is not None:
            fields["organization_id"] = context.organization_id
        if context.workspace_id is not None:
            fields["workspace_id"] = context.workspace_id
        if extra:
            if "content_hash" in extra:
                fields["content_hash"] = extra["content_hash"]
            if "action_type" in extra:
                fields["action_type"] = (
                    "validated"
                    if result.decision != EnforcementDecision.REJECT
                    else "unrecognized_or_rejected"
                )
        # Never log full content; only content hashes are passed through metadata.
        return fields

    def _log(
        self,
        *,
        context: GuardrailContext,
        result: GuardrailResult,
        duration_ms: float | None = None,
        extra: dict[str, Any] | None = None,
    ) -> None:
        fields = self._log_fields(
            context=context, result=result, duration_ms=duration_ms, extra=extra
        )
        if result.decision == EnforcementDecision.REJECT:
            logger.warning("guardrail_reject", **fields)
        elif result.decision == EnforcementDecision.REQUIRE_APPROVAL:
            logger.info("guardrail_require_approval", **fields)
        else:
            logger.info("guardrail_allow", **fields)

    def evaluate_input(
        self,
        *,
        context: GuardrailContext,
        content: str | None,
        policy_id: str = "input_validation_policy",
        referenced_organization_id: str | None = None,
        referenced_workspace_id: str | None = None,
    ) -> GuardrailResult:
        start = __import__("time").perf_counter()
        policy = self._policy(policy_id)
        validator = self._input_validator(policy_id)
        try:
            result = validator.evaluate(
                context=context,
                content=content,
                referenced_organization_id=referenced_organization_id,
                referenced_workspace_id=referenced_workspace_id,
            )
        except GuardrailsError as exc:
            duration_ms = (__import__("time").perf_counter() - start) * 1000
            result = GuardrailResult(
                decision=EnforcementDecision.REJECT,
                policy_id=policy.id,
                policy_version=policy.version,
                stage=GuardrailStage.INPUT,
                violation_category=ViolationCategory.UNEXPECTED_ERROR,
                reason=exc.message,
                metadata={"error_code": exc.code},
            )
            self._log(context=context, result=result, duration_ms=duration_ms)
            raise
        except Exception as exc:  # noqa: BLE001 - fail-closed on unexpected validator error
            duration_ms = (__import__("time").perf_counter() - start) * 1000
            result = GuardrailResult(
                decision=EnforcementDecision.REJECT,
                policy_id=policy.id,
                policy_version=policy.version,
                stage=GuardrailStage.INPUT,
                violation_category=ViolationCategory.UNEXPECTED_ERROR,
                reason="Input validation raised an unexpected error.",
                metadata={"error_type": type(exc).__name__},
            )
            self._log(context=context, result=result, duration_ms=duration_ms)
            raise GuardrailsError(
                "Input validation is temporarily unavailable.",
                status_code=503,
                code="guardrails_input_unavailable",
            ) from exc
        duration_ms = (__import__("time").perf_counter() - start) * 1000
        # Guardrails AI: run content-safety validation after custom validators pass.
        # Fail-closed: any Guardrails AI rejection overrides an allow.
        if result.decision == EnforcementDecision.ALLOW:
            ai_result = self.guardrails_ai.validate_input(
                context=context,
                policy=policy,
                content=content,
            )
            if ai_result.decision == EnforcementDecision.REJECT:
                result = ai_result
        duration_ms = (__import__("time").perf_counter() - start) * 1000
        self._log(context=context, result=result, duration_ms=duration_ms)
        observer.record_guardrail_decision(
            trace_id=context.request_id,
            workflow=context.workflow,
            stage=result.stage.value,
            policy_id=result.policy_id,
            policy_version=result.policy_version,
            decision=result.decision.value,
            violation_category=(
                result.violation_category.value if result.violation_category else None
            ),
            duration_ms=duration_ms,
        )
        return result

    def evaluate_output(
        self,
        *,
        context: GuardrailContext,
        output: Any,
        policy_id: str = "output_validation_policy",
        schema: type[Any] | None = None,
        required_fields: list[str] | None = None,
    ) -> GuardrailResult:
        start = __import__("time").perf_counter()
        policy = self._policy(policy_id)
        validator = self._output_validator(policy_id)
        try:
            result = validator.evaluate(
                context=context,
                output=output,
                schema=schema,
                required_fields=required_fields,
            )
        except GuardrailsError as exc:
            duration_ms = (__import__("time").perf_counter() - start) * 1000
            result = GuardrailResult(
                decision=EnforcementDecision.REJECT,
                policy_id=policy.id,
                policy_version=policy.version,
                stage=GuardrailStage.OUTPUT,
                violation_category=ViolationCategory.UNEXPECTED_ERROR,
                reason=exc.message,
                metadata={"error_code": exc.code},
            )
            self._log(context=context, result=result, duration_ms=duration_ms)
            raise
        except Exception as exc:  # noqa: BLE001 - fail-closed
            duration_ms = (__import__("time").perf_counter() - start) * 1000
            result = GuardrailResult(
                decision=EnforcementDecision.REJECT,
                policy_id=policy.id,
                policy_version=policy.version,
                stage=GuardrailStage.OUTPUT,
                violation_category=ViolationCategory.UNEXPECTED_ERROR,
                reason="Output validation raised an unexpected error.",
                metadata={"error_type": type(exc).__name__},
            )
            self._log(context=context, result=result, duration_ms=duration_ms)
            raise GuardrailsError(
                "Output validation is temporarily unavailable.",
                status_code=503,
                code="guardrails_output_unavailable",
            ) from exc
        duration_ms = (__import__("time").perf_counter() - start) * 1000
        # Guardrails AI: run structured output validation after custom validators pass.
        # Fail-closed: any Guardrails AI rejection overrides an allow.
        if result.decision == EnforcementDecision.ALLOW:
            ai_result = self.guardrails_ai.validate_output(
                context=context,
                policy=policy,
                output=output,
                schema=schema,
            )
            if ai_result.decision == EnforcementDecision.REJECT:
                result = ai_result
        duration_ms = (__import__("time").perf_counter() - start) * 1000
        self._log(context=context, result=result, duration_ms=duration_ms)
        observer.record_guardrail_decision(
            trace_id=context.request_id,
            workflow=context.workflow,
            stage=result.stage.value,
            policy_id=result.policy_id,
            policy_version=result.policy_version,
            decision=result.decision.value,
            violation_category=(
                result.violation_category.value if result.violation_category else None
            ),
            duration_ms=duration_ms,
        )
        return result

    def evaluate_action(
        self,
        *,
        context: GuardrailContext,
        action_type: str,
        policy_id: str = "action_authorization_policy",
        action_parameters: dict[str, Any] | None = None,
        requires_approval: bool | None = None,
        organization_id: str | None = None,
        workspace_id: str | None = None,
    ) -> GuardrailResult:
        start = __import__("time").perf_counter()
        policy = self._policy(policy_id)
        validator = self._action_validator(policy_id)
        try:
            result = validator.evaluate(
                context=context,
                action_type=action_type,
                action_parameters=action_parameters,
                requires_approval=requires_approval,
                organization_id=organization_id,
                workspace_id=workspace_id,
            )
        except GuardrailsError as exc:
            duration_ms = (__import__("time").perf_counter() - start) * 1000
            result = GuardrailResult(
                decision=EnforcementDecision.REJECT,
                policy_id=policy.id,
                policy_version=policy.version,
                stage=GuardrailStage.ACTION,
                violation_category=ViolationCategory.UNEXPECTED_ERROR,
                reason=exc.message,
                metadata={"error_code": exc.code},
            )
            self._log(context=context, result=result, duration_ms=duration_ms)
            raise
        except Exception as exc:  # noqa: BLE001 - fail-closed
            duration_ms = (__import__("time").perf_counter() - start) * 1000
            result = GuardrailResult(
                decision=EnforcementDecision.REJECT,
                policy_id=policy.id,
                policy_version=policy.version,
                stage=GuardrailStage.ACTION,
                violation_category=ViolationCategory.UNEXPECTED_ERROR,
                reason="Action validation raised an unexpected error.",
                metadata={"error_type": type(exc).__name__},
            )
            self._log(context=context, result=result, duration_ms=duration_ms)
            raise GuardrailsError(
                "Action validation is temporarily unavailable.",
                status_code=503,
                code="guardrails_action_unavailable",
            ) from exc
        duration_ms = (__import__("time").perf_counter() - start) * 1000
        self._log(context=context, result=result, duration_ms=duration_ms)
        observer.record_guardrail_decision(
            trace_id=context.request_id,
            workflow=context.workflow,
            stage=result.stage.value,
            policy_id=result.policy_id,
            policy_version=result.policy_version,
            decision=result.decision.value,
            violation_category=(
                result.violation_category.value if result.violation_category else None
            ),
            duration_ms=duration_ms,
        )
        return result

    def require_allow(self, result: GuardrailResult) -> GuardrailResult:
        """Assert a result is allow; raise otherwise (fail-closed helper)."""
        if result.decision != EnforcementDecision.ALLOW:
            raise GuardrailsError(
                f"Guardrail did not allow: {result.reason}",
                status_code=403,
                code=result.violation_category.value
                if result.violation_category
                else "guardrails_not_allowed",
                details={
                    "decision": result.decision.value,
                    "policy_id": result.policy_id,
                    "stage": result.stage.value,
                },
            )
        return result
