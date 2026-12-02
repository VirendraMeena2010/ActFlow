"""Schemas for the controlled action execution and approval lifecycle.

Implements AC-ACTION-001 through AC-ACTION-008:

* Agent proposes an action (create proposal)
* Backend validates the proposal (service validation)
* User reviews the action (get proposal detail)
* User explicitly approves the exact parameters (approve with bound parameters)
* Backend validates authorization and approval (execution-time checks)
* Backend executes the operation (execute endpoint)
* Execution is verified or reconciled (execution result tracking)
* An audit record is maintained (audit events on every transition)
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

ActionStatusLiteral = Literal[
    "pending",
    "approved",
    "rejected",
    "executing",
    "completed",
    "failed",
    "uncertain",
    "expired",
]

# Runtime values for request validation. A Literal alias is not callable, so
# status filtering must validate membership against this tuple.
ACTION_STATUS_VALUES: tuple[str, ...] = (
    "pending",
    "approved",
    "rejected",
    "executing",
    "completed",
    "failed",
    "uncertain",
    "expired",
)


class ActionProposalCreateRequest(BaseModel):
    """Request to propose a controlled action for approval."""

    model_config = ConfigDict(extra="forbid")

    organization_id: UUID = Field(
        description="Organization that owns the proposal. Authorization is enforced server-side."
    )
    workspace_id: UUID | None = Field(
        default=None, description="Optional workspace scope for the action"
    )
    action_type: str = Field(
        min_length=1,
        max_length=100,
        description="Registered tool identity (e.g. 'gmail.send_email')",
    )
    action_parameters: dict[str, Any] = Field(
        default_factory=dict,
        description="Parameters for the action. These are the proposed parameters; "
        "approval binds the exact parameters that may be executed.",
    )
    approval_required: bool = Field(
        default=True,
        description="Whether explicit user approval is required before execution",
    )
    expires_in_minutes: int | None = Field(
        default=None,
        ge=1,
        le=43200,
        description="Minutes until the proposal expires if not acted upon",
    )


class ActionProposalResponse(BaseModel):
    """Response for a proposed action."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    workspace_id: UUID | None
    user_id: UUID
    action_type: str
    action_parameters: dict[str, Any]
    status: ActionStatusLiteral
    approval_required: bool
    approved_by: UUID | None
    approved_at: datetime | None
    approval_parameters: dict[str, Any] | None
    approval_binding_hash: str | None
    execution_result: dict[str, Any] | None
    executed_at: datetime | None
    error_message: str | None
    expires_at: datetime | None
    created_at: datetime
    updated_at: datetime
    version_number: int = Field(ge=1)


class ActionApproveRequest(BaseModel):
    """Request to approve a proposed action with exact parameters."""

    model_config = ConfigDict(extra="forbid")

    approval_parameters: dict[str, Any] = Field(
        default_factory=dict,
        description="The exact parameters that are approved for execution. "
        "These replace or refine the proposed action_parameters.",
    )
    expected_version: int = Field(
        ge=1,
        description="Version of the proposal being approved. Rejects if stale.",
    )


class ActionApproveResponse(BaseModel):
    """Response when an action is approved."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    status: ActionStatusLiteral
    approved_at: datetime | None
    approved_by: UUID | None
    approval_parameters: dict[str, Any] | None
    version_number: int = Field(ge=1)


class ActionExecuteRequest(BaseModel):
    """Request to execute an approved action."""

    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(
        ge=1,
        description="Version of the proposal being executed. Rejects if stale.",
    )


class ActionExecuteResponse(BaseModel):
    """Response when an action is executed."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    status: ActionStatusLiteral
    execution_result: dict[str, Any] | None
    executed_at: datetime | None
    error_message: str | None
    version_number: int = Field(ge=1)


class ActionListResponse(BaseModel):
    """Paginated list of action proposals."""

    model_config = ConfigDict(extra="forbid")

    items: list[ActionProposalResponse]
    total: int
    limit: int
    offset: int


class ActionParameterValidationRequest(BaseModel):
    """Request to validate action parameters before submission."""

    model_config = ConfigDict(extra="forbid")

    action_type: str = Field(min_length=1, max_length=100)
    action_parameters: dict[str, Any] = Field(default_factory=dict)


class ActionParameterValidationResponse(BaseModel):
    """Response indicating whether action parameters are valid."""

    model_config = ConfigDict(extra="forbid")

    valid: bool
    violation_category: str | None
    reason: str | None
    metadata: dict[str, Any] = Field(default_factory=dict)


__all__ = [
    "ActionProposalCreateRequest",
    "ActionProposalResponse",
    "ActionApproveRequest",
    "ActionApproveResponse",
    "ActionExecuteRequest",
    "ActionExecuteResponse",
    "ActionListResponse",
    "ActionParameterValidationRequest",
    "ActionParameterValidationResponse",
    "ActionStatusLiteral",
    "ACTION_STATUS_VALUES",
]
