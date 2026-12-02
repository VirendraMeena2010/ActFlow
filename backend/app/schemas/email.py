"""Schemas for email classification and draft generation."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.tools.handlers import _validate_email_address

EmailCategoryLiteral = Literal[
    "awaiting_founders_action",
    "awaiting_external_action",
    "informational",
]

DraftPurposeLiteral = Literal[
    "acknowledge",
    "answer",
    "decline",
    "delegate",
    "schedule",
    "follow_up",
]


class EmailContext(BaseModel):
    """Context extracted from an incoming email for classification and drafting."""

    model_config = ConfigDict(extra="forbid")

    message_id: str = Field(
        min_length=1, max_length=255, description="Provider message ID (e.g. Gmail message ID)"
    )
    thread_id: str | None = Field(default=None, max_length=255, description="Provider thread ID")
    sender: str | None = Field(default=None, max_length=320, description="Sender email address")
    subject: str | None = Field(default=None, max_length=500, description="Email subject line")
    body_preview: str = Field(
        default="", max_length=5000, description="Preview/snippet of email body"
    )
    body_text: str | None = Field(
        default=None, max_length=50000, description="Plain text body if available"
    )
    received_at: datetime | None = Field(default=None, description="When the email was received")
    internal_date: str | None = Field(
        default=None, max_length=50, description="Provider internal date string"
    )
    labels: list[str] = Field(
        default_factory=list, description="Provider labels (e.g. Gmail labels)"
    )
    snippet: str | None = Field(default=None, max_length=1000, description="Provider snippet")


class ClassificationResult(BaseModel):
    """Result of classifying an email into one of ActFlow's email categories."""

    model_config = ConfigDict(extra="forbid")

    message_id: str
    category: EmailCategoryLiteral
    confidence: float = Field(ge=0.0, le=1.0, description="Classification confidence score")
    reasoning: str = Field(
        min_length=1, max_length=1000, description="Human-readable classification reasoning"
    )
    requires_action: bool = Field(
        default=False, description="Whether the email requires any kind of action"
    )
    action_owner: Literal["founder", "external"] | None = Field(
        default=None, description="Who is expected to act: founder or external party"
    )
    metadata: dict[str, Any] = Field(default_factory=dict)


DraftPurpose = DraftPurposeLiteral
"""Purpose of an email draft, validated by the Literal alias above."""


class DraftGenerationOriginalEmail(BaseModel):
    """Bounded, user-supplied email context required for draft generation."""

    model_config = ConfigDict(extra="forbid")

    message_id: str = Field(min_length=1, max_length=255)
    sender: str | None = Field(default=None, max_length=320)
    subject: str | None = Field(default=None, max_length=500)
    body_preview: str = Field(default="", max_length=5000)
    received_at: datetime | None = None


class ProposeSendRequest(BaseModel):
    """Validated email parameters to place into the approval queue."""

    model_config = ConfigDict(extra="forbid")

    organization_id: UUID
    workspace_id: UUID | None = None
    to: list[str] = Field(min_length=1, max_length=50)
    cc: list[str] = Field(default_factory=list, max_length=50)
    bcc: list[str] = Field(default_factory=list, max_length=50)
    subject: str = Field(min_length=1, max_length=300)
    body: str = Field(min_length=1, max_length=50000)
    reply_to_message_id: str | None = Field(default=None, max_length=255)
    thread_id: str | None = Field(default=None, max_length=255)
    expires_in_minutes: int | None = Field(default=None, ge=1, le=43200)

    @field_validator("to", "cc", "bcc")
    @classmethod
    def validate_recipients(cls, values: list[str]) -> list[str]:
        for value in values:
            _validate_email_address(value)
        return values


class DraftGenerationRequest(BaseModel):
    """Request to generate text only; it carries no send or persistence controls."""

    model_config = ConfigDict(extra="forbid")

    original_email: DraftGenerationOriginalEmail
    purpose: DraftPurpose = "acknowledge"
    tone: Literal["professional", "casual", "urgent", "apologetic"] = "professional"
    key_points: list[Annotated[str, Field(min_length=1, max_length=500)]] = Field(
        default_factory=list, max_length=10
    )
    max_length: int = Field(default=500, ge=50, le=2000)


class DraftRequest(BaseModel):
    """Request to generate an email draft."""

    model_config = ConfigDict(extra="forbid")

    reply_to_message_id: str = Field(
        min_length=1, max_length=255, description="Message ID being replied to"
    )
    original_email: EmailContext = Field(description="The original email context")
    purpose: DraftPurpose = Field(default="acknowledge", description="Purpose of the draft")
    tone: Literal["professional", "casual", "urgent", "apologetic"] = Field(
        default="professional", description="Draft tone"
    )
    key_points: list[str] = Field(
        default_factory=list, description="Key points to include in the draft"
    )
    max_length: int = Field(
        default=500, ge=50, le=2000, description="Maximum draft length in characters"
    )


class DraftResponse(BaseModel):
    """Generated email draft."""

    model_config = ConfigDict(extra="forbid")

    reply_to_message_id: str
    subject: str = Field(min_length=1, max_length=500, description="Draft subject line")
    body: str = Field(min_length=1, max_length=5000, description="Draft body text")
    purpose: DraftPurpose
    tone: str
    generated_at: datetime
    model_used: str | None = Field(default=None, description="LLM model used for generation")
    metadata: dict[str, Any] = Field(default_factory=dict)


class EmailClassificationRequest(BaseModel):
    """Request to classify an email."""

    model_config = ConfigDict(extra="forbid")

    email: EmailContext
