"""Google integration database models.

Links ActFlow users to their Google accounts and stores encrypted OAuth tokens
along with sync state for Gmail and Google Calendar.
"""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.db.models.user import User


class GoogleIntegrationStatus(str):
    ACTIVE = "active"
    INACTIVE = "inactive"
    EXPIRED = "expired"
    REVOKED = "revoked"


class GoogleIntegration(Base, TimestampMixin):
    """Links an ActFlow user to their Google account with encrypted OAuth tokens."""

    __tablename__ = "google_integrations"
    __table_args__ = (
        UniqueConstraint("organization_id", "user_id", name="uq_google_integration_org_user"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    google_subject: Mapped[str] = mapped_column(String(255), nullable=False)
    google_email: Mapped[str] = mapped_column(String(320), nullable=False)
    google_picture_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    access_token_encrypted: Mapped[str] = mapped_column(String(4096), nullable=False)
    refresh_token_encrypted: Mapped[str | None] = mapped_column(String(4096), nullable=True)
    token_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    scopes: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=GoogleIntegrationStatus.ACTIVE,
        index=True,
    )
    connected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    user: Mapped["User"] = relationship()
    gmail_sync: Mapped["GmailSyncState | None"] = relationship(
        back_populates="integration", cascade="all, delete-orphan", uselist=False
    )
    calendar_sync: Mapped["CalendarSyncState | None"] = relationship(
        back_populates="integration", cascade="all, delete-orphan", uselist=False
    )


class GmailSyncState(Base, TimestampMixin):
    """Tracks Gmail incremental sync state per integration.

    Besides the durable ``history_id`` checkpoint, the row carries an optional
    *continuation*: the provider's own pagination state for a read that exceeded
    the per-invocation page budget. Persisting it is what lets a backlog larger
    than one invocation's budget make forward progress, instead of re-reading the
    same first pages on every attempt.

    The continuation is never a checkpoint. It points at the next unread page of
    one specific provider query and is cleared in the same transaction that
    advances (or deliberately abstains from advancing) ``history_id``.
    """

    __tablename__ = "gmail_sync_states"
    __table_args__ = (
        CheckConstraint(
            "(continuation_mode IS NULL AND continuation_token IS NULL) OR "
            "(continuation_mode IN ('full', 'incremental')"
            " AND continuation_token IS NOT NULL)",
            name="ck_gmail_sync_states_continuation",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    integration_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("google_integrations.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    history_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sync_errors_count: Mapped[int] = mapped_column(default=0, nullable=False)
    # Pending (incomplete) read: ``full`` is a mailbox listing resumed with a
    # provider page token, ``incremental`` a history query resumed with the same
    # token plus the ``startHistoryId`` it was issued against.
    continuation_mode: Mapped[str | None] = mapped_column(String(16), nullable=True)
    continuation_token: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    continuation_cursor: Mapped[str | None] = mapped_column(String(128), nullable=True)
    # The checkpoint the read must commit when it completes. For a full listing
    # this is the profile ``historyId`` captured *before* the first page; using
    # the head captured at resume time would skip changes that arrived mid-scan.
    continuation_checkpoint: Mapped[str | None] = mapped_column(String(128), nullable=True)
    continuation_started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    integration: Mapped["GoogleIntegration"] = relationship(back_populates="gmail_sync")


class CalendarSyncState(Base, TimestampMixin):
    """Tracks Google Calendar incremental sync state per integration."""

    __tablename__ = "calendar_sync_states"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    integration_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("google_integrations.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    sync_token: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sync_errors_count: Mapped[int] = mapped_column(default=0, nullable=False)

    integration: Mapped["GoogleIntegration"] = relationship(back_populates="calendar_sync")
