"""Guardrails API routes.

Exposes a controlled evaluation endpoint for testing and explicit policy
evaluation, plus policy listing. These routes do not execute actions; they
report whether a proposed input/output/action would be allowed, rejected, or
require approval under the active policy.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID, uuid4

import structlog
from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db import get_db_session
from app.db.models import User
from app.guardrails.policy import GuardrailContext, GuardrailResult
from app.guardrails.service import GuardrailsService

router = APIRouter(prefix="/guardrails", tags=["Guardrails"])
logger = structlog.get_logger(__name__)

# Module-level default registry/service. In a deployed application this would be
# wired through dependency injection with organization-configured policies.
_default_service: GuardrailsService | None = None


def guardrails_service(
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
) -> GuardrailsService:
    global _default_service
    if _default_service is None:
        from app.guardrails.policy import build_default_registry

        _default_service = GuardrailsService(build_default_registry())
    return _default_service


class EvaluateInputRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workflow: str = Field(min_length=1, max_length=100)
    content: str | None = None
    policy_id: str = "input_validation_policy"
    referenced_organization_id: UUID | None = None
    referenced_workspace_id: UUID | None = None


class EvaluateOutputRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workflow: str = Field(min_length=1, max_length=100)
    output: Any
    policy_id: str = "output_validation_policy"
    required_fields: list[str] | None = None


class EvaluateActionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workflow: str = Field(min_length=1, max_length=100)
    action_type: str = Field(min_length=1, max_length=100)
    policy_id: str = "action_authorization_policy"
    action_parameters: dict[str, Any] | None = None
    requires_approval: bool | None = None
    organization_id: UUID | None = None
    workspace_id: UUID | None = None


class GuardrailDecisionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    decision: str
    policy_id: str
    policy_version: int
    stage: str
    violation_category: str | None
    reason: str | None
    metadata: dict[str, Any]


def _to_response(result: GuardrailResult) -> GuardrailDecisionResponse:
    return GuardrailDecisionResponse(
        decision=result.decision.value,
        policy_id=result.policy_id,
        policy_version=result.policy_version,
        stage=result.stage.value,
        violation_category=(
            result.violation_category.value if result.violation_category else None
        ),
        reason=result.reason,
        metadata=result.metadata,
    )


def _context(
    *,
    current_user: User,
    workflow: str,
    organization_id: UUID | None = None,
    workspace_id: UUID | None = None,
) -> GuardrailContext:
    return GuardrailContext(
        request_id=str(uuid4()),
        correlation_id=str(uuid4()),
        workflow=workflow,
        user_id=str(current_user.id),
        organization_id=str(organization_id) if organization_id is not None else None,
        workspace_id=str(workspace_id) if workspace_id is not None else None,
    )


@router.post("/evaluate/input", response_model=GuardrailDecisionResponse)
async def evaluate_input(
    payload: EvaluateInputRequest,
    current_user: User = Depends(get_current_user),
    service: GuardrailsService = Depends(guardrails_service),
) -> GuardrailDecisionResponse:
    context = _context(
        current_user=current_user,
        workflow=payload.workflow,
    )
    result = service.evaluate_input(
        context=context,
        content=payload.content,
        policy_id=payload.policy_id,
        referenced_organization_id=(
            str(payload.referenced_organization_id)
            if payload.referenced_organization_id is not None
            else None
        ),
        referenced_workspace_id=(
            str(payload.referenced_workspace_id)
            if payload.referenced_workspace_id is not None
            else None
        ),
    )
    return _to_response(result)


@router.post("/evaluate/output", response_model=GuardrailDecisionResponse)
async def evaluate_output(
    payload: EvaluateOutputRequest,
    current_user: User = Depends(get_current_user),
    service: GuardrailsService = Depends(guardrails_service),
) -> GuardrailDecisionResponse:
    context = _context(current_user=current_user, workflow=payload.workflow)
    result = service.evaluate_output(
        context=context,
        output=payload.output,
        policy_id=payload.policy_id,
        required_fields=payload.required_fields,
    )
    return _to_response(result)


@router.post("/evaluate/action", response_model=GuardrailDecisionResponse)
async def evaluate_action(
    payload: EvaluateActionRequest,
    current_user: User = Depends(get_current_user),
    service: GuardrailsService = Depends(guardrails_service),
) -> GuardrailDecisionResponse:
    context = _context(
        current_user=current_user,
        workflow=payload.workflow,
        organization_id=payload.organization_id,
        workspace_id=payload.workspace_id,
    )
    result = service.evaluate_action(
        context=context,
        action_type=payload.action_type,
        policy_id=payload.policy_id,
        action_parameters=payload.action_parameters,
        requires_approval=payload.requires_approval,
        organization_id=context.organization_id,
        workspace_id=context.workspace_id,
    )
    return _to_response(result)


@router.get("/policies", response_model=list[dict[str, Any]])
async def list_policies(
    service: GuardrailsService = Depends(guardrails_service),
) -> list[dict[str, Any]]:
    policies = service.registry.list()
    return [
        {
            "id": p.id,
            "version": p.version,
            "name": p.name,
            "description": p.description,
            "enabled": p.enabled,
            "rules": [
                {
                    "id": r.id,
                    "type": r.type,
                    "enabled": r.enabled,
                    "config": r.config,
                }
                for r in p.rules
            ],
        }
        for p in policies
    ]
