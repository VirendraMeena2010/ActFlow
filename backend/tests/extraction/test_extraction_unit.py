"""Evidence and approval atomicity with mocked database/provider boundaries."""

import asyncio
import json
from datetime import UTC, datetime
from hashlib import sha256
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from app.ai.extraction import GroundedExtractionResult
from app.db.models import Conversation, Message, Task, WorkExtractionSuggestion, Workspace
from app.domains.extraction import ExtractionError
from app.guardrails.policy import EnforcementDecision
from app.schemas.extraction import SuggestionEditRequest
from app.services import extraction as module
from app.services.work import WorkService


def setup(monkeypatch):
    user, organization, workspace_id, conversation_id = (uuid4() for _ in range(4))
    now = datetime.now(UTC)
    workspace = Workspace(
        id=workspace_id,
        organization_id=organization,
        status="active",
        deleted_at=None,
        timezone="UTC",
    )
    conversation = Conversation(
        id=conversation_id,
        workspace_id=workspace_id,
        organization_id=organization,
        created_by=user,
        status="active",
        deleted_at=None,
        conversation_type="general",
        daily_workspace_id=None,
    )
    source = Message(
        id=uuid4(),
        conversation_id=conversation_id,
        organization_id=organization,
        sender_type="user",
        sender_id=user,
        status="completed",
        deleted_at=None,
        sequence_number=1,
        content="I will review the proposal by Friday.",
    )
    suggestion = WorkExtractionSuggestion(
        id=uuid4(),
        organization_id=organization,
        workspace_id=workspace_id,
        conversation_id=conversation_id,
        message_id=source.id,
        created_by=user,
        kind="task",
        status="pending",
        proposed_title="Review proposal",
        proposed_description=None,
        proposed_priority="medium",
        proposed_due_at=None,
        proposed_assigned_to=None,
        proposed_owner_id=None,
        proposed_committed_to=None,
        evidence_quote=source.content,
        model_output={"source_fingerprint": sha256(source.content.encode()).hexdigest()},
        version_number=1,
        created_at=now,
        updated_at=now,
    )
    session = MagicMock()
    session.commit = AsyncMock()
    session.rollback = AsyncMock()
    session.scalar = AsyncMock(side_effect=[suggestion, source, conversation.id])
    added = []
    session.add.side_effect = added.append

    async def flush():
        for record in added:
            if record.id is None:
                record.id = uuid4()

    session.flush = AsyncMock(side_effect=flush)
    gateway = SimpleNamespace(complete=AsyncMock())
    guardrails = MagicMock()
    guardrails.evaluate_input.return_value = SimpleNamespace(decision=EnforcementDecision.ALLOW)
    guardrails.evaluate_output.return_value = SimpleNamespace(decision=EnforcementDecision.ALLOW)
    service = module.ExtractionService(
        session, user, gateway=gateway, guardrails_service=guardrails
    )
    monkeypatch.setattr(service, "_workspace", AsyncMock(return_value=workspace))
    monkeypatch.setattr(module, "get_conversation", AsyncMock(return_value=conversation))
    monkeypatch.setattr(
        "app.services.conversation.get_conversation", AsyncMock(return_value=conversation)
    )
    monkeypatch.setattr(module, "record_audit_event", AsyncMock())
    work = WorkService(session, user, commit_on_write=False)
    work._role = "member"
    monkeypatch.setattr(work, "_workspace", AsyncMock(return_value=workspace))
    monkeypatch.setattr(work, "_responsible_user", AsyncMock())
    monkeypatch.setattr(work, "_audit", AsyncMock())
    factory = MagicMock(return_value=work)
    monkeypatch.setattr(module, "WorkService", factory)
    return service, session, workspace, conversation, source, suggestion, work, factory, added


@pytest.mark.parametrize("quote", ["", "A statement that was never made"])
def test_no_latest_message_fallback_for_missing_evidence(monkeypatch, quote):
    service, session, workspace, conversation, source, suggestion, work, factory, added = setup(
        monkeypatch
    )
    assert asyncio.run(service._find_source_message(conversation, quote, [source])) is None


def test_source_match_requires_exact_owned_completed_message(monkeypatch):
    service, session, workspace, conversation, source, suggestion, work, factory, added = setup(
        monkeypatch
    )
    assert (
        asyncio.run(service._find_source_message(conversation, source.content, [source])) is source
    )
    source.sender_id = uuid4()
    assert asyncio.run(service._find_source_message(conversation, source.content, [source])) is None
    source.sender_id = service.user_id
    source.status = "processing"
    assert asyncio.run(service._find_source_message(conversation, source.content, [source])) is None


def test_approval_public_domain_write_and_suggestion_are_one_commit(monkeypatch):
    service, session, workspace, conversation, source, suggestion, work, factory, added = setup(
        monkeypatch
    )
    result = asyncio.run(service.approve_suggestion(suggestion.id, workspace.id, 1))
    task = next(record for record in added if isinstance(record, Task))
    assert result.record_id == task.id and suggestion.status == "approved"
    assert task.source_reference == str(source.id) and task.created_by == service.user_id
    factory.assert_called_once_with(session, service.user_id, commit_on_write=False)
    session.commit.assert_awaited_once()
    assert suggestion.version_number == 2


def test_approval_audit_failure_rolls_back_both_states_without_split_commit(monkeypatch):
    service, session, workspace, conversation, source, suggestion, work, factory, added = setup(
        monkeypatch
    )
    monkeypatch.setattr(
        module, "record_audit_event", AsyncMock(side_effect=RuntimeError("synthetic failure"))
    )
    with pytest.raises(RuntimeError):
        asyncio.run(service.approve_suggestion(suggestion.id, workspace.id, 1))
    assert any(isinstance(record, Task) for record in added)
    session.commit.assert_not_awaited()
    session.rollback.assert_awaited_once()


@pytest.mark.parametrize("change", ["qualification", "deleted", "other_user", "untracked"])
def test_source_revalidated_at_approval_and_legacy_untracked_proposals_rejected(
    monkeypatch, change
):
    service, session, workspace, conversation, source, suggestion, work, factory, added = setup(
        monkeypatch
    )
    if change == "qualification":
        source.content += " Unless the board rejects it."
    elif change == "deleted":
        source.deleted_at = datetime.now(UTC)
    elif change == "other_user":
        source.sender_id = uuid4()
    else:
        suggestion.model_output = None
    with pytest.raises(ExtractionError) as error:
        asyncio.run(service.approve_suggestion(suggestion.id, workspace.id, 1))
    assert error.value.code == "extraction_source_changed"
    factory.assert_not_called()
    session.commit.assert_not_awaited()
    assert suggestion.status == "pending"


def test_another_employees_suggestion_is_not_workspace_shared(monkeypatch):
    service, session, workspace, conversation, source, suggestion, work, factory, added = setup(
        monkeypatch
    )
    suggestion.created_by = uuid4()
    with pytest.raises(ExtractionError) as error:
        asyncio.run(service.approve_suggestion(suggestion.id, workspace.id, 1))
    assert error.value.status_code == 404
    factory.assert_not_called()


def test_exact_review_version_and_null_edits_are_respected(monkeypatch):
    service, session, workspace, conversation, source, suggestion, work, factory, added = setup(
        monkeypatch
    )
    wrong = SuggestionEditRequest(expected_version=2, title="Edited")
    with pytest.raises(ExtractionError):
        asyncio.run(service.approve_suggestion(suggestion.id, workspace.id, 1, wrong))
    factory.assert_not_called()
    suggestion.proposed_assigned_to = uuid4()
    clear = SuggestionEditRequest(expected_version=1, assigned_to=None)
    asyncio.run(service.approve_suggestion(suggestion.id, workspace.id, 1, clear))
    assert next(record for record in added if isinstance(record, Task)).assigned_to is None


def test_invalid_work_fields_cannot_bypass_public_schema(monkeypatch):
    service, session, workspace, conversation, source, suggestion, work, factory, added = setup(
        monkeypatch
    )
    suggestion.proposed_priority = "unchecked-model-value"
    with pytest.raises(ExtractionError) as error:
        asyncio.run(service.approve_suggestion(suggestion.id, workspace.id, 1))
    assert error.value.status_code == 422
    assert added == []
    session.commit.assert_not_awaited()


def test_complete_evidence_budget_does_not_cut_negation():
    message = Message(id=uuid4(), content="x" * 9000 + " Do not send it.")
    with pytest.raises(ExtractionError) as error:
        module._bounded_evidence([message])
    assert error.value.code == "extraction_evidence_too_large"
    short = Message(id=uuid4(), content="Review the proposal unless it is withdrawn.")
    assert module._bounded_evidence([short]) == [short]


def test_model_evidence_required_even_when_secondary_guardrails_allow(monkeypatch):
    service, session, workspace, conversation, source, suggestion, work, factory, added = setup(
        monkeypatch
    )
    service.gateway.complete.return_value = SimpleNamespace(
        content=json.dumps({"items": [{"kind": "task", "title": "Unsupported"}]})
    )
    with pytest.raises(ExtractionError) as error:
        asyncio.run(service._llm_extract(workspace, conversation, [source]))
    assert error.value.code == "extraction_invalid_output"
    assert service.gateway.complete.call_args.args[0].messages[1].role == "user"
    assert "evidence_quote" in str(GroundedExtractionResult.model_json_schema())


def test_public_work_source_accepts_owned_system_day_without_creator_shortcut(monkeypatch):
    service, session, workspace, conversation, source, suggestion, work, factory, added = setup(
        monkeypatch
    )
    conversation.created_by = None
    conversation.conversation_type = "daily_system"
    conversation.daily_workspace_id = uuid4()
    asyncio.run(service.approve_suggestion(suggestion.id, workspace.id, 1))
    task = next(record for record in added if isinstance(record, Task))
    assert task.source_reference == str(source.id)
    import app.services.conversation as conversation_module

    assert conversation_module.get_conversation.call_args.kwargs == {
        "user_id": service.user_id,
        "lock": True,
    }
