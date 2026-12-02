"""API routes for controlled action execution and approval lifecycle.

Implements AC-ACTION-001 through AC-ACTION-008:

* POST /actions - Agent proposes an action (AC-ACTION-001)
* GET /actions/{id} - User reviews the proposed action (AC-ACTION-003)
* GET /actions - List proposals for an organization
* PATCH /actions/{id}/approve - User explicitly approves (AC-ACTION-004)
* PATCH /actions/{id}/reject - User rejects a proposal
* POST /actions/{id}/execute - Backend executes an approved action (AC-ACTION-005/006/007)
* POST /actions/{id}/reconcile - Reconcile an uncertain Gmail send against Gmail
* POST /actions/validate-parameters - Validate action parameters (AC-ACTION-002)

Every state transition generates an audit record (AC-ACTION-008).
"""

from __future__ import annotations

from typing import cast
from uuid import UUID

import structlog
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db import get_db_session
from app.db.models import User
from app.schemas.actions import (
    ACTION_STATUS_VALUES,
    ActionApproveRequest,
    ActionApproveResponse,
    ActionExecuteRequest,
    ActionExecuteResponse,
    ActionListResponse,
    ActionParameterValidationRequest,
    ActionParameterValidationResponse,
    ActionProposalCreateRequest,
    ActionProposalResponse,
    ActionStatusLiteral,
)
from app.services.action_execution import ActionExecutionService

router = APIRouter(prefix="/actions", tags=["Controlled Actions"])
logger = structlog.get_logger(__name__)


def action_service(
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
) -> ActionExecutionService:
    return ActionExecutionService(session, current_user.id)


@router.post(
    "",
    response_model=ActionProposalResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_action_proposal(
    payload: ActionProposalCreateRequest,
    service: ActionExecutionService = Depends(action_service),
) -> ActionProposalResponse:
    """AC-ACTION-001: Agent proposes an action.

    Creates a pending action proposal. The proposal is not executable
    until explicitly approved via PATCH /actions/{id}/approve.
    """
    return await service.create_proposal(
        organization_id=payload.organization_id,
        workspace_id=payload.workspace_id,
        request=payload,
    )


@router.get(
    "",
    response_model=ActionListResponse,
)
async def list_action_proposals(
    organization_id: UUID,
    status: str | None = Query(
        default=None,
        description="Filter by proposal status",
    ),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    service: ActionExecutionService = Depends(action_service),
) -> ActionListResponse:
    """List action proposals for an organization."""
    status_enum: ActionStatusLiteral | None = None
    if status is not None:
        if status not in ACTION_STATUS_VALUES:
            raise HTTPException(status_code=400, detail=f"Invalid status: {status}")
        status_enum = cast(ActionStatusLiteral, status)

    items = await service.list_proposals(
        organization_id=organization_id,
        status=status_enum,
        limit=limit,
        offset=offset,
    )
    return ActionListResponse(
        items=items,
        total=len(items),
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{proposal_id}",
    response_model=ActionProposalResponse,
)
async def get_action_proposal(
    proposal_id: UUID,
    organization_id: UUID,
    service: ActionExecutionService = Depends(action_service),
) -> ActionProposalResponse:
    """AC-ACTION-003: User reviews the proposed action.

    Returns full details including parameters, approval status,
    and execution results if any.
    """
    return await service.get_proposal(
        proposal_id=proposal_id,
        organization_id=organization_id,
    )


@router.patch(
    "/{proposal_id}/approve",
    response_model=ActionApproveResponse,
)
async def approve_action_proposal(
    proposal_id: UUID,
    organization_id: UUID,
    payload: ActionApproveRequest,
    service: ActionExecutionService = Depends(action_service),
) -> ActionApproveResponse:
    """AC-ACTION-004: User explicitly approves the exact parameters.

    Binds the exact parameters that may be executed. The proposal
    transitions from 'pending' to 'approved'.
    """
    return await service.approve_proposal(
        proposal_id=proposal_id,
        organization_id=organization_id,
        request=payload,
    )


@router.patch(
    "/{proposal_id}/reject",
    response_model=ActionProposalResponse,
)
async def reject_action_proposal(
    proposal_id: UUID,
    organization_id: UUID,
    expected_version: int = Query(ge=1),
    service: ActionExecutionService = Depends(action_service),
) -> ActionProposalResponse:
    """Reject a pending proposal. Rejected proposals cannot be executed."""
    return await service.reject_proposal(
        proposal_id=proposal_id,
        organization_id=organization_id,
        expected_version=expected_version,
    )


@router.post(
    "/{proposal_id}/reconcile",
    response_model=ActionProposalResponse,
)
async def reconcile_action_proposal(
    proposal_id: UUID,
    organization_id: UUID,
    service: ActionExecutionService = Depends(action_service),
) -> ActionProposalResponse:
    """Reconcile an uncertain Gmail send using its deterministic Message-ID."""
    return await service.reconcile_uncertain(
        proposal_id=proposal_id,
        organization_id=organization_id,
    )


@router.post(
    "/{proposal_id}/execute",
    response_model=ActionExecuteResponse,
)
async def execute_action_proposal(
    proposal_id: UUID,
    organization_id: UUID,
    payload: ActionExecuteRequest,
    service: ActionExecutionService = Depends(action_service),
) -> ActionExecuteResponse:
    """AC-ACTION-005/006/007: Validate, execute, and track an approved action.

    Validates authorization and approval before execution. Dispatches to
    the registered tool handler. Records the execution outcome.
    """
    return await service.execute_proposal(
        proposal_id=proposal_id,
        organization_id=organization_id,
        request=payload,
    )


@router.post(
    "/validate-parameters",
    response_model=ActionParameterValidationResponse,
)
async def validate_action_parameters(
    organization_id: UUID,
    payload: ActionParameterValidationRequest,
    workspace_id: UUID | None = None,
    service: ActionExecutionService = Depends(action_service),
) -> ActionParameterValidationResponse:
    """AC-ACTION-002: Backend validates the proposal before user review.

    The caller must belong to the organization; unregistered or unauthorized
    action types are reported as invalid rather than raising.
    """
    return await service.validate_parameters(
        organization_id=organization_id,
        workspace_id=workspace_id,
        request=payload,
    )
