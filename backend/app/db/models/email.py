"""Durable Gmail email records.

Only bounded metadata and the ActFlow classification are stored. Message bodies
and attachments are never persisted: the record exists so the Daily Workspace can
show categorized email that survives a provider outage, not to become a mail
archive.

Records are organization-scoped (``organization_id``) and additionally carry the
mailbox owner (``user_id``). Gmail read credentials belong to an individual
Google integration, so a record is only ever served to the user whose mailbox
produced it, even when several people share an organization.

The mailbox is part of the uniqueness key: two colleagues in one organization can
hold the *same* Gmail message id (a message they exchanged), and keying only on
``(organization_id, gmail_id)`` let whichever sync ran last take ownership of the
single row - silently removing the message from the other mailbox. The key is
therefore ``(organization_id, user_id, gmail_id)`` and an upsert never transfers
ownership.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin

EMAIL_CATEGORIES = ("awaiting_founders_action", "awaiting_external_action", "informational")


class EmailRecord(Base, TimestampMixin):
    """Bounded Gmail metadata plus the deterministic ActFlow classification."""

    __tablename__ = "email_records"
    __table_args__ = (
        UniqueConstraint(
            "organization_id", "user_id", "gmail_id", name="uq_email_records_org_user_gmail"
        ),
        CheckConstraint(
            "category IN ('awaiting_founders_action', 'awaiting_external_action', "
            "'informational')",
            name="ck_email_records_category",
        ),
        Index("ix_email_records_org_user_synced", "organization_id", "user_id", "synced_at"),
        Index("ix_email_records_org_received", "organization_id", "received_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
    )
    # Mailbox owner. Required: it is part of the record's identity, so the row can
    # never be adopted by another mailbox. A removed user takes their mailbox
    # records with them (CASCADE), which is why the column can be NOT NULL.
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    gmail_id: Mapped[str] = mapped_column(String(255), nullable=False)
    thread_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    sender: Mapped[str | None] = mapped_column(String(320), nullable=True)
    subject: Mapped[str | None] = mapped_column(String(500), nullable=True)
    snippet: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    date_header: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    internal_date: Mapped[str | None] = mapped_column(String(50), nullable=True)
    received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    # The full classifier result, including its reasoning and metadata. Metadata
    # only; no body text is ever stored here.
    classification: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default="{}"
    )
    content_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    classified_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    synced_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
