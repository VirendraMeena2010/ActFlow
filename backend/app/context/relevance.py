from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta

from app.context.types import ContextItem, ContextSource, render_context_item


def compute_content_fingerprint(content: str) -> str:
    """Compute a SHA-256 fingerprint of normalized content for deduplication.

    Normalization collapses whitespace and lowercases, so near-identical
    content from different sources maps to the same fingerprint.
    """
    normalized = " ".join(content.casefold().split())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def deduplicate_context_items(
    items: list[ContextItem],
) -> list[ContextItem]:
    """Remove duplicate context items by content fingerprint.

    When multiple items share the same content fingerprint, the item with
    the highest relevance score is kept. Ties are broken by source priority
    (tasks and commitments first, then memory, then history, then Gmail,
    then calendar) and finally by item id for determinism.

    Returns a new list; the input is not modified.
    """
    source_priority = {
        ContextSource.TASKS: 0,
        ContextSource.COMMITMENTS: 0,
        ContextSource.PERSISTENT_MEMORY: 1,
        ContextSource.CONVERSATION_HISTORY: 2,
        ContextSource.GMAIL: 3,
        ContextSource.CALENDAR: 4,
    }

    best_by_fingerprint: dict[str, ContextItem] = {}
    for item in items:
        fp = item.content_fingerprint or compute_content_fingerprint(item.content)
        existing = best_by_fingerprint.get(fp)
        if existing is None:
            best_by_fingerprint[fp] = item
            continue
        existing_score = existing.relevance_score
        new_score = item.relevance_score
        existing_prio = source_priority.get(existing.source, 99)
        new_prio = source_priority.get(item.source, 99)
        if (
            new_score > existing_score
            or (new_score == existing_score and new_prio < existing_prio)
            or (new_score == existing_score and new_prio == existing_prio and item.id < existing.id)
        ):
            best_by_fingerprint[fp] = item

    result = list(best_by_fingerprint.values())
    result.sort(
        key=lambda it: (
            -it.relevance_score,
            source_priority.get(it.source, 99),
            it.id,
        )
    )
    return result


def _tokenize(text: str) -> set[str]:
    """Normalize and tokenize text into a set of lowercase word tokens."""
    normalized = re.sub(r"[^a-z0-9\s]", " ", text.casefold())
    return {t for t in normalized.split() if len(t) >= 2}


def _jaccard_similarity(query_tokens: set[str], text_tokens: set[str]) -> float:
    """Compute Jaccard similarity between query and text token sets."""
    if not query_tokens or not text_tokens:
        return 0.0
    intersection = len(query_tokens & text_tokens)
    union = len(query_tokens | text_tokens)
    if union == 0:
        return 0.0
    return intersection / union


def _recency_score(
    updated_at: datetime | None,
    now: datetime,
    half_life_days: float = 30.0,
) -> float:
    """Score recency on a 0-1 scale using exponential decay.

    Items updated within the last half_life_days score near 1.0;
    older items decay toward 0.
    """
    if updated_at is None:
        return 0.0
    if updated_at.tzinfo is None:
        updated_at = updated_at.replace(tzinfo=UTC)
    age_seconds = (now - updated_at).total_seconds()
    if age_seconds < 0:
        return 1.0
    half_life_seconds = half_life_days * 24 * 3600
    return math.exp(-age_seconds / half_life_seconds)


def _status_importance(status: str | None) -> float:
    """Score the importance/business relevance of a task or commitment status.

    Open/in-progress work is more relevant than terminal states.
    """
    if status is None:
        return 0.5
    active_statuses = {"pending", "in_progress"}
    return 1.0 if status in active_statuses else 0.2


def _priority_importance(priority: str | None) -> float:
    """Score priority importance on a 0-1 scale."""
    if priority is None:
        return 0.5
    weights = {
        "urgent": 1.0,
        "high": 0.8,
        "medium": 0.5,
        "low": 0.2,
    }
    return weights.get(str(priority).lower(), 0.5)


def compute_item_relevance(
    *,
    item: ContextItem,
    query_tokens: set[str],
    now: datetime,
    content_weight: float = 0.5,
    recency_weight: float = 0.2,
    importance_weight: float = 0.2,
    status_weight: float = 0.1,
) -> float:
    """Compute a composite relevance score (0-1) for a context item.

    Factors:
    - Semantic overlap between query and item content/title
    - Recency (newer items score higher)
    - Importance (priority for work, active status)
    - Status (open/in-progress items score higher)
    """
    text = f"{item.title} {item.content}"
    text_tokens = _tokenize(text)
    semantic = _jaccard_similarity(query_tokens, text_tokens)
    recency = _recency_score(item.updated_at, now)
    priority_raw = item.metadata.get("priority") if item.metadata else None
    importance = _priority_importance(str(priority_raw) if priority_raw is not None else None)
    status_score = _status_importance(item.status)
    score = (
        content_weight * semantic
        + recency_weight * recency
        + importance_weight * importance
        + status_weight * status_score
    )
    return max(0.0, min(1.0, score))


def filter_and_rank_items(
    *,
    items: list[ContextItem],
    query_tokens: set[str],
    now: datetime,
    min_score: float = 0.0,
    max_items: int = 5,
) -> list[ContextItem]:
    """Score, filter by minimum relevance, and rank items descending by score.

    Returns at most ``max_items`` items with score >= ``min_score``.
    """
    scored = [
        (item, compute_item_relevance(item=item, query_tokens=query_tokens, now=now))
        for item in items
    ]
    qualifying = [(item, score) for item, score in scored if score >= min_score]
    qualifying.sort(key=lambda pair: (-pair[1], pair[0].id))
    return [item for item, _score in qualifying[:max_items]]


def select_sources(
    *,
    available_sources: Iterable[ContextSource],
    enable_gmail: bool = False,
    enable_calendar: bool = False,
) -> list[ContextSource]:
    """Select which context sources to query.

    Gmail and Calendar are only included when explicitly enabled
    (i.e. the Google integration is connected and data is available).
    All other sources are always included.
    """
    selected: list[ContextSource] = []
    for source in available_sources:
        if source == ContextSource.GMAIL and not enable_gmail:
            continue
        if source == ContextSource.CALENDAR and not enable_calendar:
            continue
        selected.append(source)
    return selected


def merge_context_items(
    *,
    source_results: list[ContextItem],
    max_total_characters: int,
    max_items: int | None = None,
) -> tuple[list[ContextItem], int]:
    """Merge ranked context items into a bounded list.

    Oversized records are omitted whole, including the first record. Cutting a
    fact can remove a negation or qualification and change its meaning.
    """
    selected: list[ContextItem] = []
    total_characters = 0
    for item in source_results:
        item_chars = len(render_context_item(item)) + 1
        if max_items is not None and len(selected) >= max_items:
            break
        if total_characters + item_chars > max_total_characters:
            continue
        selected.append(item)
        total_characters += item_chars
    return selected, total_characters


def is_stale(
    updated_at: datetime | None,
    now: datetime,
    max_age_days: int = 90,
) -> bool:
    """Return True if an item is considered stale (older than max_age_days)."""
    if updated_at is None:
        return True
    if updated_at.tzinfo is None:
        updated_at = updated_at.replace(tzinfo=UTC)
    return (now - updated_at) > timedelta(days=max_age_days)


def extract_query_tokens(query: str) -> set[str]:
    """Extract search tokens from a user query for relevance scoring."""
    return _tokenize(query)
