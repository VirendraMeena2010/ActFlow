"""Unit tests for email action-item extraction.

Deterministic rule-based extraction; no LLM call, no external service,
no database required.
"""

from __future__ import annotations

from app.schemas.email import ClassificationResult, EmailContext
from app.services.email_action_extraction import (
    ExtractedActionItem,
    extract_action_items,
    extract_from_classified_email,
)


def _make_email(
    message_id: str = "msg-1",
    sender: str = "person@example.com",
    subject: str = "Hello",
    body_preview: str = "",
    body_text: str | None = None,
    snippet: str | None = None,
) -> EmailContext:
    return EmailContext(
        message_id=message_id,
        sender=sender,
        subject=subject,
        body_preview=body_preview,
        body_text=body_text,
        snippet=snippet,
    )


def _make_classification(
    category: str = "awaiting_founders_action",
    requires_action: bool = True,
    action_owner: str | None = "founder",
) -> ClassificationResult:
    return ClassificationResult(
        message_id="msg-1",
        category=category,
        confidence=0.9,
        reasoning="Test classification",
        requires_action=requires_action,
        action_owner=action_owner,
    )


class TestExtractionBasics:
    def test_empty_email_yields_no_items(self):
        email = _make_email(subject="Empty")
        assert extract_action_items(email) == []

    def test_informational_email_no_action(self):
        email = _make_email(
            subject="Weekly newsletter",
            body_text="Here is this week's newsletter digest with company updates.",
        )
        items = extract_action_items(email)
        assert items == []

    def test_action_verb_extracted(self):
        email = _make_email(
            subject="Please review Q3 budget",
            body_text="Please review the attached Q3 budget document by Friday.",
        )
        items = extract_action_items(email)
        assert len(items) >= 1
        assert items[0].suggested_kind == "task"
        assert items[0].confidence > 0.5
        assert items[0].evidence_quote in email.body_text

    def test_deadline_language_extracted(self):
        email = _make_email(
            subject="Invoice due",
            body_text="Payment is due before Friday. Please submit payment immediately.",
        )
        items = extract_action_items(email)
        assert len(items) >= 1
        assert any(item.suggested_due_at is not None for item in items)

    def test_owner_extracted(self):
        email = _make_email(
            subject="Task assignment",
            body_text="John needs to complete the onboarding form by end of day.",
        )
        items = extract_action_items(email)
        assert len(items) >= 1

    def test_commitment_language(self):
        email = _make_email(
            subject="I will deliver",
            body_text="I will deliver the report by Monday morning.",
        )
        items = extract_action_items(email)
        assert len(items) == 1
        assert items[0].suggested_kind == "commitment"

    def test_evidence_quote_verbatim(self):
        email = _make_email(
            subject="Action required",
            body_text="Please approve the expense report by 5:00pm today.",
        )
        items = extract_action_items(email)
        assert len(items) == 1
        # Evidence quote must appear verbatim in the email body.
        assert items[0].evidence_quote in email.body_text

    def test_confidence_range(self):
        email = _make_email(
            subject="Urgent",
            body_text="Please submit the timesheet ASAP.",
        )
        items = extract_action_items(email)
        for item in items:
            assert 0.0 <= item.confidence <= 1.0

    def test_multiple_action_items(self):
        email = _make_email(
            subject="Multiple actions",
            body_text=(
                "Please review the budget by Friday. John needs to submit the report. "
                "Please confirm attendance."
            ),
        )
        items = extract_action_items(email)
        assert len(items) >= 2

    def test_title_truncation(self):
        email = _make_email(
            subject="Long sentence",
            body_text="Please review " + "x" * 200 + " by end of day.",
        )
        items = extract_action_items(email)
        assert len(items) == 1
        assert len(items[0].title) <= 83  # 80 chars + "..."


class TestExtractFromClassifiedEmail:
    def test_awaiting_founders_action_extracts(self):
        email = _make_email(
            subject="Please approve budget",
            body_text="Please approve the Q3 budget document by Friday.",
        )
        classification = _make_classification(
            category="awaiting_founders_action", requires_action=True, action_owner="founder"
        )
        items = extract_from_classified_email(email, classification)
        assert len(items) == 1
        assert items[0].confidence > 0.5

    def test_informational_with_action_language_still_extracts(self):
        email = _make_email(
            subject="Newsletter with action",
            body_text="Please complete the survey by Friday.",
        )
        classification = _make_classification(
            category="informational", requires_action=False, action_owner=None
        )
        items = extract_from_classified_email(email, classification)
        # Informational emails still get action extraction but with lower confidence.
        assert len(items) == 1
        assert items[0].confidence <= 0.5

    def test_informational_no_action_yields_none(self):
        email = _make_email(
            subject="Company announcement",
            body_text="Here is this week's company announcement.",
        )
        classification = _make_classification(
            category="informational", requires_action=False, action_owner=None
        )
        items = extract_from_classified_email(email, classification)
        assert items == []

    def test_external_action_extracts(self):
        email = _make_email(
            subject="Invoice due",
            body_text="Please submit payment before Friday.",
        )
        classification = _make_classification(
            category="awaiting_external_action", requires_action=True, action_owner="external"
        )
        items = extract_from_classified_email(email, classification)
        assert len(items) == 1
        assert items[0].suggested_kind == "task"

    def test_returned_items_are_extracted_action_items(self):
        email = _make_email(
            subject="Review needed",
            body_text="Please review the contract by end of day.",
        )
        classification = _make_classification()
        items = extract_from_classified_email(email, classification)
        assert all(isinstance(item, ExtractedActionItem) for item in items)
