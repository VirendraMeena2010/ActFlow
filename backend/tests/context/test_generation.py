"""Generation reliability with in-memory ORM objects and mocked I/O boundaries."""

import asyncio
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy.sql.dml import Update

from app.context.types import AssembledContext
from app.db.models import Conversation, MemoryRecord, Message
from app.llm.types import LLMResponse
from app.memory.context import MemoryContext, build_memory_context
from app.memory.types import MemoryError
from app.services import conversation as service


def setup(monkeypatch, *, history=None, memories=None, versions=None, busy=None):
    user, organization, workspace, conversation = (uuid4() for _ in range(4))
    now = datetime.now(UTC)
    thread = Conversation(
        id=conversation,
        organization_id=organization,
        workspace_id=workspace,
        created_by=user,
        title="Planning",
        conversation_type="general",
        daily_workspace_id=None,
        origin="user",
        status="active",
        deleted_at=None,
        created_at=now,
        updated_at=now,
    )
    session = MagicMock()
    session.commit = AsyncMock()
    session.rollback = AsyncMock()

    async def refresh(record):
        if record.created_at is None:
            record.created_at = now

    session.refresh = AsyncMock(side_effect=refresh)

    async def execute(statement):
        result = MagicMock()
        if isinstance(statement, Update):
            assistant = session.add_all.call_args.args[0][1]
            params = statement.compile().params
            assistant.status = params["status"]
            assistant.content = params["content"]
            assistant.content_metadata = params["content_metadata"]
            result.scalar_one_or_none.return_value = assistant
        else:
            result.scalars.return_value.all.return_value = busy or []
        return result

    session.execute = AsyncMock(side_effect=execute)
    monkeypatch.setattr(service, "get_conversation", AsyncMock(return_value=thread))
    monkeypatch.setattr(service, "_next_sequence", AsyncMock(return_value=5))

    async def messages(*args, **kwargs):
        return [*(history or []), session.add_all.call_args.args[0][0]]

    monkeypatch.setattr(service, "list_messages", AsyncMock(side_effect=messages))
    memory = MagicMock()
    memory.current_shared_versions = AsyncMock(return_value=versions or {})
    monkeypatch.setattr(service, "MemoryService", lambda *args: memory)
    assembled = AssembledContext(
        conversation_id=str(conversation),
        user_id=str(user),
        workspace_id=str(workspace),
        organization_id=str(organization),
        items=(),
        source_results=(),
        total_characters=0,
        item_count=0,
        failed_sources=(),
        assembled_at=now,
        memory_context=memories or MemoryContext(None, ()),
        context_message="",
    )
    context = MagicMock()
    context.assemble_context = AsyncMock(return_value=assembled)
    monkeypatch.setattr(service, "ContextAssemblyService", MagicMock(return_value=context))
    gateway = MagicMock()
    gateway.complete = AsyncMock(
        return_value=LLMResponse(content="Grounded answer", model="mock-model", provider="mock")
    )
    gateway.persist = AsyncMock()
    return session, thread, user, memory, context, gateway


def grounded_message(memory_id, version, sequence=2):
    return Message(
        id=uuid4(),
        sender_type="assistant",
        content="Grounded historical fact",
        status="completed",
        sequence_number=sequence,
        content_metadata={
            "memory_context": {
                "references": [{"id": str(memory_id), "version": version}],
                "references_complete": True,
            }
        },
    )


def test_stale_history_is_filtered_before_context_and_never_reinjected(monkeypatch):
    memory_id = uuid4()
    stale = grounded_message(memory_id, 1)
    session, thread, user, memory, context, gateway = setup(
        monkeypatch, history=[stale], versions={memory_id: 2}
    )
    _, answer, error = asyncio.run(
        service.submit_user_message(
            session, conversation=thread, user_id=user, content="What changed?", gateway=gateway
        )
    )
    assert error is None and answer.status == "completed"
    assert stale not in context.assemble_context.call_args.kwargs["history_messages"]
    assert all(
        "Grounded historical fact" not in message.content
        for message in gateway.complete.call_args.args[0].messages
    )
    assert answer.content_metadata["memory_context"]["references"] == []
    service.list_messages.assert_awaited_once_with(
        session, thread.id, user_id=user, through_sequence=5, limit=20
    )


def test_direct_and_transitive_versions_survive_new_reply(monkeypatch):
    inherited_id, direct_id = uuid4(), uuid4()
    inherited = grounded_message(inherited_id, 3)
    now = datetime.now(UTC)
    direct = MemoryRecord(
        id=direct_id,
        scope="workspace",
        memory_type="business_knowledge",
        content="Budget is 100, unless the board declines.",
        summary="Budget",
        source_type="user_input",
        source_reference=str(uuid4()),
        verification_status="user_confirmed",
        valid_from=now - timedelta(days=1),
        valid_until=None,
        status="active",
        deleted_at=None,
        version_number=2,
        fact_key=None,
    )
    context = build_memory_context([(direct, 1.0)])
    session, thread, user, memory, assembly, gateway = setup(
        monkeypatch, history=[inherited], memories=context, versions={inherited_id: 3, direct_id: 2}
    )
    _, answer, error = asyncio.run(
        service.submit_user_message(
            session, conversation=thread, user_id=user, content="Budget?", gateway=gateway
        )
    )
    assert error is None
    references = answer.content_metadata["memory_context"]["references"]
    assert {tuple(reference.items()) for reference in references} == {
        tuple({"id": str(inherited_id), "version": 3}.items()),
        tuple({"id": str(direct_id), "version": 2}.items()),
    }
    assert answer.content_metadata["memory_context"]["direct_reference_count"] == 1
    assert answer.content_metadata["memory_context"]["inherited_reference_count"] == 1
    prompt = gateway.complete.call_args.args[0].messages
    assert sum(direct.content in message.content for message in prompt) == 1
    assert sum(inherited.content in message.content for message in prompt) == 1
    assert "unless the board declines" in str(prompt)


def test_memory_failure_never_calls_provider_and_saves_failed_reply(monkeypatch):
    session, thread, user, memory, context, gateway = setup(monkeypatch)
    memory.current_shared_versions.side_effect = MemoryError(
        "synthetic sensitive diagnostic", status_code=503
    )
    _, answer, error = asyncio.run(
        service.submit_user_message(
            session, conversation=thread, user_id=user, content="Budget?", gateway=gateway
        )
    )
    gateway.complete.assert_not_awaited()
    assert answer.status == "failed" and answer.content == ""
    assert "synthetic sensitive diagnostic" not in error
    session.rollback.assert_awaited_once()


def test_unexpected_failure_is_redacted_and_finalized(monkeypatch):
    session, thread, user, memory, context, gateway = setup(monkeypatch)
    context.assemble_context.side_effect = RuntimeError("synthetic sensitive diagnostic")
    _, answer, error = asyncio.run(
        service.submit_user_message(
            session, conversation=thread, user_id=user, content="Budget?", gateway=gateway
        )
    )
    assert answer.status == "failed" and "synthetic sensitive diagnostic" not in error
    gateway.complete.assert_not_awaited()


def test_cancellation_persists_cancelled_state_and_propagates(monkeypatch):
    session, thread, user, memory, context, gateway = setup(monkeypatch)
    gateway.complete.side_effect = asyncio.CancelledError()
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(
            service.submit_user_message(
                session, conversation=thread, user_id=user, content="Budget?", gateway=gateway
            )
        )
    assert session.add_all.call_args.args[0][1].status == "cancelled"
    assert session.add_all.call_args.args[0][1].content == ""


def test_busy_turn_rejects_new_write_and_expired_turn_is_reconciled(monkeypatch):
    busy = Message(id=uuid4(), content="", status="processing", created_at=datetime.now(UTC))
    session, thread, user, memory, context, gateway = setup(monkeypatch, busy=[busy])
    with pytest.raises(HTTPException) as error:
        asyncio.run(
            service.submit_user_message(
                session, conversation=thread, user_id=user, content="Next", gateway=gateway
            )
        )
    assert error.value.status_code == 409
    session.add_all.assert_not_called()
    busy.created_at -= timedelta(seconds=100)
    asyncio.run(
        service.submit_user_message(
            session, conversation=thread, user_id=user, content="Next", gateway=gateway
        )
    )
    assert busy.status == "failed"


def test_memory_change_during_provider_latency_discards_stale_response(monkeypatch):
    inherited_id = uuid4()
    session, thread, user, memory, context, gateway = setup(
        monkeypatch, history=[grounded_message(inherited_id, 1)]
    )
    memory.current_shared_versions.side_effect = [
        {inherited_id: 1},
        {inherited_id: 1},
        {inherited_id: 2},
    ]
    _, answer, error = asyncio.run(
        service.submit_user_message(
            session, conversation=thread, user_id=user, content="Budget?", gateway=gateway
        )
    )
    gateway.complete.assert_awaited_once()
    assert answer.status == "failed" and answer.content == "" and error is not None


def test_complete_prompt_is_bounded_without_cutting_current_turn(monkeypatch):
    prior = [
        Message(
            id=uuid4(),
            sender_type="assistant",
            content="Old " + "x" * 10000,
            status="completed",
            sequence_number=index,
            content_metadata={"memory_context": {"references": []}},
        )
        for index in range(100)
    ]
    session, thread, user, memory, context, gateway = setup(monkeypatch, history=prior)
    text = "x" * 31500 + " Do not execute external changes."
    asyncio.run(
        service.submit_user_message(
            session, conversation=thread, user_id=user, content=text, gateway=gateway
        )
    )
    prompt = gateway.complete.call_args.args[0].messages
    assert service._prompt_characters(prompt) <= service.MAX_PROMPT_CHARACTERS
    assert prompt[-1].content == text
    assert len(prompt) <= service.MAX_PROMPT_HISTORY_MESSAGES + 1


def test_finalization_is_compare_and_set_so_late_answers_cannot_overwrite(monkeypatch):
    session, thread, user, memory, context, gateway = setup(monkeypatch)
    result = MagicMock()
    result.scalar_one_or_none.return_value = None
    session.execute = AsyncMock(return_value=result)
    with pytest.raises(HTTPException) as error:
        asyncio.run(
            service._finalize_generation(
                session,
                conversation_id=thread.id,
                organization_id=thread.organization_id,
                message_id=uuid4(),
                message_status="completed",
                content="Late",
                metadata={},
            )
        )
    assert error.value.status_code == 409
    statement = session.execute.call_args.args[0]
    assert "messages.status =" in str(statement)
    session.commit.assert_not_awaited()
