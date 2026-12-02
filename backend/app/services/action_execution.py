"""Service for controlled action execution and approval lifecycle.

Implements AC-ACTION-001 through AC-ACTION-008:

* AC-ACTION-001: Agent proposes an action → create_proposal()
* AC-ACTION-002: Backend validates the proposal → validate_proposal()
* AC-ACTION-003: User reviews the action → get_proposal()
* AC-ACTION-004: User explicitly approves the exact parameters → approve_proposal()
* AC-ACTION-005: Backend validates authorization and approval → execute_proposal() checks
* AC-ACTION-006: Backend executes the operation → execute_proposal() dispatches
* AC-ACTION-007: Execution is verified or reconciled → execution result tracking
* AC-ACTION-008: An audit record is maintained → record_audit_event() on every transition

Execution is delegated to domain services via the tool registry. The service
never executes actions directly; it coordinates validation, approval, and
dispatch while maintaining a complete audit trail.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import structlog
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import ActionExecution
from app.db.models.action import ActionProposal as ActionProposalModel
from app.guardrails.policy import GuardrailContext, Policy, PolicyRule
from app.guardrails.validators import ActionValidator
from app.integrations.gmail_client import GmailClient
from app.integrations.service import IntegrationError, IntegrationService
from app.schemas.actions import (
    ActionApproveRequest,
    ActionApproveResponse,
    ActionExecuteRequest,
    ActionExecuteResponse,
    ActionParameterValidationRequest,
    ActionParameterValidationResponse,
    ActionProposalCreateRequest,
    ActionProposalResponse,
    ActionStatusLiteral,
)
from app.schemas.tools import ToolActionRequest
from app.services.access import get_authorized_organization
from app.services.audit import record_audit_event
from app.tools.builtin import tool_handler
from app.tools.handlers import (
    GMAIL_SEND_EMAIL,
    ToolExecutionContext,
    ToolExecutionError,
)
from app.tools.registry import ToolRegistry, default_registry

logger = structlog.get_logger(__name__)

# A provider search that outlives this bound is reported as unavailable; it is
# never treated as evidence that the message is absent.
RECONCILIATION_PROVIDER_TIMEOUT_SECONDS = 20.0

# Gmail's message search index is eventually consistent: an accepted message can
# be missing from ``messages.list`` for a while after the send, and a send that
# timed out client-side may still be in flight. An empty search inside this
# window is therefore not evidence of absence. Measured from the persisted
# moment the outcome became uncertain (never from the reconciliation request),
# so repeated polling cannot extend it. Ten minutes is ~30x the 20 s provider
# bound already used here, which covers the indexing lag observed for ordinary
# mailboxes; it is an engineering assumption, not a provider guarantee, and is
# deliberately a single constant rather than new configuration.
RECONCILIATION_GRACE_PERIOD_SECONDS = 600

# After the grace period one empty search is still a single observation of an
# eventually-consistent index. A second, later search must agree before the
# absence is treated as established, so the earliest terminal failure is
# ``RECONCILIATION_GRACE_PERIOD_SECONDS + RECONCILIATION_CONFIRMATION_INTERVAL_SECONDS``
# after the recorded uncertainty.
RECONCILIATION_CONFIRMATION_INTERVAL_SECONDS = 300

RECONCILIATION_GRACE_DURATION = timedelta(seconds=RECONCILIATION_GRACE_PERIOD_SECONDS)
RECONCILIATION_CONFIRMATION_INTERVAL = timedelta(
    seconds=RECONCILIATION_CONFIRMATION_INTERVAL_SECONDS
)

# Reconciliation verdict reasons, surfaced to clients in the bounded result.
REASON_GRACE_PERIOD = "grace_period"
REASON_CONFIRMATION_REQUIRED = "confirmation_required"
REASON_CONFIRMED_ABSENT = "confirmed_absent"
REASON_ATTEMPT_TIMESTAMP_UNAVAILABLE = "attempt_timestamp_unavailable"


def _utc_now() -> datetime:
    """Current UTC time; a seam so boundary behavior is testable without sleeping."""
    return datetime.now(UTC)


def _as_utc(value: datetime | None) -> datetime | None:
    """Normalize a persisted timestamp.

    PostgreSQL returns timezone-aware values for ``DateTime(timezone=True)``,
    but SQLite and hand-built rows can hand back naive ones. The project's
    convention (see ``app.context.relevance``) is to read those as UTC rather
    than to compare naive with aware datetimes.
    """
    if value is None:
        return None
    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _parse_timestamp(value: object) -> datetime | None:
    """Parse an ISO-8601 string recorded in a previous reconciliation result."""
    if not isinstance(value, str):
        return None
    try:
        return _as_utc(datetime.fromisoformat(value))
    except ValueError:
        return None


def _result_mapping(value: Any) -> dict[str, Any]:
    """Copy a persisted ``execution_result`` defensively (JSONB is client-shaped)."""
    return dict(value) if isinstance(value, dict) else {}


def _seconds_until(target: datetime, now: datetime) -> int:
    """Whole seconds a client should wait, never zero for a pending outcome."""
    return max(1, math.ceil((target - now).total_seconds()))


@dataclass(frozen=True)
class EmptySearchVerdict:
    """Whether an empty Gmail search is sufficient evidence of absence.

    ``conclusive=False`` means the search succeeded but proves nothing, so the
    execution must stay ``uncertain``. Only ``REASON_CONFIRMED_ABSENT`` allows
    the terminal ``failed`` transition.
    """

    conclusive: bool
    reason: str
    grace_ends_at: datetime | None
    empty_confirmations: int
    first_empty_at: datetime | None
    retry_after_seconds: int


def _recorded_first_empty_at(
    previous: Any, grace_ends_at: datetime
) -> datetime | None:
    """The first *post-grace* empty confirmation already persisted, if any."""
    if not isinstance(previous, dict) or previous.get("found") is not False:
        return None
    first = _parse_timestamp(previous.get("first_empty_at"))
    if first is None or first < grace_ends_at:
        return None
    return first


def assess_empty_search(
    attempted_at: datetime | None,
    *,
    checked_at: datetime,
    previous: Any = None,
) -> EmptySearchVerdict:
    """Decide what a successful, empty reconciliation search establishes.

    The policy is deliberately evidence-based and one-way:

    * no trustworthy attempt timestamp -> nothing is established;
    * inside the grace period -> nothing is established;
    * the first empty search after the grace period -> not yet established; the
      observation is recorded so a later, independent search can confirm it;
    * a further empty search at least ``RECONCILIATION_CONFIRMATION_INTERVAL``
      after that first post-grace observation -> absence established.

    Repeated searches never reset the confirmation clock, so polling can only
    move the outcome toward resolution, never away from it.
    """
    checked_at = _as_utc(checked_at) or checked_at
    if attempted_at is None:
        return EmptySearchVerdict(
            conclusive=False,
            reason=REASON_ATTEMPT_TIMESTAMP_UNAVAILABLE,
            grace_ends_at=None,
            empty_confirmations=0,
            first_empty_at=None,
            retry_after_seconds=RECONCILIATION_CONFIRMATION_INTERVAL_SECONDS,
        )

    grace_ends_at = attempted_at + RECONCILIATION_GRACE_DURATION
    if checked_at < grace_ends_at:
        return EmptySearchVerdict(
            conclusive=False,
            reason=REASON_GRACE_PERIOD,
            grace_ends_at=grace_ends_at,
            empty_confirmations=0,
            first_empty_at=None,
            retry_after_seconds=_seconds_until(grace_ends_at, checked_at),
        )

    first_empty_at = _recorded_first_empty_at(previous, grace_ends_at)
    if first_empty_at is None:
        return EmptySearchVerdict(
            conclusive=False,
            reason=REASON_CONFIRMATION_REQUIRED,
            grace_ends_at=grace_ends_at,
            empty_confirmations=1,
            first_empty_at=checked_at,
            retry_after_seconds=RECONCILIATION_CONFIRMATION_INTERVAL_SECONDS,
        )

    recorded = previous.get("empty_confirmations")
    confirmations = (recorded if isinstance(recorded, int) and recorded >= 1 else 1) + 1
    if checked_at - first_empty_at >= RECONCILIATION_CONFIRMATION_INTERVAL:
        return EmptySearchVerdict(
            conclusive=True,
            reason=REASON_CONFIRMED_ABSENT,
            grace_ends_at=grace_ends_at,
            empty_confirmations=confirmations,
            first_empty_at=first_empty_at,
            retry_after_seconds=0,
        )
    return EmptySearchVerdict(
        conclusive=False,
        reason=REASON_CONFIRMATION_REQUIRED,
        grace_ends_at=grace_ends_at,
        empty_confirmations=confirmations,
        first_empty_at=first_empty_at,
        retry_after_seconds=_seconds_until(
            first_empty_at + RECONCILIATION_CONFIRMATION_INTERVAL, checked_at
        ),
    )


def _binding_hash(parameters: dict[str, Any]) -> str:
    """Canonical hash of the exact parameters an approval is bound to."""
    canonical = json.dumps(parameters, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _idempotency_key(proposal_id: UUID, binding_hash: str) -> str:
    """Deterministic key so a repeated execution is recognisable downstream."""
    return hashlib.sha256(f"{proposal_id}:{binding_hash}".encode()).hexdigest()


def reconciliation_messages(provider_result: object) -> list[dict[str, Any]]:
    """Interpret a Gmail ``messages.list`` result for reconciliation.

    Gmail omits the ``messages`` key entirely when a query matches nothing (the
    durable email-sync reader in ``app.services.email_sync`` relies on the same
    contract, treating ``None`` as an empty list). A missing or ``None`` field is
    therefore a *successful empty search*, not a malformed response.

    A present value must still be a list of well-formed message references: a
    malformed entry is evidence of neither presence nor absence, so it raises
    instead of being coerced into an outcome.
    """
    if not isinstance(provider_result, dict):
        raise ValueError("A Gmail reconciliation result must be a mapping.")
    raw = provider_result.get("messages")
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ValueError("A Gmail reconciliation result must carry a message list.")
    messages: list[dict[str, Any]] = []
    for message in raw:
        if (
            not isinstance(message, dict)
            or not isinstance(message.get("id"), str)
            or not message["id"]
        ):
            raise ValueError("A Gmail reconciliation result carried an invalid message reference.")
        messages.append(message)
    return messages


class ActionExecutionError(HTTPException):
    """Raised when an action lifecycle operation fails."""

    def __init__(
        self,
        detail: str,
        *,
        status_code: int = 400,
        code: str = "action_error",
    ) -> None:
        super().__init__(status_code=status_code, detail=detail)
        self.code = code


class ActionExecutionService:
    """Coordinates the controlled action execution lifecycle.

    Responsibilities:
    - Create action proposals (agent-initiated)
    - Validate proposals against tool registry and authorization
    - Approve proposals with exact parameter binding
    - Execute approved actions through registered tool handlers
    - Track execution outcomes and reconciliation
    - Maintain audit records for every transition
    """

    def __init__(
        self,
        session: AsyncSession,
        user_id: UUID,
        tool_registry: ToolRegistry | None = None,
    ) -> None:
        self.session = session
        self.user_id = user_id
        self.tool_registry = tool_registry or default_registry()

    async def _require_org(self, organization_id: UUID, *, lock: bool = False) -> None:
        """Verify the user has access to the organization."""
        try:
            await get_authorized_organization(
                self.session, organization_id, self.user_id, lock=lock
            )
        except HTTPException:
            raise ActionExecutionError(
                "No access to this organization.",
                status_code=403,
                code="no_organization_access",
            ) from None

    async def validate_parameters(
        self,
        *,
        organization_id: UUID,
        workspace_id: UUID | None,
        request: ActionParameterValidationRequest,
    ) -> ActionParameterValidationResponse:
        """AC-ACTION-002: validate a proposal before the user reviews it.

        Authorization is enforced against the caller's organization; an
        unregistered or unauthorized action type is never marked valid.
        """
        await self._require_org(organization_id)

        lookup = self.tool_registry.lookup(request.action_type)
        if not lookup.found or lookup.tool is None:
            return ActionParameterValidationResponse(
                valid=False,
                violation_category="unregistered_action_type",
                reason=f"Action type '{request.action_type}' is not registered.",
                metadata={"action_type": request.action_type},
            )

        tool = lookup.tool
        context = GuardrailContext(
            request_id=str(uuid4()),
            correlation_id=str(uuid4()),
            workflow="parameter_validation",
            user_id=str(self.user_id),
            organization_id=str(organization_id),
            workspace_id=str(workspace_id) if workspace_id else None,
        )
        policy = Policy(
            id="parameter-validation-policy",
            version=1,
            name="parameter_validation",
            description="Validates action parameters against the tool registry",
            rules=(
                PolicyRule(
                    id="action_allowlist",
                    type="action_allowlist",
                    config={"allowed_actions": [tool.identity]},
                ),
            ),
        )
        result = self.tool_registry.validate_action(
            request=ToolActionRequest(
                tool_identity=tool.identity,
                action_parameters=request.action_parameters,
                requires_approval=tool.requires_approval,
            ),
            context=context,
            action_validator=ActionValidator(policy),
        )
        return ActionParameterValidationResponse(
            valid=result.allowed,
            violation_category=result.violation_category,
            reason=result.reason,
            metadata={
                **result.metadata,
                "requires_approval": result.requires_approval,
            },
        )

    async def create_proposal(
        self,
        *,
        organization_id: UUID,
        workspace_id: UUID | None,
        request: ActionProposalCreateRequest,
    ) -> ActionProposalResponse:
        """AC-ACTION-001: Agent proposes an action.

        Creates a pending action proposal. The proposal is not executable
        until explicitly approved.
        """
        # Validate the tool is registered first - if the tool type is unknown,
        # there is no point checking organization access.
        tool_lookup = self.tool_registry.lookup(request.action_type)
        if not tool_lookup.found:
            raise ActionExecutionError(
                f"Action type '{request.action_type}' is not registered.",
                status_code=400,
                code="unregistered_action_type",
            )
        tool = tool_lookup.tool
        if tool is None:  # pragma: no cover - found=True implies a tool
            raise ActionExecutionError(
                f"Action type '{request.action_type}' has no definition.",
                status_code=400,
                code="unregistered_action_type",
            )

        # Validate the organization and user access
        await self._require_org(organization_id)

        # Validate organization/workspace permission boundaries
        if (
            tool.permissions.organization_id is not None
            and tool.permissions.organization_id != organization_id
        ):
            raise ActionExecutionError(
                f"Action '{request.action_type}' is not authorized for this organization.",
                status_code=403,
                code="unauthorized_action_type",
            )

        # Compute expiry
        expires_at: datetime | None = None
        if request.expires_in_minutes is not None:
            expires_at = datetime.now(UTC) + timedelta(minutes=request.expires_in_minutes)

        proposal = ActionProposalModel(
            id=uuid4(),
            organization_id=organization_id,
            workspace_id=workspace_id,
            user_id=self.user_id,
            action_type=request.action_type,
            action_parameters=request.action_parameters,
            status="pending",
            approval_required=request.approval_required or tool.requires_approval,
            expires_at=expires_at,
            version_number=1,
        )
        self.session.add(proposal)
        await self.session.flush()

        await record_audit_event(
            self.session,
            organization_id=organization_id,
            actor_user_id=self.user_id,
            event_type="action_proposal.created",
            target_type="action_proposal",
            target_id=proposal.id,
            details={
                "action_type": request.action_type,
                "approval_required": proposal.approval_required,
                "workspace_id": str(workspace_id) if workspace_id else None,
            },
        )
        await self.session.commit()
        await self.session.refresh(proposal)

        return ActionProposalResponse.model_validate(proposal)

    async def get_proposal(
        self,
        *,
        proposal_id: UUID,
        organization_id: UUID,
    ) -> ActionProposalResponse:
        """AC-ACTION-003: User reviews the proposed action.

        Returns the proposal with full details including parameters,
        approval status, and execution results if any.
        """
        await self._require_org(organization_id)
        result = await self.session.execute(
            select(ActionProposalModel).where(
                ActionProposalModel.id == proposal_id,
                ActionProposalModel.organization_id == organization_id,
            )
        )
        proposal = result.scalar_one_or_none()
        if proposal is None:
            raise ActionExecutionError(
                "Action proposal not found.",
                status_code=404,
                code="action_proposal_not_found",
            )

        return ActionProposalResponse.model_validate(proposal)

    async def list_proposals(
        self,
        *,
        organization_id: UUID,
        status: ActionStatusLiteral | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[ActionProposalResponse]:
        """List action proposals for an organization, optionally filtered by status."""
        await self._require_org(organization_id)
        statement = select(ActionProposalModel).where(
            ActionProposalModel.organization_id == organization_id
        )
        if status is not None:
            statement = statement.where(ActionProposalModel.status == status)
        statement = (
            statement.order_by(ActionProposalModel.created_at.desc()).limit(limit).offset(offset)
        )
        result = await self.session.execute(statement)
        return [ActionProposalResponse.model_validate(p) for p in result.scalars().all()]

    async def approve_proposal(
        self,
        *,
        proposal_id: UUID,
        organization_id: UUID,
        request: ActionApproveRequest,
    ) -> ActionApproveResponse:
        """AC-ACTION-004: User explicitly approves the exact parameters.

        Binds the exact approval parameters. The proposal becomes 'approved'
        and is ready for execution. Approval is immutable once set.
        """
        await self._require_org(organization_id)
        result = await self.session.execute(
            select(ActionProposalModel)
            .where(
                ActionProposalModel.id == proposal_id,
                ActionProposalModel.organization_id == organization_id,
            )
            .with_for_update()
        )
        proposal = result.scalar_one_or_none()
        if proposal is None:
            raise ActionExecutionError(
                "Action proposal not found.",
                status_code=404,
                code="action_proposal_not_found",
            )

        if proposal.status != "pending":
            raise ActionExecutionError(
                f"Proposal is already {proposal.status}; cannot approve.",
                status_code=409,
                code="proposal_not_pending",
            )

        if proposal.version_number != request.expected_version:
            raise ActionExecutionError(
                "Proposal version mismatch. Refresh before approving.",
                status_code=409,
                code="stale_proposal_version",
            )

        if proposal.is_expired:
            proposal.status = "expired"
            proposal.version_number += 1
            await self.session.flush()
            await record_audit_event(
                self.session,
                organization_id=organization_id,
                actor_user_id=self.user_id,
                event_type="action_proposal.expired",
                target_type="action_proposal",
                target_id=proposal.id,
            )
            await self.session.commit()
            raise ActionExecutionError(
                "Proposal has expired.",
                status_code=410,
                code="proposal_expired",
            )

        # Bind the exact approved parameters and record a tamper-evident hash.
        proposal.approval_parameters = (
            request.approval_parameters
            if request.approval_parameters
            else proposal.action_parameters
        )
        proposal.approval_binding_hash = _binding_hash(proposal.approval_parameters)
        proposal.approved_by = self.user_id
        proposal.approved_at = datetime.now(UTC)
        proposal.status = "approved"
        proposal.version_number += 1

        await record_audit_event(
            self.session,
            organization_id=organization_id,
            actor_user_id=self.user_id,
            event_type="action_proposal.approved",
            target_type="action_proposal",
            target_id=proposal.id,
            details={
                "action_type": proposal.action_type,
                "approved_by": str(self.user_id),
                "parameters_bound": bool(request.approval_parameters),
            },
        )
        await self.session.commit()
        await self.session.refresh(proposal)

        return ActionApproveResponse(
            id=proposal.id,
            status=proposal.status,  # type: ignore[arg-type]
            approved_at=proposal.approved_at,
            approved_by=proposal.approved_by,
            approval_parameters=proposal.approval_parameters,
            version_number=proposal.version_number,
        )

    async def execute_proposal(
        self,
        *,
        proposal_id: UUID,
        organization_id: UUID,
        request: ActionExecuteRequest,
    ) -> ActionExecuteResponse:
        """AC-ACTION-005/006/007: Validate, execute, and track an approved action.

        Validates authorization and approval before execution. Dispatches to
        the registered tool handler. Records the execution outcome.
        """
        await self._require_org(organization_id)
        result = await self.session.execute(
            select(ActionProposalModel)
            .where(
                ActionProposalModel.id == proposal_id,
                ActionProposalModel.organization_id == organization_id,
            )
            .with_for_update()
        )
        proposal = result.scalar_one_or_none()
        if proposal is None:
            raise ActionExecutionError(
                "Action proposal not found.",
                status_code=404,
                code="action_proposal_not_found",
            )

        if proposal.status != "approved":
            raise ActionExecutionError(
                f"Proposal is {proposal.status}; only approved proposals can be executed.",
                status_code=409,
                code="proposal_not_approved",
            )

        if proposal.version_number != request.expected_version:
            raise ActionExecutionError(
                "Proposal version mismatch. Refresh before executing.",
                status_code=409,
                code="stale_proposal_version",
            )

        if proposal.is_expired:
            proposal.status = "expired"
            proposal.version_number += 1
            await self.session.flush()
            await record_audit_event(
                self.session,
                organization_id=organization_id,
                actor_user_id=self.user_id,
                event_type="action_proposal.expired",
                target_type="action_proposal",
                target_id=proposal.id,
            )
            await self.session.commit()
            raise ActionExecutionError(
                "Proposal has expired.",
                status_code=410,
                code="proposal_expired",
            )

        # Validate the tool is still registered
        tool_lookup = self.tool_registry.lookup(proposal.action_type)
        if not tool_lookup.found:
            raise ActionExecutionError(
                f"Action type '{proposal.action_type}' is no longer registered.",
                status_code=400,
                code="unregistered_action_type",
            )

        tool = tool_lookup.tool
        if tool is None:  # pragma: no cover - found=True implies a tool
            raise ActionExecutionError(
                f"Action type '{proposal.action_type}' has no definition.",
                status_code=400,
                code="unregistered_action_type",
            )

        handler = tool_handler(tool.identity)
        if handler is None:
            # A registered tool without a handler must never be reported as
            # executed. Fail the proposal explicitly and say why.
            proposal.status = "failed"
            proposal.error_message = "No execution handler is implemented for this action."
            proposal.executed_at = datetime.now(UTC)
            proposal.execution_result = {"code": "execution_not_implemented"}
            proposal.version_number += 1
            await record_audit_event(
                self.session,
                organization_id=organization_id,
                actor_user_id=self.user_id,
                event_type="action_proposal.execution_unavailable",
                target_type="action_proposal",
                target_id=proposal.id,
                details={"action_type": proposal.action_type},
            )
            await self.session.commit()
            raise ActionExecutionError(
                f"No execution handler is implemented for '{tool.identity}'.",
                status_code=501,
                code="execution_not_implemented",
            )

        # Approval binds the exact parameters. Execution always uses the bound
        # approval parameters when present, and a tampered binding is rejected.
        if proposal.approval_required and proposal.approval_parameters is None:
            raise ActionExecutionError(
                "This action requires approval bound to explicit parameters.",
                status_code=409,
                code="approval_parameters_missing",
            )

        execute_parameters = (
            proposal.approval_parameters
            if proposal.approval_parameters is not None
            else proposal.action_parameters
        )
        binding_hash = _binding_hash(execute_parameters)
        if (
            proposal.approval_binding_hash is not None
            and proposal.approval_binding_hash != binding_hash
        ):
            raise ActionExecutionError(
                "Approved parameters do not match the stored approval binding. "
                "Re-approval is required.",
                status_code=409,
                code="approval_parameters_changed",
            )

        idempotency_key = _idempotency_key(proposal.id, binding_hash)
        recorded_integration_id = await self._executing_integration_id(organization_id)

        # Record the attempt before calling the provider so an interrupted
        # execution always leaves a durable trace.
        execution = ActionExecution(
            id=uuid4(),
            action_proposal_id=proposal.id,
            execution_attempt=1,
            status="started",
            idempotency_key=idempotency_key,
            execution_user_id=self.user_id,
            integration_id=recorded_integration_id,
        )
        self.session.add(execution)
        proposal.approval_binding_hash = binding_hash
        proposal.status = "executing"
        proposal.version_number += 1
        await self.session.flush()
        await self.session.commit()

        context = ToolExecutionContext(
            session=self.session,
            user_id=self.user_id,
            organization_id=organization_id,
            workspace_id=proposal.workspace_id,
            idempotency_key=idempotency_key,
        )

        try:
            outcome = await handler(context, execute_parameters)
        except ToolExecutionError as exc:
            return await self._record_failed_execution(
                proposal=proposal,
                execution=execution,
                organization_id=organization_id,
                message=str(exc),
                code=exc.code,
                retryable=exc.retryable,
                uncertain=exc.uncertain,
            )
        except Exception as exc:  # unexpected handler defect
            logger.error(
                "action_execution_failed_unexpectedly",
                action_type=proposal.action_type,
                exception_type=type(exc).__name__,
            )
            await self._record_failed_execution(
                proposal=proposal,
                execution=execution,
                organization_id=organization_id,
                message="The action could not be completed.",
                code="execution_error",
                retryable=False,
                uncertain=True,
            )
            raise ActionExecutionError(
                "The action could not be completed.",
                status_code=502,
                code="execution_error",
            ) from exc

        execution.status = "completed"
        execution.execution_result = {
            "provider_reference": outcome.provider_reference,
            **outcome.details,
        }
        proposal.status = "completed"
        proposal.execution_result = execution.execution_result
        proposal.executed_at = datetime.now(UTC)
        proposal.error_message = None
        proposal.version_number += 1

        await record_audit_event(
            self.session,
            organization_id=organization_id,
            actor_user_id=self.user_id,
            event_type="action_proposal.executed",
            target_type="action_proposal",
            target_id=proposal.id,
            details={
                "action_type": proposal.action_type,
                "execution_id": str(execution.id),
                "provider_reference": outcome.provider_reference,
            },
        )
        await self.session.commit()
        await self.session.refresh(proposal)
        await self.session.refresh(execution)

        return ActionExecuteResponse(
            id=proposal.id,
            status=proposal.status,  # type: ignore[arg-type]
            execution_result=execution.execution_result,
            executed_at=proposal.executed_at,
            error_message=None,
            version_number=proposal.version_number,
        )

    async def _record_failed_execution(
        self,
        *,
        proposal: ActionProposalModel,
        execution: ActionExecution,
        organization_id: UUID,
        message: str,
        code: str,
        retryable: bool,
        uncertain: bool,
    ) -> ActionExecuteResponse:
        """Persist a failed or uncertain outcome and its audit trail."""
        terminal_status = "uncertain" if uncertain else "failed"
        result = {
            "code": code,
            "retryable": retryable,
            "uncertain": uncertain,
            "message": message,
        }
        execution.status = "uncertain" if uncertain else "failed"
        execution.error_message = message
        execution.execution_result = result
        proposal.status = terminal_status
        proposal.error_message = message
        proposal.execution_result = result
        proposal.executed_at = datetime.now(UTC)
        proposal.version_number += 1
        await record_audit_event(
            self.session,
            organization_id=organization_id,
            actor_user_id=self.user_id,
            event_type=f"action_proposal.{terminal_status}",
            target_type="action_proposal",
            target_id=proposal.id,
            details={
                "action_type": proposal.action_type,
                "execution_id": str(execution.id),
                "code": code,
                "retryable": retryable,
            },
        )
        await self.session.commit()
        await self.session.refresh(proposal)
        await self.session.refresh(execution)
        return ActionExecuteResponse(
            id=proposal.id,
            status=proposal.status,  # type: ignore[arg-type]
            execution_result=result,
            executed_at=proposal.executed_at,
            error_message=message,
            version_number=proposal.version_number,
        )

    async def _executing_integration_id(self, organization_id: UUID) -> UUID | None:
        """Best-effort: the integration whose credentials will perform the action.

        A missing or unreadable integration is not fatal here - the execution
        still runs, and reconciliation later fails safe because no owner was
        recorded. Only a real identifier is persisted; a placeholder or mock is
        never written into the durable record.
        """
        try:
            integration = await IntegrationService(
                self.session, self.user_id
            ).get_integration(organization_id)
        except Exception as exc:  # noqa: BLE001 - ownership capture must not fail the action
            logger.warning(
                "action_execution_integration_unavailable",
                exception_type=type(exc).__name__,
            )
            return None
        candidate = getattr(integration, "id", None)
        return candidate if isinstance(candidate, UUID) else None

    async def _reconciliation_mailbox(
        self,
        organization_id: UUID,
        execution: ActionExecution,
    ) -> Any:
        """Resolve credentials for the mailbox that actually sent this action.

        Reconciliation must never search an arbitrary caller's mailbox: a search
        in the wrong mailbox would report a sent message as absent and invite a
        duplicate send. The recorded owner is therefore authoritative, and every
        unresolvable case refuses rather than guesses.
        """
        if execution.execution_user_id is None or execution.integration_id is None:
            raise ActionExecutionError(
                "This execution does not record which mailbox sent it, so it cannot be "
                "reconciled safely.",
                status_code=409,
                code="reconciliation_owner_unavailable",
            )
        if execution.execution_user_id != self.user_id:
            raise ActionExecutionError(
                "Only the user whose mailbox sent this action can reconcile it.",
                status_code=403,
                code="reconciliation_not_permitted",
            )

        service = IntegrationService(self.session, self.user_id)
        try:
            integration = await service.get_integration(organization_id)
        except IntegrationError:
            integration = None
        if integration is None or getattr(integration, "id", None) != execution.integration_id:
            raise ActionExecutionError(
                "The Gmail mailbox that sent this action is no longer connected. "
                "Reconnect it to reconcile.",
                status_code=409,
                code="reconciliation_owner_unavailable",
            )

        try:
            credentials = await service.get_credentials_read_only(organization_id)
        except IntegrationError:
            raise ActionExecutionError(
                "Gmail reconciliation is temporarily unavailable.",
                status_code=503,
                code="gmail_reconciliation_unavailable",
            ) from None
        if credentials is None or not credentials.token:
            raise ActionExecutionError(
                "Gmail reconciliation is temporarily unavailable.",
                status_code=503,
                code="gmail_reconciliation_unavailable",
            )
        return service, credentials

    @staticmethod
    def reconciliation_reference_time(
        proposal: ActionProposalModel, execution: ActionExecution
    ) -> datetime | None:
        """The persisted moment the send's outcome became uncertain.

        The grace period must never be measured from the reconciliation request
        itself, or repeated polling could postpone the outcome indefinitely.
        ``proposal.executed_at`` is written by the server when the uncertain
        outcome is recorded (immediately after the provider call), so it is the
        closest trustworthy upper bound on when the message may have been
        accepted; ``execution.created_at`` (written before the provider call) is
        the fallback for rows that lack it. Neither is caller-supplied.

        A missing timestamp yields ``None``: no evidence, so no conclusion.
        """
        for candidate in (proposal.executed_at, execution.created_at):
            aware = _as_utc(candidate)
            if aware is not None:
                return aware
        return None

    async def _record_inconclusive_reconciliation(
        self,
        *,
        proposal: ActionProposalModel,
        execution: ActionExecution,
        query: str,
        verdict: EmptySearchVerdict,
        checked_at: datetime,
    ) -> ActionProposalResponse:
        """Persist a successful search that does not establish absence.

        The proposal and execution stay ``uncertain`` and no audit transition is
        recorded, because no state transition happened. Only the bounded
        reconciliation evidence is recorded so a later search can confirm it.
        The original attempt metadata (code, message, timestamps) is preserved.
        """
        pending = _result_mapping(execution.execution_result)
        pending["uncertain"] = True
        # An unproven absence must never be presented as retryable: a duplicate
        # send is exactly the outcome this deferral exists to prevent.
        pending["retryable"] = False
        pending["reconciliation"] = {
            "found": False,
            "conclusive": False,
            "outcome": "pending",
            "reason": verdict.reason,
            "checked_at": checked_at.isoformat(),
            "query": query,
            "empty_confirmations": verdict.empty_confirmations,
            "first_empty_at": (
                verdict.first_empty_at.isoformat()
                if verdict.first_empty_at is not None
                else None
            ),
            "grace_ends_at": (
                verdict.grace_ends_at.isoformat()
                if verdict.grace_ends_at is not None
                else None
            ),
            "retry_after_seconds": verdict.retry_after_seconds,
        }
        execution.execution_result = pending
        # The execution's status and timestamps are untouched: the send attempt
        # itself has not changed, only what reconciliation has managed to prove.
        proposal.execution_result = pending
        proposal.version_number += 1
        await self.session.commit()
        await self.session.refresh(proposal)
        return ActionProposalResponse.model_validate(proposal)

    @staticmethod
    def reconciliation_message_id(
        proposal: ActionProposalModel, execution: ActionExecution
    ) -> str:
        """Reproduce the deterministic Message-ID used by the original send.

        The execution row persists the exact idempotency key that produced the
        outgoing ``Message-ID`` header, so it is authoritative. Recomputing the
        key from the persisted approval binding is the fallback for rows that
        predate that column being populated.
        """
        persisted = execution.idempotency_key
        if isinstance(persisted, str) and persisted:
            key = persisted
        else:
            parameters = proposal.approval_parameters or proposal.action_parameters
            key = _idempotency_key(proposal.id, _binding_hash(parameters))
        return f"actflow-{key}@actflow.invalid"

    async def reconcile_uncertain(
        self,
        proposal_id: UUID,
        organization_id: UUID,
    ) -> ActionProposalResponse:
        """Resolve an uncertain Gmail send by searching its deterministic Message-ID.

        Ordering is deliberate: organization and proposal authorization, the
        row lock, and the ``uncertain``/Gmail-send checks all happen before any
        Gmail access, so an ineligible proposal is never sent to the provider.

        The search runs only against the mailbox recorded on the execution, so a
        colleague in the same organization can never reconcile someone else's
        send against their own mailbox (which would report a sent message as
        absent). When that mailbox is missing, no longer connected, or not the
        caller's, reconciliation refuses instead of guessing.

        Provider failures are not evidence of absence: a timeout, permission
        failure, malformed response or provider error returns 503 and leaves
        both the proposal and its execution untouched and ``uncertain``. The
        proposal row lock ensures concurrent reconciliation requests cannot
        apply contradictory outcomes.

        A successful but *empty* search is also not, by itself, evidence of
        absence. Gmail's search index lags behind accepted mail, and a send that
        timed out locally may still be delivering. Until the persisted grace
        period has elapsed, and then until a second independent empty search
        confirms the first, the outcome stays ``uncertain`` and the request
        returns 200 describing why it is not yet resolved. Only a matching
        message or a confirmed sequence of empty searches changes the status.
        """
        await self._require_org(organization_id)

        client: GmailClient | None = None
        close_client = True
        try:
            result = await self.session.execute(
                select(ActionProposalModel)
                .where(
                    ActionProposalModel.id == proposal_id,
                    ActionProposalModel.organization_id == organization_id,
                )
                .with_for_update()
            )
            proposal = result.scalar_one_or_none()
            if proposal is None:
                raise ActionExecutionError(
                    "Action proposal not found.",
                    status_code=404,
                    code="action_proposal_not_found",
                )
            if proposal.status != "uncertain":
                raise ActionExecutionError(
                    "Only uncertain proposals can be reconciled.",
                    status_code=409,
                    code="proposal_not_uncertain",
                )
            if proposal.action_type != GMAIL_SEND_EMAIL:
                raise ActionExecutionError(
                    "Only uncertain Gmail send proposals can be reconciled.",
                    status_code=409,
                    code="reconciliation_not_supported",
                )

            execution_result = await self.session.execute(
                select(ActionExecution)
                .where(ActionExecution.action_proposal_id == proposal.id)
                .order_by(ActionExecution.created_at.desc(), ActionExecution.id.desc())
                .limit(1)
                .with_for_update()
            )
            execution = execution_result.scalar_one_or_none()
            if execution is None or execution.status != "uncertain":
                raise ActionExecutionError(
                    "The uncertain execution record is unavailable.",
                    status_code=409,
                    code="uncertain_execution_not_found",
                )

            message_id = self.reconciliation_message_id(proposal, execution)
            query = f"rfc822msgid:{message_id}"

            integration_service, credentials = await self._reconciliation_mailbox(
                organization_id, execution
            )
            client = GmailClient(
                access_token=credentials.token,
                refresh_token=credentials.refresh_token,
                fernet=integration_service.fernet,
                credentials=credentials,
                token_expires_at=credentials.expiry,
            )

            try:
                provider_result = await asyncio.wait_for(
                    asyncio.to_thread(client.list_messages, max_results=10, query=query),
                    timeout=RECONCILIATION_PROVIDER_TIMEOUT_SECONDS,
                )
            except TimeoutError:
                # The worker thread cannot be cancelled. Closing the client here
                # would tear the transport out from under a running request, so
                # ownership stays with that thread and the outcome stays
                # uncertain.
                close_client = False
                logger.warning("action_reconciliation_provider_timeout")
                raise ActionExecutionError(
                    "Gmail reconciliation is temporarily unavailable.",
                    status_code=503,
                    code="gmail_reconciliation_unavailable",
                ) from None
            except Exception as exc:
                logger.warning(
                    "action_reconciliation_provider_unavailable",
                    exception_type=type(exc).__name__,
                )
                raise ActionExecutionError(
                    "Gmail reconciliation is temporarily unavailable.",
                    status_code=503,
                    code="gmail_reconciliation_unavailable",
                ) from None

            try:
                messages = reconciliation_messages(provider_result)
            except ValueError as exc:
                # Malformed data is evidence of neither presence nor absence, so
                # it remains an unavailable provider result and the row stays
                # uncertain.
                logger.warning("action_reconciliation_invalid_response", reason=str(exc))
                raise ActionExecutionError(
                    "Gmail returned an invalid reconciliation result.",
                    status_code=503,
                    code="gmail_reconciliation_unavailable",
                ) from None

            found = bool(messages)
            checked_at = _utc_now()
            verdict: EmptySearchVerdict | None = None
            if not found:
                verdict = assess_empty_search(
                    self.reconciliation_reference_time(proposal, execution),
                    checked_at=checked_at,
                    previous=_result_mapping(execution.execution_result).get(
                        "reconciliation"
                    ),
                )
                if not verdict.conclusive:
                    return await self._record_inconclusive_reconciliation(
                        proposal=proposal,
                        execution=execution,
                        query=query,
                        verdict=verdict,
                        checked_at=checked_at,
                    )

            reconciliation: dict[str, Any] = {
                "found": found,
                "conclusive": True,
                "outcome": "completed" if found else "failed",
                "checked_at": checked_at.isoformat(),
                "query": query,
            }
            if verdict is not None:
                # Absence was established by a confirmed sequence of empty
                # searches; record the evidence rather than just the verdict.
                reconciliation.update(
                    {
                        "reason": verdict.reason,
                        "empty_confirmations": verdict.empty_confirmations,
                        "first_empty_at": (
                            verdict.first_empty_at.isoformat()
                            if verdict.first_empty_at is not None
                            else None
                        ),
                        "grace_ends_at": (
                            verdict.grace_ends_at.isoformat()
                            if verdict.grace_ends_at is not None
                            else None
                        ),
                        "retry_after_seconds": 0,
                    }
                )
            # A confirmed outcome replaces the provisional uncertainty rather than
            # merging with it, so a completed execution can never report
            # ``uncertain: true`` or a stale timeout message as its current
            # result. The original attempt is preserved under its own key.
            previous = {
                key: value
                for key, value in _result_mapping(execution.execution_result).items()
                if key != "reconciliation"
            }
            resolved: dict[str, Any] = {
                "code": "reconciled_found" if found else "reconciled_absent",
                "outcome": "completed" if found else "failed",
                "uncertain": False,
                "retryable": False,
                "message": (
                    "Gmail confirmed that the message was sent."
                    if found
                    else "Gmail confirmed that the message was not found."
                ),
                "provider_reference": messages[0]["id"] if found else None,
                "reconciliation": reconciliation,
            }
            if previous:
                resolved["previous_attempt"] = previous
            execution.status = "completed" if found else "failed"
            execution.error_message = None if found else resolved["message"]
            proposal.status = execution.status
            proposal.error_message = execution.error_message
            execution.execution_result = resolved
            proposal.execution_result = resolved
            proposal.executed_at = proposal.executed_at or checked_at
            proposal.version_number += 1

            await record_audit_event(
                self.session,
                organization_id=organization_id,
                actor_user_id=self.user_id,
                event_type="action_proposal.reconciled",
                target_type="action_proposal",
                target_id=proposal.id,
                details={
                    "action_type": proposal.action_type,
                    "execution_id": str(execution.id),
                    "found": found,
                },
            )
            await self.session.commit()
            await self.session.refresh(proposal)
            return ActionProposalResponse.model_validate(proposal)
        except ActionExecutionError:
            await self.session.rollback()
            raise
        except Exception as exc:
            await self.session.rollback()
            logger.warning(
                "action_reconciliation_failed",
                exception_type=type(exc).__name__,
            )
            raise ActionExecutionError(
                "Gmail reconciliation is temporarily unavailable.",
                status_code=503,
                code="gmail_reconciliation_unavailable",
            ) from None
        finally:
            # A timed-out provider call may still hold the client in its worker
            # thread; closing it there would race that request.
            if client is not None and close_client:
                client.close()

    async def reject_proposal(
        self,
        *,
        proposal_id: UUID,
        organization_id: UUID,
        expected_version: int,
    ) -> ActionProposalResponse:
        """Reject a pending proposal. Rejected proposals cannot be executed."""
        await self._require_org(organization_id)
        result = await self.session.execute(
            select(ActionProposalModel)
            .where(
                ActionProposalModel.id == proposal_id,
                ActionProposalModel.organization_id == organization_id,
            )
            .with_for_update()
        )
        proposal = result.scalar_one_or_none()
        if proposal is None:
            raise ActionExecutionError(
                "Action proposal not found.",
                status_code=404,
                code="action_proposal_not_found",
            )

        if proposal.status != "pending":
            raise ActionExecutionError(
                f"Proposal is already {proposal.status}; cannot reject.",
                status_code=409,
                code="proposal_not_pending",
            )

        if proposal.version_number != expected_version:
            raise ActionExecutionError(
                "Proposal version mismatch. Refresh before rejecting.",
                status_code=409,
                code="stale_proposal_version",
            )

        proposal.status = "rejected"
        proposal.version_number += 1

        await record_audit_event(
            self.session,
            organization_id=organization_id,
            actor_user_id=self.user_id,
            event_type="action_proposal.rejected",
            target_type="action_proposal",
            target_id=proposal.id,
            details={"action_type": proposal.action_type},
        )
        await self.session.commit()
        await self.session.refresh(proposal)

        return ActionProposalResponse.model_validate(proposal)
