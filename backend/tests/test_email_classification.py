"""Unit tests for email classification and draft generation.

No database or external service required. Draft generation tests use a mocked
LLM gateway.
"""

from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.llm.types import LLMError
from app.schemas.email import (
    DraftRequest,
    EmailClassificationRequest,
    EmailContext,
)
from app.services.email_classification import classify_email, classify_email_request
from app.services.email_draft import DraftGenerationError, EmailDraftService


def _make_email(
    message_id: str = "msg-1",
    sender: str = "person@example.com",
    subject: str = "Hello",
    body_preview: str = "This is a preview.",
    body_text: str | None = None,
    received_at: datetime | None = None,
) -> EmailContext:
    return EmailContext(
        message_id=message_id,
        sender=sender,
        subject=subject,
        body_preview=body_preview,
        body_text=body_text,
        received_at=received_at,
    )


class TestEmailClassificationFounderAction:
    def test_explicit_approve_keyword(self):
        email = _make_email(
            subject="Please approve the Q3 budget",
            body_preview="I need your approval on the attached document.",
        )
        result = classify_email(email)
        assert result.category == "awaiting_founders_action"
        assert result.requires_action is True
        assert result.action_owner == "founder"
        assert result.confidence >= 0.8

    def test_decision_needed_keyword(self):
        email = _make_email(
            subject="Decision needed: vendor selection",
            body_preview="We need a decision on which vendor to choose.",
        )
        result = classify_email(email)
        assert result.category == "awaiting_founders_action"
        assert result.requires_action is True

    def test_rsvp_keyword(self):
        email = _make_email(subject="RSVP for board meeting", body_preview="Please RSVP by Friday.")
        result = classify_email(email)
        assert result.category == "awaiting_founders_action"


class TestEmailClassificationExternalAction:
    def test_please_complete_keyword(self):
        email = _make_email(
            subject="Please complete your profile",
            body_preview="Please complete the onboarding form by end of day.",
        )
        result = classify_email(email)
        assert result.category == "awaiting_external_action"
        assert result.requires_action is True
        assert result.action_owner == "external"

    def test_deadline_keyword(self):
        email = _make_email(
            subject="Invoice due",
            body_preview="Payment is due before Friday.",
        )
        result = classify_email(email)
        assert result.category == "awaiting_external_action"

    def test_please_submit_keyword(self):
        email = _make_email(
            subject="Please submit timesheet",
            body_preview="Please submit your weekly timesheet.",
        )
        result = classify_email(email)
        assert result.category == "awaiting_external_action"


class TestEmailClassificationInformational:
    def test_newsletter_keyword(self):
        email = _make_email(
            subject="Weekly newsletter",
            body_preview="Here is this week's newsletter digest.",
        )
        result = classify_email(email)
        assert result.category == "informational"
        assert result.requires_action is False
        assert result.action_owner is None

    def test_announcement_keyword(self):
        email = _make_email(
            subject="Company announcement",
            body_preview="Important announcement about office hours.",
        )
        result = classify_email(email)
        assert result.category == "informational"

    def test_no_keywords_defaults_to_informational(self):
        email = _make_email(
            subject="Hello",
            body_preview="Just wanted to say hello.",
        )
        result = classify_email(email)
        assert result.category == "informational"
        assert result.requires_action is False


class TestEmailClassificationSenderTiebreaker:
    def test_founder_domain_sender(self):
        email = _make_email(
            sender="ceo@actflow.ai",
            subject="Quick question",
            body_preview="Do you have a moment?",
        )
        result = classify_email(email)
        assert result.category == "awaiting_founders_action"

    def test_vendor_sender(self):
        email = _make_email(
            sender="billing@vendor.com",
            subject="Invoice #1234",
            body_preview="Your invoice is ready for payment.",
        )
        result = classify_email(email)
        assert result.category == "awaiting_external_action"


class TestClassificationRequestWrapper:
    def test_classify_email_request_matches_classify_email(self):
        email = _make_email(subject="Please approve budget", body_preview="Approve needed.")
        direct = classify_email(email)
        wrapped = classify_email_request(EmailClassificationRequest(email=email))
        assert direct.category == wrapped.category
        assert direct.requires_action == wrapped.requires_action
        assert direct.action_owner == wrapped.action_owner


class TestDraftGeneration:
    def test_generate_draft_success(self):
        mock_gateway = AsyncMock()
        mock_gateway.complete = AsyncMock(
            return_value=SimpleNamespace(
                content=(
                    "Subject: Re: Hello\n\nThanks for reaching out. "
                    "I'll review this and get back to you."
                ),
                model="test-model",
            )
        )
        service = EmailDraftService(gateway=mock_gateway)

        request = DraftRequest(
            reply_to_message_id="msg-1",
            original_email=_make_email(
                sender="person@example.com",
                subject="Hello",
                body_preview="Just saying hello.",
            ),
            purpose="acknowledge",
            tone="professional",
        )

        import asyncio

        response = asyncio.run(service.generate_draft(request))

        assert response.reply_to_message_id == "msg-1"
        assert response.subject == "Re: Hello"
        assert "Thanks for reaching out" in response.body
        assert response.purpose == "acknowledge"
        assert response.tone == "professional"
        assert response.model_used == "test-model"
        assert response.metadata["original_message_id"] == "msg-1"

    def test_generate_draft_empty_output_raises(self):
        mock_gateway = AsyncMock()
        mock_gateway.complete = AsyncMock(return_value=SimpleNamespace(content="", model="test"))
        service = EmailDraftService(gateway=mock_gateway)

        import asyncio

        with pytest.raises(DraftGenerationError) as exc:
            asyncio.run(
                service.generate_draft(
                    DraftRequest(
                        reply_to_message_id="msg-1",
                        original_email=_make_email(),
                    )
                )
            )
        assert exc.value.code == "draft_generation_empty_output"

    def test_generate_draft_llm_error_raises(self):
        mock_gateway = AsyncMock()
        mock_gateway.complete = AsyncMock(side_effect=LLMError("boom"))
        service = EmailDraftService(gateway=mock_gateway)

        import asyncio

        with pytest.raises(DraftGenerationError) as exc:
            asyncio.run(
                service.generate_draft(
                    DraftRequest(
                        reply_to_message_id="msg-1",
                        original_email=_make_email(),
                    )
                )
            )
        assert exc.value.code == "draft_generation_provider_unavailable"

    def test_parse_draft_with_subject_format(self):
        service = EmailDraftService()
        subject, body = service._parse_draft("Subject: Meeting Tomorrow\n\nLet's meet at 3pm.", 500)
        assert subject == "Meeting Tomorrow"
        assert body == "Let's meet at 3pm."

    def test_parse_draft_without_subject_format(self):
        service = EmailDraftService()
        subject, body = service._parse_draft("Just a hello message.", 500)
        assert subject == "Just a hello message."
        assert body == "Draft body was empty. Please edit before sending."

    def test_parse_draft_truncation(self):
        service = EmailDraftService()
        long_body = "x" * 1000
        subject, body = service._parse_draft(f"Subject: Test\n\n{long_body}", 100)
        assert len(body) <= 100
