"""Regression tests for authoritative action proposal versions in API responses."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from app.db.models.action import ActionProposal
from app.schemas.actions import (
    ActionApproveRequest,
    ActionExecuteRequest,
    ActionProposalCreateRequest,
)
from app.services import action_execution as execution_module
from app.services.action_execution import ActionExecutionError, ActionExecutionService
from app.tools.handlers import ToolExecutionError, ToolExecutionResult


def _proposal(
    *, status: str = "pending", version: int = 1, expired: bool = False
) -> ActionProposal:
    now = datetime.now(UTC)
    approved_statuses = {"approved", "executing", "completed", "failed", "uncertain"}
    return ActionProposal(
        id=uuid4(),
        organization_id=uuid4(),
        user_id=uuid4(),
        workspace_id=None,
        action_type="gmail.send_email",
        action_parameters={"to": ["recipient@example.com"], "subject": "Hello", "body": "Body"},
        status=status,
        approval_required=True,
        approved_by=uuid4() if status in approved_statuses else None,
        approved_at=now if status in approved_statuses else None,
        approval_parameters={"to": ["recipient@example.com"], "subject": "Hello", "body": "Body"}
        if status in approved_statuses
        else None,
        approval_binding_hash=None,
        execution_result=None,
        executed_at=now if status in {"completed", "failed", "uncertain"} else None,
        error_message=None,
        expires_at=now - timedelta(minutes=1) if expired else None,
        version_number=version,
        created_at=now,
        updated_at=now,
    )


def _service(proposal: ActionProposal) -> ActionExecutionService:
    session = AsyncMock()
    result = MagicMock()
    result.scalar_one_or_none.return_value = proposal
    session.execute = AsyncMock(return_value=result)
    session.add = MagicMock()
    session.flush = AsyncMock()
    session.commit = AsyncMock()
    session.refresh = AsyncMock()
    return ActionExecutionService(session, uuid4())


@pytest.fixture(autouse=True)
def _service_dependencies(monkeypatch: pytest.MonkeyPatch) -> None:
    async def allow_org(*_: object, **__: object) -> None:
        return None

    monkeypatch.setattr(execution_module, "get_authorized_organization", allow_org)
    monkeypatch.setattr(execution_module, "record_audit_event", AsyncMock())


def test_create_returns_initial_authoritative_version() -> None:
    organization_id = uuid4()
    session = AsyncMock()
    session.add = MagicMock()
    session.flush = AsyncMock()
    session.commit = AsyncMock()

    async def refresh(proposal: ActionProposal) -> None:
        proposal.created_at = datetime.now(UTC)
        proposal.updated_at = proposal.created_at

    session.refresh = AsyncMock(side_effect=refresh)
    service = ActionExecutionService(session, uuid4())

    response = asyncio.run(
        service.create_proposal(
            organization_id=organization_id,
            workspace_id=None,
            request=ActionProposalCreateRequest(
                organization_id=organization_id,
                action_type="gmail.send_email",
                action_parameters={
                    "to": ["recipient@example.com"],
                    "subject": "Hello",
                    "body": "Body",
                },
            ),
        )
    )

    assert response.status == "pending"
    assert response.version_number == 1


def test_list_and_get_return_current_authoritative_version() -> None:
    proposal = _proposal(version=7)
    session = AsyncMock()
    result = MagicMock()
    result.scalar_one_or_none.return_value = proposal
    result.scalars.return_value.all.return_value = [proposal]
    session.execute = AsyncMock(return_value=result)
    service = ActionExecutionService(session, uuid4())

    listed = asyncio.run(service.list_proposals(organization_id=proposal.organization_id))
    retrieved = asyncio.run(
        service.get_proposal(
            proposal_id=proposal.id,
            organization_id=proposal.organization_id,
        )
    )

    assert listed[0].version_number == 7
    assert retrieved.version_number == 7


def test_approve_returns_authoritative_incremented_version() -> None:
    proposal = _proposal(version=1)
    service = _service(proposal)

    response = asyncio.run(
        service.approve_proposal(
            proposal_id=proposal.id,
            organization_id=proposal.organization_id,
            request=ActionApproveRequest(expected_version=1),
        )
    )

    assert response.status == "approved"
    assert response.version_number == proposal.version_number == 2


def test_approve_rejects_stale_version_without_mutation() -> None:
    proposal = _proposal(version=2)
    service = _service(proposal)

    with pytest.raises(ActionExecutionError) as exc:
        asyncio.run(
            service.approve_proposal(
                proposal_id=proposal.id,
                organization_id=proposal.organization_id,
                request=ActionApproveRequest(expected_version=1),
            )
        )

    assert exc.value.code == "stale_proposal_version"
    assert proposal.status == "pending"
    assert proposal.version_number == 2
    service.session.commit.assert_not_awaited()


def test_approve_expiry_transition_increments_version_and_rejects_action() -> None:
    proposal = _proposal(version=3, expired=True)
    service = _service(proposal)

    with pytest.raises(ActionExecutionError) as exc:
        asyncio.run(
            service.approve_proposal(
                proposal_id=proposal.id,
                organization_id=proposal.organization_id,
                request=ActionApproveRequest(expected_version=3),
            )
        )

    assert exc.value.code == "proposal_expired"
    assert proposal.status == "expired"
    assert proposal.version_number == 4
    service.session.commit.assert_awaited_once()


def test_reject_returns_authoritative_incremented_version() -> None:
    proposal = _proposal(version=1)
    service = _service(proposal)

    response = asyncio.run(
        service.reject_proposal(
            proposal_id=proposal.id,
            organization_id=proposal.organization_id,
            expected_version=1,
        )
    )

    assert response.status == "rejected"
    assert response.version_number == proposal.version_number == 2


def test_reject_rejects_stale_version_without_mutation() -> None:
    proposal = _proposal(version=2)
    service = _service(proposal)

    with pytest.raises(ActionExecutionError) as exc:
        asyncio.run(
            service.reject_proposal(
                proposal_id=proposal.id,
                organization_id=proposal.organization_id,
                expected_version=1,
            )
        )

    assert exc.value.code == "stale_proposal_version"
    assert proposal.status == "pending"
    assert proposal.version_number == 2
    service.session.commit.assert_not_awaited()


def test_execute_returns_version_after_executing_and_completed_transitions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    proposal = _proposal(status="approved", version=2)
    service = _service(proposal)

    async def handler(_context: object, _parameters: dict) -> ToolExecutionResult:
        return ToolExecutionResult(provider_reference="provider-1", details={})

    monkeypatch.setattr(execution_module, "tool_handler", lambda _identity: handler)
    response = asyncio.run(
        service.execute_proposal(
            proposal_id=proposal.id,
            organization_id=proposal.organization_id,
            request=ActionExecuteRequest(expected_version=2),
        )
    )

    assert response.status == "completed"
    assert response.version_number == proposal.version_number == 4


@pytest.mark.parametrize(
    ("uncertain", "expected_status"),
    [(False, "failed"), (True, "uncertain")],
)
def test_execute_failure_returns_authoritative_terminal_version(
    monkeypatch: pytest.MonkeyPatch, uncertain: bool, expected_status: str
) -> None:
    proposal = _proposal(status="approved", version=2)
    service = _service(proposal)

    async def handler(_context: object, _parameters: dict) -> ToolExecutionResult:
        raise ToolExecutionError(
            "Provider outcome was not confirmed.",
            code="provider_error",
            uncertain=uncertain,
        )

    monkeypatch.setattr(execution_module, "tool_handler", lambda _identity: handler)
    response = asyncio.run(
        service.execute_proposal(
            proposal_id=proposal.id,
            organization_id=proposal.organization_id,
            request=ActionExecuteRequest(expected_version=2),
        )
    )

    assert response.status == expected_status
    assert response.version_number == proposal.version_number == 4


def test_execute_rejects_stale_version_before_handler(monkeypatch: pytest.MonkeyPatch) -> None:
    proposal = _proposal(status="approved", version=3)
    service = _service(proposal)
    handler = AsyncMock(side_effect=AssertionError("stale action must not execute"))
    monkeypatch.setattr(execution_module, "tool_handler", lambda _identity: handler)

    with pytest.raises(ActionExecutionError) as exc:
        asyncio.run(
            service.execute_proposal(
                proposal_id=proposal.id,
                organization_id=proposal.organization_id,
                request=ActionExecuteRequest(expected_version=2),
            )
        )

    assert exc.value.code == "stale_proposal_version"
    assert proposal.status == "approved"
    assert proposal.version_number == 3
    handler.assert_not_awaited()
    service.session.commit.assert_not_awaited()


def test_execute_expiry_transition_increments_version_and_does_not_execute() -> None:
    proposal = _proposal(status="approved", version=3, expired=True)
    service = _service(proposal)

    with pytest.raises(ActionExecutionError) as exc:
        asyncio.run(
            service.execute_proposal(
                proposal_id=proposal.id,
                organization_id=proposal.organization_id,
                request=ActionExecuteRequest(expected_version=3),
            )
        )

    assert exc.value.code == "proposal_expired"
    assert proposal.status == "expired"
    assert proposal.version_number == 4
    service.session.commit.assert_awaited_once()
