"""Email classification service.

Classifies incoming emails into ActFlow's three email categories:

* ``awaiting_founders_action`` — the founder must take action.
* ``awaiting_external_action`` — an external party must take action.
* ``informational`` — no action required, for reference only.

Classification is rule-based with keyword and pattern matching. It is
deterministic, requires no LLM call, and can be unit-tested without external
services. The classification supplements (does not replace) Gmail's own
category labels; it is applied after retrieval as an ActFlow-specific layer.
"""

from __future__ import annotations

import re

from app.schemas.email import (
    ClassificationResult,
    EmailClassificationRequest,
    EmailContext,
)

# Keywords that suggest the founder must take an action.
_FOUNDER_ACTION_KEYWORDS = [
    "please review",
    "please approve",
    "please sign",
    "action required",
    "your approval",
    "decision needed",
    "please confirm",
    "rsvp",
    "please respond",
    "response needed",
    "feedback needed",
    "input needed",
    "thoughts on",
    "please let me know",
]

# Keywords that suggest an external party must take action.
_EXTERNAL_ACTION_KEYWORDS = [
    "please complete",
    "please fill out",
    "please submit",
    "please provide",
    "action item for you",
    "your task",
    "assigned to you",
    "please update",
    "please send",
    "deadline",
    "due",
    "by ",
    "before ",
    "please execute",
    "please finalize",
]

# Keywords that suggest informational content.
_INFORMATIONAL_KEYWORDS = [
    "fyi",
    "for your information",
    "newsletter",
    "update",
    "announcement",
    "release notes",
    "digest",
    "summary",
    "report",
    "minutes",
    "recap",
    "shared with you",
]

# Sender patterns that suggest founder action (founder's own domain or direct reports).
_FOUNDER_ACTION_SENDER_PATTERNS = [
    r"@actflow\.(ai|io|com|dev)$",
    r"ceo@",
    r"founder@",
    r"exec@",
]

# Sender patterns that suggest external action (vendors, clients, partners).
_EXTERNAL_ACTION_SENDER_PATTERNS = [
    r"@gmail\.com$",
    r"@yahoo\.com$",
    r"@outlook\.com$",
    r"vendor@",
    r"client@",
    r"customer@",
    r"partner@",
    r"support@",
    r"sales@",
    r"billing@",
    r"invoice@",
]


def _contains_any(text: str, keywords: list[str]) -> bool:
    lowered = text.lower()
    return any(kw in lowered for kw in keywords)


def _matches_any(email: str, patterns: list[str]) -> bool:
    lowered = email.lower()
    return any(re.search(pat, lowered) for pat in patterns)


def classify_email(email: EmailContext) -> ClassificationResult:
    """Classify an email into one of ActFlow's three email categories.

    The classification is deterministic and rule-based:

    1. If the email contains explicit founder-action language (review, approve,
       confirm, feedback, decision needed), it is classified as
       ``awaiting_founders_action``.
    2. Else if it contains external-action language (complete, submit, provide,
       deadline, task assigned), it is classified as ``awaiting_external_action``.
    3. Else if it contains informational language (newsletter, announcement,
       digest, report, fyi), it is classified as ``informational``.
    4. Otherwise, sender patterns and subject hints are used as a tiebreaker.
    5. Default is ``informational``.

    No LLM call is made; the result is fully deterministic and safe to
    unit-test without external services.
    """
    combined = (
        f"{email.subject or ''} {email.body_preview or ''} "
        f"{email.body_text or ''} {email.snippet or ''}"
    ).lower()

    # Founder action takes priority — the founder's explicit attention is required.
    if _contains_any(combined, _FOUNDER_ACTION_KEYWORDS):
        return ClassificationResult(
            message_id=email.message_id,
            category="awaiting_founders_action",
            confidence=0.85,
            reasoning=(
                "Email contains explicit founder-action language "
                "(review/approve/confirm/decision needed)."
            ),
            requires_action=True,
            action_owner="founder",
        )

    # External action — an external party must act.
    if _contains_any(combined, _EXTERNAL_ACTION_KEYWORDS):
        return ClassificationResult(
            message_id=email.message_id,
            category="awaiting_external_action",
            confidence=0.80,
            reasoning=(
                "Email contains external-action language (complete/submit/provide/deadline)."
            ),
            requires_action=True,
            action_owner="external",
        )

    # Informational — reference only.
    if _contains_any(combined, _INFORMATIONAL_KEYWORDS):
        return ClassificationResult(
            message_id=email.message_id,
            category="informational",
            confidence=0.75,
            reasoning="Email contains informational language (newsletter/update/report).",
            requires_action=False,
            action_owner=None,
        )

    # Tiebreaker: sender patterns.
    if email.sender and _matches_any(email.sender, _FOUNDER_ACTION_SENDER_PATTERNS):
        return ClassificationResult(
            message_id=email.message_id,
            category="awaiting_founders_action",
            confidence=0.60,
            reasoning="Sender pattern indicates founder-level correspondence.",
            requires_action=True,
            action_owner="founder",
        )

    if email.sender and _matches_any(email.sender, _EXTERNAL_ACTION_SENDER_PATTERNS):
        return ClassificationResult(
            message_id=email.message_id,
            category="awaiting_external_action",
            confidence=0.55,
            reasoning="Sender pattern indicates external party correspondence.",
            requires_action=True,
            action_owner="external",
        )

    # Default: informational, no action required.
    return ClassificationResult(
        message_id=email.message_id,
        category="informational",
        confidence=0.50,
        reasoning="No action-oriented keywords detected; defaulting to informational.",
        requires_action=False,
        action_owner=None,
    )


def classify_email_request(request: EmailClassificationRequest) -> ClassificationResult:
    """Convenience wrapper matching the EmailClassificationRequest schema.

    Exists so API routes can call a single function whether they receive an
    EmailContext directly or wrapped in EmailClassificationRequest.
    """
    return classify_email(request.email)


__all__ = [
    "classify_email",
    "classify_email_request",
    "EmailContext",
    "ClassificationResult",
]
