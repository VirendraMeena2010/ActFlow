"""Read-only Gmail email preview response schemas."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.email import ClassificationResult, EmailCategoryLiteral


class EmailPreviewItem(BaseModel):
    """Normalized Gmail metadata with ActFlow classification; never contains message bodies."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=255)
    thread_id: str | None = Field(default=None, max_length=255)
    sender: str | None = Field(default=None, max_length=320)
    subject: str | None = Field(default=None, max_length=500)
    date: str | None = Field(default=None, max_length=1000)
    received_at: datetime | None = None
    snippet: str | None = Field(default=None, max_length=1000)
    label_ids: list[str] = Field(default_factory=list)
    internal_date: str | None = Field(default=None, max_length=50)
    category: EmailCategoryLiteral
    classification: ClassificationResult


class EmailPreviewResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    emails: list[EmailPreviewItem]
    count: int
    # Backward-compatible addition: the honest age of the served records. None
    # means the response came straight from the provider with no stored baseline.
    last_synced_at: datetime | None = None


class _NormalizedGmailMessage(BaseModel):
    """Internal validated metadata, kept separate from the public response."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=255)
    thread_id: str | None = Field(default=None, max_length=255)
    sender: str | None = Field(default=None, max_length=320)
    subject: str | None = Field(default=None, max_length=500)
    date: str | None = Field(default=None, max_length=1000)
    received_at: datetime | None = None
    snippet: str | None = Field(default=None, max_length=1000)
    label_ids: list[str] = Field(default_factory=list)
    internal_date: str | None = Field(default=None, max_length=50)


__all__ = ["EmailPreviewItem", "EmailPreviewResponse", "_NormalizedGmailMessage"]
