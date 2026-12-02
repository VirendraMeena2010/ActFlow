"""Email action-item extraction service.

Analyzes classified emails to identify actionable tasks and commitments.
Deterministic, rule-based extraction that requires no LLM call and no external
service. Can be unit-tested without infrastructure.

Extraction looks for explicit action signals (imperative verbs, deadline
language, assignee patterns) and produces structured action items with
evidence quotes copied verbatim from the email body. All email content is
treated as untrusted evidence; the extracted items are proposals, not
confirmed obligations.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from app.schemas.email import ClassificationResult, EmailContext

# Imperative verbs that suggest an action item.
_ACTION_VERBS = (
    "please",
    "kindly",
    "review",
    "approve",
    "sign",
    "submit",
    "complete",
    "fill out",
    "send",
    "update",
    "respond",
    "confirm",
    "cancel",
    "schedule",
    "book",
    "prepare",
    "finalize",
    "submit",
    "provide",
    "deliver",
    "execute",
    "process",
    "resolve",
    "escalate",
)

# Deadline language that suggests urgency.
_DEADLINE_PATTERNS = (
    r"by\s+[a-z]+\s+\d{1,2}",
    r"before\s+[a-z]+\s+\d{1,2}",
    r"due\s+(?:on\s+)?[a-z]+\s+\d{1,2}",
    r"\bEOD\b",
    r"\bend of day\b",
    r"\bASAP\b",
    r"\bimmediately\b",
    r"\bby end of week\b",
    r"\bby Friday\b",
    r"\bby Monday\b",
    r"\bby tomorrow\b",
    r"\btoday\b",
    r"\b\d{1,2}:\d{2}\s*(?:am|pm)?\b",
)

# Assignee patterns.
_ASSIGNEE_PATTERNS = (
    r"(?:please|kindly)?\s*(?:can you|could you|would you)\s+(\w[\w\s]{0,40})",
    r"(\w[\w\s]{0,40})\s+(?:needs to|should|must|has to)\s+",
    r"@(\w+)",
)


@dataclass(frozen=True)
class ExtractedActionItem:
    """A single action item extracted from an email."""

    title: str
    description: str
    evidence_quote: str
    suggested_kind: str  # "task" or "commitment"
    suggested_priority: str  # "low", "medium", "high", "urgent"
    suggested_due_at: datetime | None
    confidence: float
    requires_owner: bool
    reason: str


def _find_sentence_containing(text: str, phrase: str) -> str | None:
    """Return the sentence containing the given phrase, if any."""
    if not phrase or not text:
        return None
    # Split into sentences on sentence-ending punctuation followed by space.
    sentences = re.split(r"(?<=[.!?])\s+", text)
    lowered_phrase = phrase.lower()
    for sentence in sentences:
        if lowered_phrase in sentence.lower():
            return sentence.strip()
    return None


def _extract_deadline(text: str) -> datetime | None:
    """Extract a deadline from text, returning a timezone-aware datetime."""
    if not text:
        return None
    now = datetime.now(UTC)
    lowered = text.lower()
    for pattern in _DEADLINE_PATTERNS:
        match = re.search(pattern, lowered)
        if match:
            matched = match.group(0).lower()
            # Simple heuristic: "today", "by friday", "by tomorrow", etc.
            if "today" in matched:
                return now.replace(hour=17, minute=0, second=0, microsecond=0)
            if "tomorrow" in matched:
                return (now + timedelta(days=1)).replace(hour=17, minute=0, second=0, microsecond=0)
            if "eod" in matched or "end of day" in matched:
                return now.replace(hour=17, minute=0, second=0, microsecond=0)
            if "asap" in matched or "immediately" in matched:
                return now
            if "friday" in matched:
                days_ahead = (4 - now.weekday()) % 7 or 7
                return (now + timedelta(days=days_ahead)).replace(
                    hour=17, minute=0, second=0, microsecond=0
                )
            if "monday" in matched:
                days_ahead = (0 - now.weekday()) % 7 or 7
                return (now + timedelta(days=days_ahead)).replace(
                    hour=17, minute=0, second=0, microsecond=0
                )
            # Time pattern like "3:00pm" or "15:00"
            time_match = re.search(r"(\d{1,2}):(\d{2})\s*(am|pm)?", matched)
            if time_match:
                hour = int(time_match.group(1))
                minute = int(time_match.group(2))
                meridiem = time_match.group(3)
                if meridiem == "pm" and hour != 12:
                    hour += 12
                if meridiem == "am" and hour == 12:
                    hour = 0
                return now.replace(hour=hour, minute=minute, second=0, microsecond=0)
            break
    return None


def _extract_owner(text: str) -> str | None:
    """Extract a suggested owner from text."""
    if not text:
        return None
    for pattern in _ASSIGNEE_PATTERNS:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            owner = match.group(1).strip()
            if owner and len(owner) <= 60:
                return owner
    return None


def _classify_kind(text: str) -> str:
    """Classify whether this is a task (action to do) or commitment (promise)."""
    lowered = text.lower()
    # Commitment language: promises, obligations the sender is taking on.
    commitment_indicators = (
        "i will",
        "i'll",
        "we will",
        "we'll",
        "promise",
        "commit",
        "committed to",
        "obligated to",
        "agree to",
        "undertake to",
    )
    if any(indicator in lowered for indicator in commitment_indicators):
        return "commitment"
    return "task"


def _calculate_confidence(
    text: str,
    has_action_verb: bool,
    has_deadline: bool,
    has_owner: bool,
    sentence_length: int,
) -> float:
    """Calculate a confidence score for the extracted action item."""
    score = 0.2  # Base score
    if has_action_verb:
        score += 0.3
    if has_deadline:
        score += 0.25
    if has_owner:
        score += 0.15
    if sentence_length < 200:
        score += 0.1
    return min(score, 1.0)


def extract_action_items(
    email: EmailContext,
    classification: ClassificationResult | None = None,
) -> list[ExtractedActionItem]:
    """Extract actionable items from an email.

    Deterministic rule-based extraction. No LLM call, no external service.
    Returns a list of proposed action items with evidence quotes and confidence
    scores. The caller decides whether to convert these into work records.

    Only extracts from emails that have action-oriented content. Emails
    classified as informational with no action language will typically yield
    empty results.
    """
    if not email.body_text and not email.body_preview and not email.snippet:
        return []

    combined = " ".join(
        part for part in (email.body_text, email.body_preview, email.snippet) if part
    )
    if not combined.strip():
        return []

    items: list[ExtractedActionItem] = []
    lowered = combined.lower()

    # Only extract if there's action-oriented language.
    has_action_verb = any(
        re.search(r"\b" + re.escape(verb) + r"\b", lowered) for verb in _ACTION_VERBS
    )
    has_deadline = bool(re.search("|".join(_DEADLINE_PATTERNS), lowered))
    if not has_action_verb and not has_deadline:
        return []

    # Split into candidate sentences.
    sentences = re.split(r"(?<=[.!?])\s+", combined)
    for sentence in sentences:
        sentence = sentence.strip()
        if len(sentence) < 10:
            continue

        sentence_lowered = sentence.lower()
        sentence_has_action = any(
            re.search(r"\b" + re.escape(verb) + r"\b", sentence_lowered) for verb in _ACTION_VERBS
        )
        sentence_has_deadline = bool(re.search("|".join(_DEADLINE_PATTERNS), sentence_lowered))

        if not sentence_has_action and not sentence_has_deadline:
            continue

        owner = _extract_owner(sentence)
        deadline = _extract_deadline(sentence)
        kind = _classify_kind(sentence)

        # Determine priority based on deadline urgency and language.
        priority = "medium"
        if deadline and deadline <= datetime.now(UTC) + timedelta(days=1):
            priority = "urgent"
        elif any(
            word in sentence_lowered for word in ("urgent", "asap", "immediately", "critical")
        ):
            priority = "high"
        elif sentence_has_deadline:
            priority = "high"

        confidence = _calculate_confidence(
            sentence, sentence_has_action, sentence_has_deadline, owner is not None, len(sentence)
        )

        # Build a concise title from the sentence.
        title = sentence[:80]
        if len(sentence) > 80:
            title = title.rsplit(" ", 1)[0] + "..."

        requires_owner = kind == "task" and owner is None

        items.append(
            ExtractedActionItem(
                title=title,
                description=sentence,
                evidence_quote=sentence,
                suggested_kind=kind,
                suggested_priority=priority,
                suggested_due_at=deadline,
                confidence=confidence,
                requires_owner=requires_owner,
                reason=(
                    f"Action-oriented language detected in email '{email.subject}'. "
                    f"Kind: {kind}, priority: {priority}."
                ),
            )
        )

    return items


def extract_from_classified_email(
    email: EmailContext,
    classification: ClassificationResult,
) -> list[ExtractedActionItem]:
    """Extract action items from a classified email.

    Only extracts when the classification indicates action is required
    (awaiting_founders_action or awaiting_external_action). Informational
    emails yield no action items unless they contain explicit action language.
    """
    if classification.requires_action:
        return extract_action_items(email, classification)

    # Even informational emails might contain action language; extract anyway
    # but with lower confidence.
    items = extract_action_items(email, classification)
    for item in items:
        # Reduce confidence for informational-classified emails.
        object.__setattr__(item, "confidence", min(item.confidence, 0.5))
    return items


__all__ = [
    "ExtractedActionItem",
    "extract_action_items",
    "extract_from_classified_email",
]
