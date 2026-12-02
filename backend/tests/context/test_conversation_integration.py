"""Unit tests for context message building and conversation integration."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from app.context.types import (
    AssembledContext,
    ContextItem,
    ContextItemType,
    ContextSource,
    SourceResult,
)
from app.db.models.conversation import Conversation
from app.services.conversation import _build_context_message, _history_to_llm_messages


def _make_item(
    source: ContextSource,
    title: str,
    content: str,
    item_type: ContextItemType = ContextItemType.TASK,
    status: str | None = "pending",
    updated_at: datetime | None = None,
) -> ContextItem:
    return ContextItem(
        source=source,
        item_type=item_type,
        id=str(uuid4()),
        title=title,
        content=content,
        relevance_score=0.8,
        updated_at=updated_at,
        status=status,
        metadata={},
    )


def test_build_context_message_groups_by_source() -> None:
    items = [
        _make_item(ContextSource.TASKS, "Review budget", "Budget review task"),
        _make_item(ContextSource.COMMITMENTS, "Sign contract", "Vendor contract"),
        _make_item(ContextSource.PERSISTENT_MEMORY, "Founder preference", "Prefers async meetings"),
    ]
    assembled = AssembledContext(
        conversation_id=str(uuid4()),
        user_id=str(uuid4()),
        workspace_id=str(uuid4()),
        organization_id=str(uuid4()),
        items=tuple(items),
        source_results=tuple(),
        total_characters=200,
        item_count=3,
        failed_sources=tuple(),
        assembled_at=datetime.now(UTC),
    )
    message = _build_context_message(assembled)
    assert "Relevant context" in message
    assert '"source": "tasks"' in message
    assert '"source": "commitments"' in message
    assert "persistent_memory" not in message
    assert "Review budget" in message
    assert "Sign contract" in message
    assert "Founder preference" not in message


def test_build_context_message_empty_items_returns_empty() -> None:
    assembled = AssembledContext(
        conversation_id=str(uuid4()),
        user_id=str(uuid4()),
        workspace_id=str(uuid4()),
        organization_id=str(uuid4()),
        items=tuple(),
        source_results=tuple(),
        total_characters=0,
        item_count=0,
        failed_sources=tuple(),
        assembled_at=datetime.now(UTC),
    )
    message = _build_context_message(assembled)
    assert message == ""


def test_build_context_message_reports_failed_sources() -> None:
    items = [
        _make_item(ContextSource.TASKS, "Review budget", "Budget review task"),
    ]
    assembled = AssembledContext(
        conversation_id=str(uuid4()),
        user_id=str(uuid4()),
        workspace_id=str(uuid4()),
        organization_id=str(uuid4()),
        items=tuple(items),
        source_results=tuple(),
        total_characters=50,
        item_count=1,
        failed_sources=(ContextSource.GMAIL, ContextSource.CALENDAR),
        assembled_at=datetime.now(UTC),
    )
    message = _build_context_message(assembled)
    assert "gmail" in message
    assert "calendar" in message
    assert "context retrieval failed" in message


def test_history_to_llm_messages_includes_context_message() -> None:
    conversation = Conversation(
        conversation_type="general",
        workspace_id=uuid4(),
        organization_id=uuid4(),
        created_by=uuid4(),
        status="active",
    )
    context_message = "Relevant context:\n[tasks]\n- Review budget: Budget review task"
    messages = _history_to_llm_messages(
        conversation,
        [],
        memory_context=None,
        context_message=context_message,
    )
    assert len(messages) == 2
    assert messages[0].role == "system"
    assert messages[1].role == "user"
    assert "Review budget" in messages[1].content
    assert "Budget review task" in messages[1].content


def test_history_to_llm_messages_without_context_omits_user_message() -> None:
    conversation = Conversation(
        conversation_type="general",
        workspace_id=uuid4(),
        organization_id=uuid4(),
        created_by=uuid4(),
        status="active",
    )
    messages = _history_to_llm_messages(
        conversation,
        [],
        memory_context=None,
        context_message=None,
    )
    assert len(messages) == 1
    assert messages[0].role == "system"


def test_assembled_context_source_summary() -> None:
    success = SourceResult(
        source=ContextSource.TASKS,
        items=[_make_item(ContextSource.TASKS, "T1", "content1")],
        succeeded=True,
        latency_ms=10.0,
    )
    failure = SourceResult(
        source=ContextSource.GMAIL,
        items=[],
        succeeded=False,
        error="API error",
        latency_ms=5.0,
    )
    assembled = AssembledContext(
        conversation_id=str(uuid4()),
        user_id=str(uuid4()),
        workspace_id=str(uuid4()),
        organization_id=str(uuid4()),
        items=tuple(),
        source_results=(success, failure),
        total_characters=0,
        item_count=0,
        failed_sources=(ContextSource.GMAIL,),
        assembled_at=datetime.now(UTC),
    )
    summary = assembled.source_summary
    assert summary["tasks"]["succeeded"] is True  # type: ignore[index]
    assert summary["tasks"]["item_count"] == 1  # type: ignore[index]
    assert summary["gmail"]["succeeded"] is False  # type: ignore[index]
    assert summary["gmail"]["error"] == "API error"  # type: ignore[index]
    assert assembled.succeeded_sources == (ContextSource.TASKS,)


def test_context_items_have_fingerprints_for_dedup() -> None:
    """Every ContextItem must carry a content fingerprint for dedup."""
    item = ContextItem(
        source=ContextSource.TASKS,
        item_type=ContextItemType.TASK,
        id="t1",
        title="Review budget",
        content="Budget approval needed by Friday.",
        relevance_score=0.8,
        updated_at=None,
        status="pending",
    )
    assert item.content_fingerprint != ""
    # Same normalized content → same fingerprint
    item2 = ContextItem(
        source=ContextSource.COMMITMENTS,
        item_type=ContextItemType.COMMITMENT,
        id="c1",
        title="Commitment",
        content="  Budget approval needed by Friday.  ",
        relevance_score=0.9,
        updated_at=None,
        status="pending",
    )
    assert item.content_fingerprint == item2.content_fingerprint


def test_context_message_preserves_complete_qualifiers_and_bounds_whole_records() -> None:
    long_content = "x" * 2000 + " unless the board rejects the proposal."
    items = [
        _make_item(ContextSource.TASKS, "Long task", long_content),
    ]
    assembled = AssembledContext(
        conversation_id=str(uuid4()),
        user_id=str(uuid4()),
        workspace_id=str(uuid4()),
        organization_id=str(uuid4()),
        items=tuple(items),
        source_results=tuple(),
        total_characters=len(long_content),
        item_count=1,
        failed_sources=tuple(),
        assembled_at=datetime.now(UTC),
    )
    message = _build_context_message(assembled)
    assert long_content in message
    assert len(message) <= 8000
    oversized = _make_item(ContextSource.TASKS, "Too large", "x" * 8001)
    from dataclasses import replace

    assert "Too large" not in _build_context_message(replace(assembled, items=(oversized,)))


def test_source_failure_isolation_preserves_other_sources() -> None:
    """One failed source must not prevent other sources from contributing."""
    success = SourceResult(
        source=ContextSource.TASKS,
        items=[_make_item(ContextSource.TASKS, "Review budget", "Budget task")],
        succeeded=True,
        latency_ms=10.0,
    )
    failure = SourceResult(
        source=ContextSource.GMAIL,
        items=[],
        succeeded=False,
        error="Gmail API unavailable",
        latency_ms=5.0,
    )
    assembled = AssembledContext(
        conversation_id=str(uuid4()),
        user_id=str(uuid4()),
        workspace_id=str(uuid4()),
        organization_id=str(uuid4()),
        items=tuple(success.items),
        source_results=(success, failure),
        total_characters=50,
        item_count=1,
        failed_sources=(ContextSource.GMAIL,),
        assembled_at=datetime.now(UTC),
    )
    assert ContextSource.GMAIL in assembled.failed_sources
    assert assembled.succeeded_sources == (ContextSource.TASKS,)
    assert assembled.item_count == 1
    assert "Review budget" in assembled.items[0].title
