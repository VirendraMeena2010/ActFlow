"""Offline unit tests for reconciling uncertain Gmail-send executions (NX-04-01).

These tests assert the properties that matter for a safe reconciliation:

* the deterministic Message-ID is reproduced exactly from persisted execution data;
* only an ``uncertain`` proposal may be reconciled, and eligibility is decided
  before Gmail is contacted;
* a found message completes the proposal, a confirmed-absent message fails it;
* provider failures are never treated as evidence of absence — the proposal stays
  ``uncertain`` and the caller receives a 503;
* organization scoping, audit records, and execution/proposal consistency hold.

No database, network, or provider is used: the session, credentials, and Gmail
client are all fakes.
"""

from __future__ import annotations

import asyncio
import copy
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid4

import pytest

from app.db.models.action import ActionExecution, ActionProposal
from app.integrations.gmail_client import GmailApiError
from app.schemas.actions import ActionExecuteRequest
from app.services import action_execution as execution_module
from app.services.action_execution import (
    RECONCILIATION_CONFIRMATION_INTERVAL_SECONDS,
    RECONCILIATION_GRACE_PERIOD_SECONDS,
    ActionExecutionError,
    ActionExecutionService,
    _binding_hash,
    _idempotency_key,
)
from app.tools.handlers import GMAIL_SEND_EMAIL

PARAMETERS = {"to": ["owner@example.com"], "subject": "Status", "body": "Body"}

# A fixed clock keeps grace-period and confirmation arithmetic deterministic.
RECONCILIATION_NOW = datetime(2026, 11, 27, 12, 0, tzinfo=UTC)
_UNSET: Any = object()


class _Credentials:
    token = "access-token-value"
    refresh_token = "refresh-token-value"
    expiry = None


class _FakeGmailClient:
    """Records the arguments of the single Gmail list call it receives."""

    calls: list[dict[str, Any]] = []
    response: Any = {"messages": []}
    error: BaseException | None = None
    closed = 0

    def __init__(self, **kwargs: Any) -> None:
        self.kwargs = kwargs

    def list_messages(self, **kwargs: Any) -> Any:
        type(self).calls.append(kwargs)
        if type(self).error is not None:
            raise type(self).error
        return type(self).response

    def close(self) -> None:
        type(self).closed += 1


# The mailbox that performed the send in the default fixtures. Reconciliation is
# only allowed against this recorded owner, never against the caller by default.
OWNER_USER_ID = uuid4()
OWNER_INTEGRATION_ID = uuid4()


class _FakeIntegrationService:
    fernet = object()
    integration_id: UUID | None = OWNER_INTEGRATION_ID
    integration_status = "active"
    requested_organization: UUID | None = None

    def __init__(self, session: Any, user_id: UUID) -> None:
        self.session = session
        self.user_id = user_id

    async def get_integration(self, organization_id: UUID) -> Any:
        type(self).requested_organization = organization_id
        if type(self).integration_id is None:
            return None
        return SimpleNamespace(
            id=type(self).integration_id, user_id=self.user_id, status=type(self).integration_status
        )

    async def get_credentials_read_only(self, organization_id: UUID) -> Any:
        type(self).requested_organization = organization_id
        return _Credentials()


def _proposal(
    *,
    status: str = "uncertain",
    action_type: str = GMAIL_SEND_EMAIL,
    organization_id: UUID | None = None,
    proposal_id: UUID | None = None,
    version_number: int = 4,
    executed_at: Any = _UNSET,
    execution_result: dict[str, Any] | None = None,
) -> ActionProposal:
    return ActionProposal(
        id=proposal_id or uuid4(),
        organization_id=organization_id or uuid4(),
        user_id=uuid4(),
        workspace_id=None,
        action_type=action_type,
        action_parameters=PARAMETERS,
        status=status,
        approval_required=True,
        approved_by=uuid4(),
        approved_at=datetime.now(UTC),
        approval_parameters=PARAMETERS,
        approval_binding_hash=_binding_hash(PARAMETERS),
        execution_result=(
            execution_result
            if execution_result is not None
            else {"code": "execution_timeout", "uncertain": True}
        ),
        executed_at=datetime.now(UTC) if executed_at is _UNSET else executed_at,
        error_message="Gmail did not confirm the send in time.",
        expires_at=None,
        version_number=version_number,
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )


def _execution(
    *,
    proposal_id: UUID,
    status: str = "uncertain",
    idempotency_key: str | None = "persisted-key",
    execution_user_id: UUID | None = OWNER_USER_ID,
    integration_id: UUID | None = OWNER_INTEGRATION_ID,
    created_at: Any = _UNSET,
    execution_result: dict[str, Any] | None = None,
) -> ActionExecution:
    return ActionExecution(
        id=uuid4(),
        action_proposal_id=proposal_id,
        execution_attempt=1,
        status=status,
        execution_result=(
            execution_result
            if execution_result is not None
            else {"code": "execution_timeout", "uncertain": True}
        ),
        error_message="Gmail did not confirm the send in time.",
        idempotency_key=idempotency_key,
        execution_user_id=execution_user_id,
        integration_id=integration_id,
        created_at=datetime.now(UTC) if created_at is _UNSET else created_at,
    )


def _session(*results: Any) -> AsyncMock:
    session = AsyncMock()
    session.execute = AsyncMock(side_effect=[_scalar_result(value) for value in results])
    session.commit = AsyncMock()
    session.rollback = AsyncMock()
    session.refresh = AsyncMock()
    session.add = MagicMock()
    session.flush = AsyncMock()
    return session


def _scalar_result(value: Any) -> MagicMock:
    result = MagicMock()
    result.scalar_one_or_none.return_value = value
    return result


@pytest.fixture(autouse=True)
def _iso(monkeypatch: pytest.MonkeyPatch) -> None:
    async def _allow(*_: object, **__: object) -> UUID:
        return uuid4()

    monkeypatch.setattr(
        execution_module, "get_authorized_organization", AsyncMock(side_effect=_allow)
    )
    _FakeGmailClient.calls = []
    _FakeGmailClient.response = {"messages": []}
    _FakeGmailClient.error = None
    _FakeGmailClient.closed = 0
    _FakeIntegrationService.integration_id = OWNER_INTEGRATION_ID
    _FakeIntegrationService.integration_status = "active"
    monkeypatch.setattr(execution_module, "IntegrationService", _FakeIntegrationService)
    monkeypatch.setattr(execution_module, "GmailClient", _FakeGmailClient)


@pytest.fixture
def audit_events(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    recorded: list[dict[str, Any]] = []

    async def _record(_session: Any, **kwargs: Any) -> None:
        recorded.append(kwargs)

    monkeypatch.setattr(execution_module, "record_audit_event", _record)
    return recorded


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> dict[str, datetime]:
    """Fix the service clock so grace/confirmation windows are exercised exactly."""
    state = {"now": RECONCILIATION_NOW}
    monkeypatch.setattr(execution_module, "_utc_now", lambda: state["now"])
    return state


def _confirmed_absent(
    proposal: ActionProposal,
    execution: ActionExecution,
    clock: dict[str, datetime],
) -> Any:
    """Drive reconciliation through the required two post-grace confirmations."""
    _FakeGmailClient.response = {"messages": []}
    _run(proposal, execution, organization_id=proposal.organization_id)
    clock["now"] += timedelta(seconds=RECONCILIATION_CONFIRMATION_INTERVAL_SECONDS)
    return _run(proposal, execution, organization_id=proposal.organization_id)


def _run(
    proposal: ActionProposal,
    execution: ActionExecution,
    *,
    organization_id: UUID,
    user_id: UUID | None = None,
):
    caller = user_id if user_id is not None else OWNER_USER_ID
    service = ActionExecutionService(_session(proposal, execution), caller)
    return asyncio.run(
        service.reconcile_uncertain(
            proposal_id=proposal.id,
            organization_id=organization_id,
        )
    )


class TestDeterministicMessageId:
    def test_uses_the_persisted_execution_key(self):
        proposal = _proposal()
        execution = _execution(proposal_id=proposal.id, idempotency_key="stored-key")
        message_id = ActionExecutionService.reconciliation_message_id(proposal, execution)
        assert message_id == "actflow-stored-key@actflow.invalid"

    def test_falls_back_to_the_recomputed_idempotency_key(self):
        proposal = _proposal()
        execution = _execution(proposal_id=proposal.id, idempotency_key=None)
        expected_key = _idempotency_key(proposal.id, _binding_hash(PARAMETERS))
        assert ActionExecutionService.reconciliation_message_id(
            proposal, execution
        ) == f"actflow-{expected_key}@actflow.invalid"

    def test_recomputed_key_matches_the_execution_path(self):
        proposal = _proposal()
        execution = _execution(proposal_id=proposal.id, idempotency_key=None)
        key = _idempotency_key(proposal.id, _binding_hash(PARAMETERS))
        expected = f"actflow-{key}@actflow.invalid"
        assert ActionExecutionService.reconciliation_message_id(proposal, execution) == expected

    def test_uses_the_approval_parameters_when_present(self):
        approved = {"to": ["approved@example.com"], "subject": "s", "body": "b"}
        proposal = _proposal()
        proposal.approval_parameters = approved
        proposal.action_parameters = PARAMETERS
        execution = _execution(proposal_id=proposal.id, idempotency_key=None)
        key = _idempotency_key(proposal.id, _binding_hash(approved))
        expected = f"actflow-{key}@actflow.invalid"
        assert ActionExecutionService.reconciliation_message_id(proposal, execution) == expected

    def test_blank_persisted_key_is_not_trusted(self):
        proposal = _proposal()
        execution = _execution(proposal_id=proposal.id, idempotency_key="")
        expected_key = _idempotency_key(proposal.id, _binding_hash(PARAMETERS))
        assert ActionExecutionService.reconciliation_message_id(
            proposal, execution
        ) == f"actflow-{expected_key}@actflow.invalid"


class TestReconcileFound:
    def test_found_message_completes_the_proposal(self, audit_events):
        proposal = _proposal(status="uncertain", version_number=4)
        execution = _execution(proposal_id=proposal.id)
        _FakeGmailClient.response = {"messages": [{"id": "gmail-message-1"}]}

        response = _run(proposal, execution, organization_id=proposal.organization_id)

        assert response.status == "completed"
        assert response.version_number == 5
        assert response.error_message is None
        assert execution.status == "completed"
        assert execution.error_message is None
        assert proposal.status == "completed"
        assert proposal.executed_at is not None

    def test_found_message_searches_the_deterministic_message_id(self, audit_events):
        proposal = _proposal()
        execution = _execution(proposal_id=proposal.id, idempotency_key="abc123")
        _FakeGmailClient.response = {"messages": [{"id": "gmail-message-1"}]}

        _run(proposal, execution, organization_id=proposal.organization_id)

        assert _FakeGmailClient.calls == [
            {"max_results": 10, "query": "rfc822msgid:actflow-abc123@actflow.invalid"}
        ]
        assert _FakeGmailClient.closed == 1

    def test_found_message_records_provider_reference_and_bounded_metadata(self, audit_events):
        proposal = _proposal()
        execution = _execution(proposal_id=proposal.id)
        _FakeGmailClient.response = {"messages": [{"id": "gmail-message-1"}]}

        _run(proposal, execution, organization_id=proposal.organization_id)

        reconciliation = execution.execution_result["reconciliation"]
        assert execution.execution_result["provider_reference"] == "gmail-message-1"
        assert reconciliation["found"] is True
        assert reconciliation["conclusive"] is True
        assert reconciliation["outcome"] == "completed"
        assert set(reconciliation) == {
            "found",
            "conclusive",
            "outcome",
            "checked_at",
            "query",
        }
        assert reconciliation["query"].startswith("rfc822msgid:actflow-")
        assert proposal.execution_result == execution.execution_result

    def test_found_message_replaces_stale_uncertainty_and_keeps_it_nested(self, audit_events):
        proposal = _proposal()
        execution = _execution(proposal_id=proposal.id)
        execution.execution_result = {
            "code": "execution_timeout",
            "extra": "kept",
            "uncertain": True,
            "retryable": True,
            "message": "Gmail did not confirm the send in time.",
        }
        _FakeGmailClient.response = {"messages": [{"id": "gmail-message-1"}]}

        _run(proposal, execution, organization_id=proposal.organization_id)

        result = execution.execution_result
        # The current result describes reality; the provisional attempt is kept
        # only as history, so nothing can report a completed send as uncertain.
        assert result["code"] == "reconciled_found"
        assert result["outcome"] == "completed"
        assert result["uncertain"] is False
        assert result["retryable"] is False
        assert "may have been sent" not in result["message"]
        assert result["previous_attempt"]["code"] == "execution_timeout"
        assert result["previous_attempt"]["extra"] == "kept"
        assert execution.error_message is None
        assert proposal.error_message is None
        assert proposal.execution_result == result

    def test_found_message_writes_the_reconciliation_audit_event(self, audit_events):
        proposal = _proposal()
        execution = _execution(proposal_id=proposal.id)
        _FakeGmailClient.response = {"messages": [{"id": "gmail-message-1"}]}

        _run(proposal, execution, organization_id=proposal.organization_id)

        assert [event["event_type"] for event in audit_events] == [
            "action_proposal.reconciled"
        ]
        assert audit_events[0]["target_id"] == proposal.id
        assert audit_events[0]["details"]["found"] is True
        assert audit_events[0]["details"]["execution_id"] == str(execution.id)


class TestConfirmedAbsence:
    """Absence is terminal only after the grace period and a second confirmation."""

    def test_confirmed_absence_fails_the_proposal(self, audit_events, clock):
        proposal = _proposal(executed_at=RECONCILIATION_NOW - timedelta(hours=2))
        execution = _execution(proposal_id=proposal.id)

        response = _confirmed_absent(proposal, execution, clock)

        assert response.status == "failed"
        assert response.error_message == "Gmail confirmed that the message was not found."
        assert execution.status == "failed"
        assert proposal.status == "failed"
        assert execution.execution_result["reconciliation"]["found"] is False
        assert execution.execution_result["code"] == "reconciled_absent"
        assert execution.execution_result["uncertain"] is False
        assert execution.execution_result["retryable"] is False

    def test_confirmed_absence_is_audited(self, audit_events, clock):
        proposal = _proposal(executed_at=RECONCILIATION_NOW - timedelta(hours=2))
        execution = _execution(proposal_id=proposal.id)

        _confirmed_absent(proposal, execution, clock)

        assert [event["event_type"] for event in audit_events] == [
            "action_proposal.reconciled"
        ]
        assert audit_events[0]["details"]["found"] is False


class TestEmptyProviderResultIsAnEmptySearch:
    """H-1: an omitted ``messages`` field is a successful empty search.

    Successful, but not proof of absence: the outcome stays ``uncertain`` and the
    caller gets a 200 describing the deferral rather than a terminal failure.
    """

    @pytest.mark.parametrize("response", [{}, {"messages": None}, {"messages": []}])
    def test_a_search_without_matches_is_not_absence(self, audit_events, clock, response):
        proposal = _proposal(executed_at=RECONCILIATION_NOW)
        execution = _execution(proposal_id=proposal.id)
        _FakeGmailClient.response = response

        result = _run(proposal, execution, organization_id=proposal.organization_id)

        assert result.status == "uncertain"
        assert execution.status == "uncertain"
        assert proposal.status == "uncertain"
        assert execution.execution_result["reconciliation"]["found"] is False
        assert execution.execution_result["reconciliation"]["outcome"] == "pending"
        assert execution.execution_result["code"] == "execution_timeout"
        assert execution.execution_result["uncertain"] is True
        assert audit_events == []

    @pytest.mark.parametrize(
        "response",
        [
            "not-a-mapping",
            None,
            {"messages": "not-a-list"},
            {"messages": [{"id": ""}]},
            {"messages": [{"no_id": "x"}]},
            {"messages": ["not-a-mapping"]},
        ],
    )
    def test_a_malformed_result_is_never_read_as_absence(self, audit_events, response):
        proposal = _proposal()
        execution = _execution(proposal_id=proposal.id)
        _FakeGmailClient.response = response
        session = _session(proposal, execution)
        service = ActionExecutionService(session, OWNER_USER_ID)

        with pytest.raises(ActionExecutionError) as excinfo:
            asyncio.run(
                service.reconcile_uncertain(
                    proposal_id=proposal.id, organization_id=proposal.organization_id
                )
            )

        assert excinfo.value.status_code == 503
        assert proposal.status == "uncertain"
        assert execution.status == "uncertain"
        assert audit_events == []


class TestReconcileProviderFailure:
    @pytest.mark.parametrize(
        "error",
        [
            RuntimeError("transport exploded"),
            TimeoutError("slow"),
            OSError("socket closed"),
            ValueError("bad value"),
        ],
    )
    def test_provider_failure_stays_uncertain_and_returns_503(self, audit_events, error):
        proposal = _proposal()
        execution = _execution(proposal_id=proposal.id)
        _FakeGmailClient.error = error
        session = _session(proposal, execution)
        service = ActionExecutionService(session, OWNER_USER_ID)

        with pytest.raises(ActionExecutionError) as excinfo:
            asyncio.run(
                service.reconcile_uncertain(
                    proposal_id=proposal.id, organization_id=proposal.organization_id
                )
            )

        assert excinfo.value.status_code == 503
        assert excinfo.value.code == "gmail_reconciliation_unavailable"
        assert proposal.status == "uncertain"
        assert execution.status == "uncertain"
        assert audit_events == []
        session.commit.assert_not_awaited()
        session.rollback.assert_awaited()

    def test_malformed_provider_response_is_a_503(self, audit_events):
        proposal = _proposal()
        execution = _execution(proposal_id=proposal.id)
        _FakeGmailClient.response = {"messages": "not-a-list"}
        service = ActionExecutionService(_session(proposal, execution), OWNER_USER_ID)

        with pytest.raises(ActionExecutionError) as excinfo:
            asyncio.run(
                service.reconcile_uncertain(
                    proposal_id=proposal.id, organization_id=proposal.organization_id
                )
            )

        assert excinfo.value.status_code == 503
        assert proposal.status == "uncertain"

    def test_message_without_an_id_is_a_503(self, audit_events):
        proposal = _proposal()
        execution = _execution(proposal_id=proposal.id)
        _FakeGmailClient.response = {"messages": [{"id": ""}]}
        service = ActionExecutionService(_session(proposal, execution), OWNER_USER_ID)

        with pytest.raises(ActionExecutionError) as excinfo:
            asyncio.run(
                service.reconcile_uncertain(
                    proposal_id=proposal.id, organization_id=proposal.organization_id
                )
            )

        assert excinfo.value.status_code == 503
        assert proposal.status == "uncertain"

    def test_failure_does_not_advance_the_proposal_version(self, audit_events):
        proposal = _proposal(version_number=7)
        execution = _execution(proposal_id=proposal.id)
        _FakeGmailClient.error = RuntimeError("boom")
        service = ActionExecutionService(_session(proposal, execution), OWNER_USER_ID)

        with pytest.raises(ActionExecutionError):
            asyncio.run(
                service.reconcile_uncertain(
                    proposal_id=proposal.id, organization_id=proposal.organization_id
                )
            )

        assert proposal.version_number == 7


class TestReconcileEligibility:
    def test_non_uncertain_proposal_conflicts_without_contacting_gmail(self, audit_events):
        proposal = _proposal(status="completed")
        execution = _execution(proposal_id=proposal.id)
        service = ActionExecutionService(_session(proposal, execution), OWNER_USER_ID)

        with pytest.raises(ActionExecutionError) as excinfo:
            asyncio.run(
                service.reconcile_uncertain(
                    proposal_id=proposal.id, organization_id=proposal.organization_id
                )
            )

        assert excinfo.value.status_code == 409
        assert excinfo.value.code == "proposal_not_uncertain"
        assert _FakeGmailClient.calls == []

    def test_non_gmail_send_proposal_is_rejected(self, audit_events):
        proposal = _proposal(action_type="calendar.create_event")
        execution = _execution(proposal_id=proposal.id)
        service = ActionExecutionService(_session(proposal, execution), OWNER_USER_ID)

        with pytest.raises(ActionExecutionError) as excinfo:
            asyncio.run(
                service.reconcile_uncertain(
                    proposal_id=proposal.id, organization_id=proposal.organization_id
                )
            )

        assert excinfo.value.status_code == 409
        assert excinfo.value.code == "reconciliation_not_supported"
        assert _FakeGmailClient.calls == []

    def test_missing_execution_record_conflicts(self, audit_events):
        proposal = _proposal()
        service = ActionExecutionService(_session(proposal, None), OWNER_USER_ID)

        with pytest.raises(ActionExecutionError) as excinfo:
            asyncio.run(
                service.reconcile_uncertain(
                    proposal_id=proposal.id, organization_id=proposal.organization_id
                )
            )

        assert excinfo.value.status_code == 409
        assert excinfo.value.code == "uncertain_execution_not_found"
        assert _FakeGmailClient.calls == []

    def test_completed_execution_record_conflicts(self, audit_events):
        proposal = _proposal()
        execution = _execution(proposal_id=proposal.id, status="completed")
        service = ActionExecutionService(_session(proposal, execution), OWNER_USER_ID)

        with pytest.raises(ActionExecutionError) as excinfo:
            asyncio.run(
                service.reconcile_uncertain(
                    proposal_id=proposal.id, organization_id=proposal.organization_id
                )
            )

        assert excinfo.value.code == "uncertain_execution_not_found"


class TestReconcileOrganizationIsolation:
    def test_foreign_organization_proposal_is_not_found(self, audit_events):
        proposal = _proposal()
        # The scoped lookup returns nothing for another organization's proposal.
        service = ActionExecutionService(_session(None), OWNER_USER_ID)

        with pytest.raises(ActionExecutionError) as excinfo:
            asyncio.run(
                service.reconcile_uncertain(
                    proposal_id=proposal.id, organization_id=uuid4()
                )
            )

        assert excinfo.value.status_code == 404
        assert excinfo.value.code == "action_proposal_not_found"
        assert _FakeGmailClient.calls == []

    def test_organization_access_denied_returns_403(self, monkeypatch, audit_events):
        async def _deny(*_: object, **__: object) -> None:
            raise execution_module.HTTPException(status_code=403, detail="no")

        monkeypatch.setattr(
            execution_module, "get_authorized_organization", AsyncMock(side_effect=_deny)
        )
        proposal = _proposal()
        execution = _execution(proposal_id=proposal.id)
        service = ActionExecutionService(_session(proposal, execution), OWNER_USER_ID)

        with pytest.raises(ActionExecutionError) as excinfo:
            asyncio.run(
                service.reconcile_uncertain(
                    proposal_id=proposal.id, organization_id=uuid4()
                )
            )

        assert excinfo.value.status_code == 403
        assert excinfo.value.code == "no_organization_access"
        assert _FakeGmailClient.calls == []

    def test_credentials_are_requested_for_the_callers_organization(self, audit_events):
        proposal = _proposal()
        execution = _execution(proposal_id=proposal.id)
        _FakeGmailClient.response = {"messages": [{"id": "m"}]}

        _run(proposal, execution, organization_id=proposal.organization_id)

        assert _FakeIntegrationService.requested_organization == proposal.organization_id


class TestReconcileConcurrency:
    def test_a_second_request_after_a_completed_transition_conflicts(self, audit_events):
        proposal = _proposal()
        execution = _execution(proposal_id=proposal.id)
        _FakeGmailClient.response = {"messages": [{"id": "gmail-message-1"}]}

        _run(proposal, execution, organization_id=proposal.organization_id)
        assert proposal.status == "completed"

        # The row lock cannot be emulated offline; a second attempt observes the
        # persisted terminal state and must refuse instead of transitioning again.
        service = ActionExecutionService(_session(proposal, execution), OWNER_USER_ID)
        with pytest.raises(ActionExecutionError) as excinfo:
            asyncio.run(
                service.reconcile_uncertain(
                    proposal_id=proposal.id, organization_id=proposal.organization_id
                )
            )

        assert excinfo.value.status_code == 409
        assert len(_FakeGmailClient.calls) == 1

    def test_the_proposal_is_locked_before_gmail_is_contacted(self, audit_events):
        proposal = _proposal()
        execution = _execution(proposal_id=proposal.id)
        _FakeGmailClient.response = {"messages": []}
        session = _session(proposal, execution)
        service = ActionExecutionService(session, OWNER_USER_ID)

        asyncio.run(
            service.reconcile_uncertain(
                proposal_id=proposal.id, organization_id=proposal.organization_id
            )
        )

        statements = [call.args[0] for call in session.execute.await_args_list]
        assert len(statements) == 2
        for statement in statements:
            assert statement._for_update_arg is not None


class TestReconciliationMailboxOwnership:
    """H-2: reconciliation only ever searches the recorded sending mailbox."""

    def test_the_recorded_mailbox_is_used(self, audit_events):
        proposal = _proposal()
        execution = _execution(proposal_id=proposal.id)
        _FakeGmailClient.response = {"messages": [{"id": "gmail-message-1"}]}

        result = _run(proposal, execution, organization_id=proposal.organization_id)

        assert result.status == "completed"
        assert _FakeIntegrationService.requested_organization == proposal.organization_id
        assert _FakeGmailClient.calls == [
            {
                "max_results": 10,
                "query": "rfc822msgid:actflow-persisted-key@actflow.invalid",
            }
        ]

    def test_another_organization_member_cannot_substitute_their_mailbox(self, audit_events):
        proposal = _proposal()
        execution = _execution(proposal_id=proposal.id)
        _FakeGmailClient.response = {"messages": []}

        with pytest.raises(ActionExecutionError) as excinfo:
            _run(
                proposal,
                execution,
                organization_id=proposal.organization_id,
                user_id=uuid4(),
            )

        assert excinfo.value.status_code == 403
        assert excinfo.value.code == "reconciliation_not_permitted"
        # No provider call, no transition: the other member's mailbox is never used.
        assert _FakeGmailClient.calls == []
        assert proposal.status == "uncertain"
        assert execution.status == "uncertain"
        assert audit_events == []

    @pytest.mark.parametrize(
        "user_id,integration_id",
        [(None, OWNER_INTEGRATION_ID), (OWNER_USER_ID, None), (None, None)],
    )
    def test_legacy_executions_without_a_recorded_mailbox_fail_safely(
        self, audit_events, user_id, integration_id
    ):
        proposal = _proposal()
        execution = _execution(
            proposal_id=proposal.id,
            execution_user_id=user_id,
            integration_id=integration_id,
        )

        with pytest.raises(ActionExecutionError) as excinfo:
            _run(proposal, execution, organization_id=proposal.organization_id)

        assert excinfo.value.status_code == 409
        assert excinfo.value.code == "reconciliation_owner_unavailable"
        assert _FakeGmailClient.calls == []
        assert proposal.status == "uncertain"

    def test_a_deleted_integration_fails_safely(self, audit_events):
        proposal = _proposal()
        execution = _execution(proposal_id=proposal.id)
        _FakeIntegrationService.integration_id = None

        with pytest.raises(ActionExecutionError) as excinfo:
            _run(proposal, execution, organization_id=proposal.organization_id)

        assert excinfo.value.status_code == 409
        assert excinfo.value.code == "reconciliation_owner_unavailable"
        assert _FakeGmailClient.calls == []

    def test_a_replaced_mailbox_fails_safely(self, audit_events):
        proposal = _proposal()
        execution = _execution(proposal_id=proposal.id)
        _FakeIntegrationService.integration_id = uuid4()

        with pytest.raises(ActionExecutionError) as excinfo:
            _run(proposal, execution, organization_id=proposal.organization_id)

        assert excinfo.value.status_code == 409
        assert excinfo.value.code == "reconciliation_owner_unavailable"
        assert _FakeGmailClient.calls == []

    def test_an_ownership_mismatch_never_produces_an_absent_transition(self, audit_events):
        proposal = _proposal()
        execution = _execution(proposal_id=proposal.id, execution_user_id=uuid4())
        _FakeGmailClient.response = {"messages": []}

        with pytest.raises(ActionExecutionError):
            _run(proposal, execution, organization_id=proposal.organization_id)

        assert proposal.status == "uncertain"
        assert execution.status == "uncertain"
        assert execution.execution_result == {"code": "execution_timeout", "uncertain": True}
        assert audit_events == []


class TestReconcileRouteContract:
    def test_reconcile_route_is_registered(self):
        from app.api.routes.actions import router

        paths = {(route.path, tuple(sorted(route.methods))) for route in router.routes}
        assert ("/actions/{proposal_id}/reconcile", ("POST",)) in paths


class TestReconciliationGracePeriod:
    """F-01: an empty search is never by itself proof that a send did not happen."""

    def test_an_immediate_search_after_a_timeout_stays_uncertain(self, audit_events, clock):
        proposal = _proposal(executed_at=RECONCILIATION_NOW)
        execution = _execution(proposal_id=proposal.id, created_at=RECONCILIATION_NOW)

        response = _run(proposal, execution, organization_id=proposal.organization_id)

        assert response.status == "uncertain"
        assert proposal.status == "uncertain"
        assert execution.status == "uncertain"
        assert audit_events == []
        reconciliation = execution.execution_result["reconciliation"]
        assert reconciliation["reason"] == "grace_period"
        assert reconciliation["conclusive"] is False
        assert reconciliation["retry_after_seconds"] == RECONCILIATION_GRACE_PERIOD_SECONDS
        assert reconciliation["grace_ends_at"] == (
            RECONCILIATION_NOW + timedelta(seconds=RECONCILIATION_GRACE_PERIOD_SECONDS)
        ).isoformat()

    def test_the_original_attempt_is_preserved_and_not_retryable(self, audit_events, clock):
        proposal = _proposal(executed_at=RECONCILIATION_NOW)
        execution = _execution(
            proposal_id=proposal.id,
            created_at=RECONCILIATION_NOW,
            execution_result={
                "code": "execution_timeout",
                "uncertain": True,
                "retryable": True,
                "message": "Gmail did not confirm the send in time. The message may have "
                "been sent; reconcile before retrying.",
            },
        )

        _run(proposal, execution, organization_id=proposal.organization_id)

        assert execution.execution_result["code"] == "execution_timeout"
        assert execution.execution_result["uncertain"] is True
        # An unproven absence is never presented as retryable.
        assert execution.execution_result["retryable"] is False
        assert execution.execution_result["message"] == (
            "Gmail did not confirm the send in time. The message may have been sent; "
            "reconcile before retrying."
        )
        assert execution.error_message == "Gmail did not confirm the send in time."
        assert proposal.error_message == "Gmail did not confirm the send in time."
        assert proposal.executed_at == RECONCILIATION_NOW

    def test_prior_attempt_metadata_survives_a_deferral(self, audit_events, clock):
        recorded = {
            "code": "execution_timeout",
            "uncertain": True,
            "attempt_notes": {"thread": "kept"},
        }
        proposal = _proposal(executed_at=RECONCILIATION_NOW, execution_result=recorded)
        execution = _execution(
            proposal_id=proposal.id,
            created_at=RECONCILIATION_NOW,
            execution_result=recorded,
        )

        _run(proposal, execution, organization_id=proposal.organization_id)

        assert execution.execution_result["attempt_notes"] == {"thread": "kept"}
        assert execution.execution_result["code"] == "execution_timeout"

    def test_an_empty_search_late_in_the_grace_period_stays_uncertain(self, audit_events, clock):
        proposal = _proposal(executed_at=RECONCILIATION_NOW - timedelta(seconds=540))
        execution = _execution(proposal_id=proposal.id)

        _run(proposal, execution, organization_id=proposal.organization_id)

        reconciliation = execution.execution_result["reconciliation"]
        assert proposal.status == "uncertain"
        assert reconciliation["reason"] == "grace_period"
        assert reconciliation["retry_after_seconds"] == 60

    def test_one_second_before_the_boundary_is_still_inside_the_grace_period(
        self, audit_events, clock
    ):
        proposal = _proposal(
            executed_at=RECONCILIATION_NOW
            - timedelta(seconds=RECONCILIATION_GRACE_PERIOD_SECONDS - 1)
        )
        execution = _execution(proposal_id=proposal.id)

        _run(proposal, execution, organization_id=proposal.organization_id)

        assert execution.execution_result["reconciliation"]["reason"] == "grace_period"
        assert proposal.status == "uncertain"

    def test_the_exact_grace_boundary_counts_as_elapsed_but_not_as_absence(
        self, audit_events, clock
    ):
        proposal = _proposal(
            executed_at=RECONCILIATION_NOW
            - timedelta(seconds=RECONCILIATION_GRACE_PERIOD_SECONDS)
        )
        execution = _execution(proposal_id=proposal.id)

        response = _run(proposal, execution, organization_id=proposal.organization_id)

        reconciliation = execution.execution_result["reconciliation"]
        assert response.status == "uncertain"
        assert reconciliation["reason"] == "confirmation_required"
        assert reconciliation["empty_confirmations"] == 1
        assert reconciliation["retry_after_seconds"] == (
            RECONCILIATION_CONFIRMATION_INTERVAL_SECONDS
        )

    def test_a_future_timestamp_keeps_the_outcome_inside_the_grace_period(
        self, audit_events, clock
    ):
        proposal = _proposal(executed_at=RECONCILIATION_NOW + timedelta(hours=1))
        execution = _execution(proposal_id=proposal.id)

        _run(proposal, execution, organization_id=proposal.organization_id)

        assert execution.execution_result["reconciliation"]["reason"] == "grace_period"
        assert proposal.status == "uncertain"

    def test_a_missing_reference_timestamp_never_establishes_absence(self, audit_events, clock):
        proposal = _proposal(executed_at=None)
        execution = _execution(proposal_id=proposal.id, created_at=None)

        response = _run(proposal, execution, organization_id=proposal.organization_id)

        reconciliation = execution.execution_result["reconciliation"]
        assert response.status == "uncertain"
        assert reconciliation["reason"] == "attempt_timestamp_unavailable"
        assert reconciliation["empty_confirmations"] == 0
        assert reconciliation["retry_after_seconds"] > 0

    def test_a_naive_reference_timestamp_is_read_as_utc(self, audit_events, clock):
        naive = (RECONCILIATION_NOW - timedelta(hours=2)).replace(tzinfo=None)
        proposal = _proposal(executed_at=naive)
        execution = _execution(proposal_id=proposal.id)

        _run(proposal, execution, organization_id=proposal.organization_id)

        reconciliation = execution.execution_result["reconciliation"]
        assert reconciliation["reason"] == "confirmation_required"
        assert reconciliation["grace_ends_at"] == (
            naive.replace(tzinfo=UTC) + timedelta(seconds=RECONCILIATION_GRACE_PERIOD_SECONDS)
        ).isoformat()

    def test_the_execution_timestamp_is_used_when_the_proposal_has_none(
        self, audit_events, clock
    ):
        proposal = _proposal(executed_at=None)
        execution = _execution(
            proposal_id=proposal.id, created_at=RECONCILIATION_NOW - timedelta(minutes=30)
        )

        _run(proposal, execution, organization_id=proposal.organization_id)

        assert execution.execution_result["reconciliation"]["reason"] == ("confirmation_required")

    def test_repeated_searches_inside_the_grace_period_are_stable(self, audit_events, clock):
        proposal = _proposal(executed_at=RECONCILIATION_NOW)
        execution = _execution(proposal_id=proposal.id)

        for _ in range(3):
            clock["now"] += timedelta(minutes=1)
            response = _run(proposal, execution, organization_id=proposal.organization_id)
            assert response.status == "uncertain"

        reconciliation = execution.execution_result["reconciliation"]
        assert reconciliation["reason"] == "grace_period"
        assert reconciliation["empty_confirmations"] == 0
        assert execution.status == "uncertain"
        assert audit_events == []

    def test_a_message_found_during_the_grace_period_completes(self, audit_events, clock):
        proposal = _proposal(executed_at=RECONCILIATION_NOW - timedelta(minutes=1))
        execution = _execution(proposal_id=proposal.id)
        _FakeGmailClient.response = {"messages": [{"id": "gmail-message-1"}]}

        response = _run(proposal, execution, organization_id=proposal.organization_id)

        assert response.status == "completed"
        assert execution.execution_result["code"] == "reconciled_found"
        assert execution.execution_result["reconciliation"]["outcome"] == "completed"

    def test_a_message_found_after_the_grace_period_completes(self, audit_events, clock):
        proposal = _proposal(executed_at=RECONCILIATION_NOW - timedelta(days=1))
        execution = _execution(proposal_id=proposal.id)
        _FakeGmailClient.response = {"messages": [{"id": "gmail-message-1"}]}

        response = _run(proposal, execution, organization_id=proposal.organization_id)

        assert response.status == "completed"
        assert proposal.status == "completed"
        assert execution.status == "completed"


class TestReconciliationConfirmationSequence:
    """After the grace period a second, later search must confirm the first."""

    def test_one_post_grace_empty_search_does_not_fail_the_proposal(self, audit_events, clock):
        proposal = _proposal(executed_at=RECONCILIATION_NOW - timedelta(hours=2))
        execution = _execution(proposal_id=proposal.id)

        response = _run(proposal, execution, organization_id=proposal.organization_id)

        reconciliation = execution.execution_result["reconciliation"]
        assert response.status == "uncertain"
        assert execution.status == "uncertain"
        assert reconciliation["outcome"] == "pending"
        assert reconciliation["reason"] == "confirmation_required"
        assert reconciliation["empty_confirmations"] == 1
        assert reconciliation["first_empty_at"] == RECONCILIATION_NOW.isoformat()
        assert reconciliation["retry_after_seconds"] == (
            RECONCILIATION_CONFIRMATION_INTERVAL_SECONDS
        )
        assert audit_events == []

    def test_a_second_search_before_the_interval_still_does_not_fail(self, audit_events, clock):
        proposal = _proposal(executed_at=RECONCILIATION_NOW - timedelta(hours=2))
        execution = _execution(proposal_id=proposal.id)

        _run(proposal, execution, organization_id=proposal.organization_id)
        clock["now"] += timedelta(seconds=60)
        response = _run(proposal, execution, organization_id=proposal.organization_id)

        reconciliation = execution.execution_result["reconciliation"]
        assert response.status == "uncertain"
        assert reconciliation["reason"] == "confirmation_required"
        assert reconciliation["empty_confirmations"] == 2
        # Polling must not push the confirmation deadline away.
        assert reconciliation["first_empty_at"] == RECONCILIATION_NOW.isoformat()
        assert reconciliation["retry_after_seconds"] == (
            RECONCILIATION_CONFIRMATION_INTERVAL_SECONDS - 60
        )

    def test_a_second_search_after_the_interval_fails_the_proposal(self, audit_events, clock):
        proposal = _proposal(executed_at=RECONCILIATION_NOW - timedelta(hours=2))
        execution = _execution(proposal_id=proposal.id)

        response = _confirmed_absent(proposal, execution, clock)

        reconciliation = execution.execution_result["reconciliation"]
        assert response.status == "failed"
        assert reconciliation["conclusive"] is True
        assert reconciliation["reason"] == "confirmed_absent"
        assert reconciliation["empty_confirmations"] == 2
        assert reconciliation["retry_after_seconds"] == 0

    def test_a_deferral_then_a_found_message_resolves_successfully(self, audit_events, clock):
        proposal = _proposal(executed_at=RECONCILIATION_NOW)
        execution = _execution(proposal_id=proposal.id)

        deferred = _run(proposal, execution, organization_id=proposal.organization_id)
        assert deferred.status == "uncertain"

        _FakeGmailClient.response = {"messages": [{"id": "gmail-message-late"}]}
        clock["now"] += timedelta(hours=3)
        resolved = _run(proposal, execution, organization_id=proposal.organization_id)

        assert resolved.status == "completed"
        assert execution.execution_result["code"] == "reconciled_found"
        assert execution.execution_result["provider_reference"] == "gmail-message-late"
        assert execution.execution_result["previous_attempt"]["code"] == ("execution_timeout")
        assert audit_events[0]["details"]["found"] is True

    def test_a_previous_attempt_is_nested_when_absence_is_confirmed(self, audit_events, clock):
        recorded = {
            "code": "execution_timeout",
            "uncertain": True,
            "attempt_notes": {"thread": "kept"},
        }
        proposal = _proposal(
            executed_at=RECONCILIATION_NOW - timedelta(hours=2), execution_result=recorded
        )
        execution = _execution(proposal_id=proposal.id, execution_result=recorded)

        _confirmed_absent(proposal, execution, clock)

        result = execution.execution_result
        assert result["code"] == "reconciled_absent"
        assert result["previous_attempt"]["code"] == "execution_timeout"
        assert result["previous_attempt"]["attempt_notes"] == {"thread": "kept"}
        assert "reconciliation" not in result["previous_attempt"]


class TestProviderFailuresAreNotEvidence:
    @pytest.mark.parametrize(
        "error",
        [
            GmailApiError("rate limited", code="rate_limited", status_code=429),
            GmailApiError("unavailable", code="provider_unavailable", status_code=503),
            GmailApiError("forbidden", code="insufficient_permission", status_code=403),
            RuntimeError("transport exploded"),
            TimeoutError("slow"),
        ],
    )
    def test_a_provider_error_does_not_count_as_a_confirmation(
        self, audit_events, clock, error
    ):
        proposal = _proposal(executed_at=RECONCILIATION_NOW - timedelta(hours=2))
        execution = _execution(proposal_id=proposal.id)
        _run(proposal, execution, organization_id=proposal.organization_id)
        recorded = copy.deepcopy(execution.execution_result)

        _FakeGmailClient.error = error
        clock["now"] += timedelta(minutes=30)
        service = ActionExecutionService(
            _session(proposal, execution), OWNER_USER_ID
        )
        with pytest.raises(ActionExecutionError) as excinfo:
            asyncio.run(
                service.reconcile_uncertain(
                    proposal_id=proposal.id, organization_id=proposal.organization_id
                )
            )

        assert excinfo.value.status_code == 503
        assert excinfo.value.code == "gmail_reconciliation_unavailable"
        assert proposal.status == "uncertain"
        assert execution.status == "uncertain"
        assert execution.execution_result == recorded
        assert len(audit_events) == 0

    def test_a_malformed_response_does_not_count_as_a_confirmation(self, audit_events, clock):
        proposal = _proposal(executed_at=RECONCILIATION_NOW - timedelta(hours=2))
        execution = _execution(proposal_id=proposal.id)
        _run(proposal, execution, organization_id=proposal.organization_id)
        recorded = copy.deepcopy(execution.execution_result)

        _FakeGmailClient.response = {"messages": [{"id": 1}]}
        service = ActionExecutionService(_session(proposal, execution), OWNER_USER_ID)
        with pytest.raises(ActionExecutionError) as excinfo:
            asyncio.run(
                service.reconcile_uncertain(
                    proposal_id=proposal.id, organization_id=proposal.organization_id
                )
            )

        assert excinfo.value.status_code == 503
        assert execution.execution_result == recorded
        assert proposal.status == "uncertain"


class TestRetryEligibilityWhileUncertain:
    def test_an_uncertain_proposal_cannot_be_executed_again(self, audit_events, clock):
        proposal = _proposal(executed_at=RECONCILIATION_NOW)
        execution = _execution(proposal_id=proposal.id)
        _run(proposal, execution, organization_id=proposal.organization_id)
        assert proposal.status == "uncertain"

        session = _session(proposal)
        service = ActionExecutionService(session, OWNER_USER_ID)
        with pytest.raises(ActionExecutionError) as excinfo:
            asyncio.run(
                service.execute_proposal(
                    proposal_id=proposal.id,
                    organization_id=proposal.organization_id,
                    request=ActionExecuteRequest(expected_version=proposal.version_number),
                )
            )

        assert excinfo.value.status_code == 409
        assert excinfo.value.code == "proposal_not_approved"
        assert _FakeGmailClient.calls == [
            {"max_results": 10, "query": "rfc822msgid:actflow-persisted-key@actflow.invalid"}
        ]
        session.add.assert_not_called()

    def test_a_confirmed_absence_is_terminal_for_retry(self, audit_events, clock):
        proposal = _proposal(executed_at=RECONCILIATION_NOW - timedelta(hours=2))
        execution = _execution(proposal_id=proposal.id)

        _confirmed_absent(proposal, execution, clock)

        session = _session(proposal)
        service = ActionExecutionService(session, OWNER_USER_ID)
        with pytest.raises(ActionExecutionError) as excinfo:
            asyncio.run(
                service.execute_proposal(
                    proposal_id=proposal.id,
                    organization_id=proposal.organization_id,
                    request=ActionExecuteRequest(expected_version=proposal.version_number),
                )
            )

        assert excinfo.value.code == "proposal_not_approved"
        session.add.assert_not_called()


class TestReconciliationOutcomeOrdering:
    def test_a_successful_result_is_not_overwritten_by_a_later_empty_search(
        self, audit_events, clock
    ):
        proposal = _proposal(executed_at=RECONCILIATION_NOW - timedelta(hours=2))
        execution = _execution(proposal_id=proposal.id)
        _FakeGmailClient.response = {"messages": [{"id": "gmail-message-1"}]}
        _run(proposal, execution, organization_id=proposal.organization_id)
        assert proposal.status == "completed"

        _FakeGmailClient.response = {"messages": []}
        clock["now"] += timedelta(minutes=10)
        service = ActionExecutionService(_session(proposal, execution), OWNER_USER_ID)
        with pytest.raises(ActionExecutionError) as excinfo:
            asyncio.run(
                service.reconcile_uncertain(
                    proposal_id=proposal.id, organization_id=proposal.organization_id
                )
            )

        assert excinfo.value.code == "proposal_not_uncertain"
        assert proposal.status == "completed"
        assert execution.status == "completed"
        assert execution.execution_result["code"] == "reconciled_found"
        assert execution.execution_result["reconciliation"]["found"] is True
        assert len(_FakeGmailClient.calls) == 1

    def test_an_empty_search_never_reopens_a_completed_execution(self, audit_events, clock):
        proposal = _proposal(executed_at=RECONCILIATION_NOW - timedelta(hours=2))
        execution = _execution(proposal_id=proposal.id)
        _FakeGmailClient.response = {"messages": []}
        _run(proposal, execution, organization_id=proposal.organization_id)

        # A concurrent second request sees the deferral and must also stay
        # uncertain rather than racing toward a different status.
        response = _run(proposal, execution, organization_id=proposal.organization_id)

        assert response.status == "uncertain"
        assert proposal.status == "uncertain"
        assert execution.status == "uncertain"
        assert audit_events == []


class TestReconciliationDatabaseGated:
    """Controlled-PostgreSQL coverage. Skipped without ACTFLOW_TEST_DATABASE_URL."""

    def test_database_transitions_audit_and_isolation(self, database_engine, monkeypatch):
        from sqlalchemy import func, select
        from sqlalchemy.ext.asyncio import async_sessionmaker

        from app.db.models import Organization, OrganizationMembership, User
        from app.db.models.audit_event import AuditEvent

        # The provider and its credentials stay faked (no live Gmail); everything
        # else here - the row lock, the transitions, the audit row and the
        # organization isolation - runs against real PostgreSQL.
        async def _fake_mailbox(self, organization_id, execution):
            return _FakeIntegrationService(self.session, self.user_id), _Credentials()

        monkeypatch.setattr(
            ActionExecutionService, "_reconciliation_mailbox", _fake_mailbox
        )

        async def setup():
            factory = async_sessionmaker(database_engine, expire_on_commit=False)
            async with factory() as session:
                org = Organization(name="Reconcile Org", slug=f"reconcile-{uuid4().hex}")
                other = Organization(name="Other Org", slug=f"other-{uuid4().hex}")
                session.add_all([org, other])
                await session.flush()
                actor = User(
                    email=f"actor-{uuid4().hex}@example.com",
                    password_hash="hash",
                    display_name="Actor",
                    status="active",
                )
                session.add(actor)
                await session.flush()
                session.add(
                    OrganizationMembership(
                        organization_id=org.id, user_id=actor.id, role="member", status="active"
                    )
                )
                await session.flush()
                now = datetime.now(UTC)
                proposal = ActionProposal(
                    organization_id=org.id,
                    user_id=actor.id,
                    action_type=GMAIL_SEND_EMAIL,
                    action_parameters=PARAMETERS,
                    status="uncertain",
                    approval_required=True,
                    approved_by=actor.id,
                    approved_at=now,
                    approval_parameters=PARAMETERS,
                    approval_binding_hash=_binding_hash(PARAMETERS),
                    execution_result={"code": "execution_timeout", "uncertain": True},
                    executed_at=now,
                    error_message="Gmail did not confirm the send in time.",
                    version_number=3,
                )
                session.add(proposal)
                await session.flush()
                session.add(
                    ActionExecution(
                        action_proposal_id=proposal.id,
                        execution_attempt=1,
                        status="uncertain",
                        execution_result={"code": "execution_timeout", "uncertain": True},
                        error_message="Gmail did not confirm the send in time.",
                        idempotency_key="db-persisted-key",
                        execution_user_id=actor.id,
                        integration_id=uuid4(),
                    )
                )
                await session.commit()
                return org.id, other.id, actor.id, proposal.id

        org_id, other_id, actor_id, proposal_id = asyncio.run(setup())
        _FakeGmailClient.response = {"messages": [{"id": "gmail-message-db"}]}

        async def reconcile(organization_id, service_org_id):
            factory = async_sessionmaker(database_engine, expire_on_commit=False)
            async with factory() as session:
                service = ActionExecutionService(session, actor_id)
                return await service.reconcile_uncertain(
                    proposal_id=proposal_id, organization_id=service_org_id
                )

        # Another organization cannot reconcile this proposal.
        with pytest.raises(ActionExecutionError) as excinfo:
            asyncio.run(reconcile(other_id, other_id))
        assert excinfo.value.status_code == 404
        assert _FakeGmailClient.calls == []

        response = asyncio.run(reconcile(org_id, org_id))
        assert response.status == "completed"
        assert response.version_number == 4
        assert response.execution_result["reconciliation"]["found"] is True

        # A second reconciliation cannot transition the now-terminal row again.
        with pytest.raises(ActionExecutionError) as excinfo:
            asyncio.run(reconcile(org_id, org_id))
        assert excinfo.value.code == "proposal_not_uncertain"
        assert len(_FakeGmailClient.calls) == 1

        async def state():
            factory = async_sessionmaker(database_engine, expire_on_commit=False)
            async with factory() as session:
                proposal = await session.get(ActionProposal, proposal_id)
                execution = await session.scalar(
                    select(ActionExecution).where(
                        ActionExecution.action_proposal_id == proposal_id
                    )
                )
                assert execution is not None
                audits = await session.scalar(
                    select(func.count())
                    .select_from(AuditEvent)
                    .where(AuditEvent.event_type == "action_proposal.reconciled")
                )
                return proposal.status, execution.status, audits

        assert asyncio.run(state()) == ("completed", "completed", 1)
