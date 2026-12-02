"""Tests for real (non-simulated) action execution.

These tests assert the properties that matter for production:

* an approved action is only reported ``completed`` after a handler returns a
  provider reference;
* provider failures are persisted as failures, never as success;
* unconfirmed outcomes are recorded as ``uncertain`` and are not retried blindly;
* a changed approval binding is rejected;
* every organization-scoped operation enforces membership.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException

from app.db.models.action import ActionProposal
from app.schemas.actions import ActionExecuteRequest
from app.services import action_execution as execution_module
from app.services.action_execution import (
    ActionExecutionError,
    ActionExecutionService,
    _binding_hash,
)
from app.tools.handlers import ToolExecutionError, ToolExecutionResult


def _proposal(
    *,
    status: str = "approved",
    approval_parameters: dict | None = None,
    approval_binding_hash: str | None = None,
    version_number: int = 2,
    action_type: str = "gmail.send_email",
    approval_required: bool = True,
) -> ActionProposal:
    return ActionProposal(
        id=uuid4(),
        organization_id=uuid4(),
        user_id=uuid4(),
        workspace_id=None,
        action_type=action_type,
        action_parameters={"to": ["a@example.com"], "subject": "s", "body": "b"},
        status=status,
        approval_required=approval_required,
        approved_by=uuid4(),
        approved_at=datetime.now(UTC),
        approval_parameters=approval_parameters,
        approval_binding_hash=approval_binding_hash,
        expires_at=None,
        version_number=version_number,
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
def _authorized_org(monkeypatch: pytest.MonkeyPatch) -> None:
    async def _allow(*_: object, **__: object) -> UUID:
        return uuid4()

    monkeypatch.setattr(
        execution_module, "get_authorized_organization", AsyncMock(side_effect=_allow)
    )


def _patch_handler(monkeypatch: pytest.MonkeyPatch, handler: object) -> None:
    monkeypatch.setattr(execution_module, "tool_handler", lambda _identity: handler)


def test_success_requires_provider_reference_and_is_completed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    approval = {"to": ["a@example.com"], "subject": "s", "body": "b"}
    proposal = _proposal(
        approval_parameters=approval,
        approval_binding_hash=_binding_hash(approval),
    )
    service = _service(proposal)

    async def handler(_context: object, _params: dict) -> ToolExecutionResult:
        return ToolExecutionResult(
            provider_reference="msg-123", details={"message_id": "msg-123"}
        )

    _patch_handler(monkeypatch, handler)

    response = asyncio.run(
        service.execute_proposal(
            proposal_id=proposal.id,
            organization_id=proposal.organization_id,
            request=ActionExecuteRequest(expected_version=2),
        )
    )

    assert response.status == "completed"
    assert response.execution_result is not None
    assert response.execution_result["provider_reference"] == "msg-123"
    assert proposal.executed_at is not None
    assert proposal.error_message is None


def test_provider_failure_is_recorded_as_failed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    approval = {"to": ["a@example.com"], "subject": "s", "body": "b"}
    proposal = _proposal(
        approval_parameters=approval,
        approval_binding_hash=_binding_hash(approval),
    )
    service = _service(proposal)

    async def handler(_context: object, _params: dict) -> ToolExecutionResult:
        raise ToolExecutionError(
            "Reconnect Google to restore Gmail access.",
            code="reauthorization_required",
        )

    _patch_handler(monkeypatch, handler)

    response = asyncio.run(
        service.execute_proposal(
            proposal_id=proposal.id,
            organization_id=proposal.organization_id,
            request=ActionExecuteRequest(expected_version=2),
        )
    )

    assert response.status == "failed"
    assert proposal.status == "failed"
    assert proposal.executed_at is not None
    assert "Reconnect Google" in (proposal.error_message or "")
    assert response.execution_result is not None
    assert response.execution_result["retryable"] is False


def test_uncertain_outcome_is_not_reported_as_success(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    approval = {"to": ["a@example.com"], "subject": "s", "body": "b"}
    proposal = _proposal(
        approval_parameters=approval,
        approval_binding_hash=_binding_hash(approval),
    )
    service = _service(proposal)

    async def handler(_context: object, _params: dict) -> ToolExecutionResult:
        raise ToolExecutionError(
            "Gmail did not confirm the send in time.",
            code="execution_timeout",
            uncertain=True,
            retryable=False,
        )

    _patch_handler(monkeypatch, handler)

    response = asyncio.run(
        service.execute_proposal(
            proposal_id=proposal.id,
            organization_id=proposal.organization_id,
            request=ActionExecuteRequest(expected_version=2),
        )
    )

    assert response.status == "uncertain"
    assert proposal.status == "uncertain"
    assert response.execution_result is not None
    assert response.execution_result["uncertain"] is True


def test_registered_tool_without_handler_fails_explicitly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    approval = {"to": ["a@example.com"]}
    proposal = _proposal(
        approval_parameters=approval,
        approval_binding_hash=_binding_hash(approval),
    )
    service = _service(proposal)
    _patch_handler(monkeypatch, None)

    with pytest.raises(ActionExecutionError) as exc:
        asyncio.run(
            service.execute_proposal(
                proposal_id=proposal.id,
                organization_id=proposal.organization_id,
                request=ActionExecuteRequest(expected_version=2),
            )
        )

    assert exc.value.code == "execution_not_implemented"
    assert exc.value.status_code == 501
    assert proposal.status == "failed"
    assert proposal.executed_at is not None


def test_changed_approval_binding_is_rejected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    approval = {"to": ["a@example.com"]}
    proposal = _proposal(
        approval_parameters=approval,
        approval_binding_hash=_binding_hash({"to": ["attacker@example.com"]}),
    )
    service = _service(proposal)

    async def handler(_context: object, _params: dict) -> ToolExecutionResult:
        raise AssertionError("handler must not run when the binding is tampered with")

    _patch_handler(monkeypatch, handler)

    with pytest.raises(ActionExecutionError) as exc:
        asyncio.run(
            service.execute_proposal(
                proposal_id=proposal.id,
                organization_id=proposal.organization_id,
                request=ActionExecuteRequest(expected_version=2),
            )
        )

    assert exc.value.code == "approval_parameters_changed"
    assert proposal.status == "approved"


def test_execution_requires_bound_approval_parameters() -> None:
    proposal = _proposal(approval_parameters=None, approval_binding_hash=None)
    service = _service(proposal)

    with pytest.raises(ActionExecutionError) as exc:
        asyncio.run(
            service.execute_proposal(
                proposal_id=proposal.id,
                organization_id=proposal.organization_id,
                request=ActionExecuteRequest(expected_version=2),
            )
        )

    assert exc.value.code == "approval_parameters_missing"


@pytest.mark.parametrize("method", ["get", "approve", "execute", "reject"])
def test_organization_membership_is_enforced(
    method: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    proposal = _proposal(approval_parameters={"to": ["a@example.com"]})
    service = _service(proposal)

    async def _deny(*_: object, **__: object) -> UUID:
        raise HTTPException(status_code=403, detail="denied")

    monkeypatch.setattr(
        execution_module, "get_authorized_organization", AsyncMock(side_effect=_deny)
    )

    with pytest.raises(ActionExecutionError) as exc:
        if method == "get":
            asyncio.run(
                service.get_proposal(
                    proposal_id=proposal.id, organization_id=proposal.organization_id
                )
            )
        elif method == "approve":
            from app.schemas.actions import ActionApproveRequest

            asyncio.run(
                service.approve_proposal(
                    proposal_id=proposal.id,
                    organization_id=proposal.organization_id,
                    request=ActionApproveRequest(
                        approval_parameters={"to": ["a@example.com"]},
                        expected_version=2,
                    ),
                )
            )
        elif method == "execute":
            asyncio.run(
                service.execute_proposal(
                    proposal_id=proposal.id,
                    organization_id=proposal.organization_id,
                    request=ActionExecuteRequest(expected_version=2),
                )
            )
        else:
            asyncio.run(
                service.reject_proposal(
                    proposal_id=proposal.id,
                    organization_id=proposal.organization_id,
                    expected_version=2,
                )
            )

    assert exc.value.status_code == 403
    assert exc.value.code == "no_organization_access"


def test_builtin_tools_are_registered_with_handlers() -> None:
    from app.tools.builtin import tool_handler
    from app.tools.handlers import registered_handlers
    from app.tools.registry import default_registry

    registry = default_registry()
    identities = {tool.identity for tool in registry.list_tools()}
    assert identities == set(registered_handlers())
    for identity in identities:
        assert tool_handler(identity) is not None
    # Write-capable tools must always require explicit approval.
    assert registry.requires_approval("gmail.send_email") is True
    assert registry.requires_approval("calendar.create_event") is True
    assert registry.requires_approval("calendar.update_event") is True
    assert registry.requires_approval("calendar.cancel_event") is True
