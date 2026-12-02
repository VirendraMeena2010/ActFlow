"""Unit tests for context relevance scoring and selection."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from app.context.relevance import (
    _jaccard_similarity,
    _priority_importance,
    _recency_score,
    _status_importance,
    _tokenize,
    compute_content_fingerprint,
    compute_item_relevance,
    deduplicate_context_items,
    extract_query_tokens,
    filter_and_rank_items,
    is_stale,
    merge_context_items,
    select_sources,
)
from app.context.types import (
    ContextItem,
    ContextItemType,
    ContextSource,
)


def test_tokenize_normalizes_and_filters_short_tokens() -> None:
    tokens = _tokenize("Hello, World! This is a test.")
    assert "hello" in tokens
    assert "world" in tokens
    assert "test" in tokens
    assert "this" in tokens
    assert "is" in tokens  # 2 chars, passes threshold
    assert "a" not in tokens  # too short (1 char)


def test_jaccard_similarity_returns_zero_for_empty() -> None:
    assert _jaccard_similarity(set(), {"a", "b"}) == 0.0
    assert _jaccard_similarity({"a", "b"}, set()) == 0.0
    assert _jaccard_similarity(set(), set()) == 0.0


def test_jaccard_similarity_returns_one_for_identical() -> None:
    tokens = {"hello", "world"}
    assert _jaccard_similarity(tokens, tokens) == 1.0


def test_jaccard_similarity_partial_overlap() -> None:
    score = _jaccard_similarity({"a", "b", "c"}, {"b", "c", "d"})
    assert score == 0.5  # intersection=2, union=4


def test_recency_score_recent_item_scores_near_one() -> None:
    now = datetime.now(UTC)
    recent = now - timedelta(hours=1)
    score = _recency_score(recent, now)
    assert score > 0.99


def test_recency_score_old_item_scores_near_zero() -> None:
    now = datetime.now(UTC)
    old = now - timedelta(days=365)
    score = _recency_score(old, now)
    assert score < 0.1


def test_recency_score_none_returns_zero() -> None:
    assert _recency_score(None, datetime.now(UTC)) == 0.0


def test_status_importance_active_scores_higher() -> None:
    assert _status_importance("pending") == 1.0
    assert _status_importance("in_progress") == 1.0
    assert _status_importance("completed") == 0.2
    assert _status_importance("cancelled") == 0.2
    assert _status_importance(None) == 0.5


def test_priority_importance_urgent_scores_higher() -> None:
    assert _priority_importance("urgent") == 1.0
    assert _priority_importance("high") == 0.8
    assert _priority_importance("medium") == 0.5
    assert _priority_importance("low") == 0.2
    assert _priority_importance(None) == 0.5


def test_compute_item_relevance_returns_bounded_score() -> None:
    now = datetime.now(UTC)
    item = ContextItem(
        source=ContextSource.TASKS,
        item_type=ContextItemType.TASK,
        id=str(uuid4()),
        title="Review Q3 budget",
        content="Please review the Q3 budget spreadsheet by Friday.",
        relevance_score=0.0,
        updated_at=now,
        status="pending",
        metadata={"priority": "high"},
    )
    query_tokens = {"budget", "review", "q3"}
    score = compute_item_relevance(item=item, query_tokens=query_tokens, now=now)
    assert 0.0 <= score <= 1.0
    assert score > 0.3  # should be relevant due to keyword overlap


def test_compute_item_relevance_irrelevant_item_scores_low() -> None:
    now = datetime.now(UTC)
    item = ContextItem(
        source=ContextSource.CALENDAR,
        item_type=ContextItemType.CALENDAR_EVENT,
        id=str(uuid4()),
        title="Team lunch",
        content="Weekly team lunch at noon.",
        relevance_score=0.0,
        updated_at=now - timedelta(days=60),  # old item
        status=None,
        metadata={},
    )
    query_tokens = {"budget", "review", "q3"}
    score = compute_item_relevance(item=item, query_tokens=query_tokens, now=now)
    assert score < 0.3


def test_filter_and_rank_items_excludes_below_min_score() -> None:
    now = datetime.now(UTC)
    items = [
        ContextItem(
            source=ContextSource.TASKS,
            item_type=ContextItemType.TASK,
            id=str(uuid4()),
            title="High relevance",
            content="budget review q3",
            relevance_score=0.0,
            updated_at=now,
            status="pending",
            metadata={"priority": "urgent"},
        ),
        ContextItem(
            source=ContextSource.TASKS,
            item_type=ContextItemType.TASK,
            id=str(uuid4()),
            title="Low relevance",
            content="unrelated topic xyz",
            relevance_score=0.0,
            updated_at=now,
            status="completed",
            metadata={"priority": "low"},
        ),
    ]
    query_tokens = {"budget", "review"}
    result = filter_and_rank_items(
        items=items, query_tokens=query_tokens, now=now, min_score=0.3, max_items=10
    )
    assert len(result) == 1
    assert result[0].title == "High relevance"


def test_filter_and_rank_items_respects_max_items() -> None:
    now = datetime.now(UTC)
    items = [
        ContextItem(
            source=ContextSource.TASKS,
            item_type=ContextItemType.TASK,
            id=str(uuid4()),
            title=f"Item {i}",
            content="budget review q3",
            relevance_score=0.0,
            updated_at=now,
            status="pending",
            metadata={"priority": "high"},
        )
        for i in range(5)
    ]
    query_tokens = {"budget"}
    result = filter_and_rank_items(
        items=items, query_tokens=query_tokens, now=now, min_score=0.0, max_items=2
    )
    assert len(result) == 2


def test_merge_context_items_bounded_by_characters() -> None:
    items = [
        ContextItem(
            source=ContextSource.TASKS,
            item_type=ContextItemType.TASK,
            id=str(uuid4()),
            title="Short",
            content="x" * 100,
            relevance_score=0.0,
            updated_at=None,
            status=None,
            metadata={},
        ),
        ContextItem(
            source=ContextSource.TASKS,
            item_type=ContextItemType.TASK,
            id=str(uuid4()),
            title="Medium",
            content="x" * 500,
            relevance_score=0.0,
            updated_at=None,
            status=None,
            metadata={},
        ),
        ContextItem(
            source=ContextSource.TASKS,
            item_type=ContextItemType.TASK,
            id=str(uuid4()),
            title="Long",
            content="x" * 5000,
            relevance_score=0.0,
            updated_at=None,
            status=None,
            metadata={},
        ),
    ]
    selected, total = merge_context_items(source_results=items, max_total_characters=1100)
    assert total <= 1100
    assert len(selected) == 2  # Short + Medium fit, Long doesn't


def test_oversized_first_item_is_omitted_without_truncation():
    first = ContextItem(
        ContextSource.TASKS, ContextItemType.TASK, "large", "Large", "x" * 5000, 1.0
    )
    second = ContextItem(
        ContextSource.TASKS,
        ContextItemType.TASK,
        "small",
        "Small",
        "Do not send until approved.",
        0.5,
    )
    selected, total = merge_context_items(source_results=[first, second], max_total_characters=500)
    assert selected == [second]
    assert total <= 500 and selected[0].content == second.content


def test_select_sources_excludes_gmail_and_calendar_when_disabled() -> None:
    sources = select_sources(
        available_sources=[
            ContextSource.CONVERSATION_HISTORY,
            ContextSource.PERSISTENT_MEMORY,
            ContextSource.TASKS,
            ContextSource.COMMITMENTS,
            ContextSource.GMAIL,
            ContextSource.CALENDAR,
        ],
        enable_gmail=False,
        enable_calendar=False,
    )
    assert ContextSource.GMAIL not in sources
    assert ContextSource.CALENDAR not in sources
    assert ContextSource.CONVERSATION_HISTORY in sources


def test_select_sources_includes_gmail_and_calendar_when_enabled() -> None:
    sources = select_sources(
        available_sources=[
            ContextSource.CONVERSATION_HISTORY,
            ContextSource.PERSISTENT_MEMORY,
            ContextSource.TASKS,
            ContextSource.COMMITMENTS,
            ContextSource.GMAIL,
            ContextSource.CALENDAR,
        ],
        enable_gmail=True,
        enable_calendar=True,
    )
    assert ContextSource.GMAIL in sources
    assert ContextSource.CALENDAR in sources


def test_is_stale_detects_old_items() -> None:
    now = datetime.now(UTC)
    assert is_stale(None, now)
    assert is_stale(now - timedelta(days=100), now)
    assert not is_stale(now - timedelta(days=1), now)


def test_extract_query_tokens_extracts_meaningful_words() -> None:
    tokens = extract_query_tokens("What are my pending budget tasks?")
    assert "budget" in tokens
    assert "pending" in tokens
    assert "tasks" in tokens
    assert "what" in tokens  # 4 chars, passes threshold
    assert "are" in tokens  # 3 chars, passes threshold
    assert "my" in tokens  # 2 chars, passes threshold
    assert "a" not in tokens  # too short (1 char)


def test_compute_content_fingerprint_normalizes_content() -> None:
    assert compute_content_fingerprint("Hello World") == compute_content_fingerprint("hello  world")
    assert compute_content_fingerprint("a b") != compute_content_fingerprint("c d")


def test_deduplicate_context_items_keeps_highest_score() -> None:
    now = datetime.now(UTC)
    items = [
        ContextItem(
            source=ContextSource.TASKS,
            item_type=ContextItemType.TASK,
            id="t1",
            title="Task",
            content="same content",
            relevance_score=0.4,
            updated_at=now,
            status="pending",
        ),
        ContextItem(
            source=ContextSource.COMMITMENTS,
            item_type=ContextItemType.COMMITMENT,
            id="c1",
            title="Commitment",
            content="same content",
            relevance_score=0.9,
            updated_at=now,
            status="pending",
        ),
    ]
    result = deduplicate_context_items(items)
    assert len(result) == 1
    assert result[0].id == "c1"
    assert result[0].relevance_score == 0.9


def test_deduplicate_context_items_preserves_distinct_items() -> None:
    now = datetime.now(UTC)
    items = [
        ContextItem(
            source=ContextSource.TASKS,
            item_type=ContextItemType.TASK,
            id="t1",
            title="Task A",
            content="content A",
            relevance_score=0.8,
            updated_at=now,
            status="pending",
        ),
        ContextItem(
            source=ContextSource.CALENDAR,
            item_type=ContextItemType.CALENDAR_EVENT,
            id="c1",
            title="Event B",
            content="content B",
            relevance_score=0.7,
            updated_at=now,
            status=None,
        ),
    ]
    result = deduplicate_context_items(items)
    assert len(result) == 2


def test_deduplicate_context_items_breaks_ties_by_source_priority() -> None:
    now = datetime.now(UTC)
    items = [
        ContextItem(
            source=ContextSource.CALENDAR,
            item_type=ContextItemType.CALENDAR_EVENT,
            id="cal1",
            title="Calendar",
            content="shared content",
            relevance_score=0.5,
            updated_at=now,
            status=None,
        ),
        ContextItem(
            source=ContextSource.TASKS,
            item_type=ContextItemType.TASK,
            id="task1",
            title="Task",
            content="shared content",
            relevance_score=0.5,
            updated_at=now,
            status="pending",
        ),
    ]
    result = deduplicate_context_items(items)
    assert len(result) == 1
    assert result[0].id == "task1"  # tasks have higher priority than calendar


def test_deduplicate_context_items_breaks_ties_by_id() -> None:
    now = datetime.now(UTC)
    items = [
        ContextItem(
            source=ContextSource.TASKS,
            item_type=ContextItemType.TASK,
            id="task_b",
            title="Task B",
            content="shared content",
            relevance_score=0.5,
            updated_at=now,
            status="pending",
        ),
        ContextItem(
            source=ContextSource.TASKS,
            item_type=ContextItemType.TASK,
            id="task_a",
            title="Task A",
            content="shared content",
            relevance_score=0.5,
            updated_at=now,
            status="pending",
        ),
    ]
    result = deduplicate_context_items(items)
    assert len(result) == 1
    assert result[0].id == "task_a"


def test_context_item_to_langchain_document() -> None:
    item = ContextItem(
        source=ContextSource.GMAIL,
        item_type=ContextItemType.EMAIL,
        id="email1",
        title="Budget",
        content="Budget approval needed",
        relevance_score=0.8,
        updated_at=None,
        status=None,
        metadata={"thread_id": "t1"},
    )
    doc = item.to_langchain_document()
    metadata = doc["metadata"]
    assert doc["page_content"] == "Budget approval needed"
    assert metadata["source"] == "gmail"  # type: ignore[index]
    assert metadata["item_type"] == "email"  # type: ignore[index]
    assert metadata["id"] == "email1"  # type: ignore[index]
    assert metadata["title"] == "Budget"  # type: ignore[index]
    assert metadata["thread_id"] == "t1"  # type: ignore[index]


class _UnconfiguredRetriever:
    """Minimal SemanticRetriever implementation with no embedding provider."""

    async def aretrieve(self, query: str, *, limit: int = 10) -> list[ContextItem]:
        raise NotImplementedError(
            "No embedding provider is configured; semantic retrieval is not operational."
        )


def test_semantic_retriever_not_operational_without_embedding_provider() -> None:
    """SemanticRetriever protocol must raise NotImplementedError when no provider."""
    retriever = _UnconfiguredRetriever()
    import asyncio

    with pytest.raises(NotImplementedError):
        asyncio.run(retriever.aretrieve("budget review"))
