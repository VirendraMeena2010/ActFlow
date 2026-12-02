"""Categorized email read path over durable records with a live fallback.

Stored records are served when they are fresh, refreshed when they are stale or
missing, and served again during a provider outage so the Daily Workspace keeps
working with an honest ``last_synced_at``. When no stored record exists at all,
the original read-only live preview path is used unchanged.
"""

from __future__ import annotations

from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.email import EmailContext
from app.schemas.email_preview import (
    EmailPreviewItem,
    EmailPreviewResponse,
    _NormalizedGmailMessage,
)
from app.services.email_classification import classify_email


class EmailPreviewError(RuntimeError):
    """A Gmail response could not be safely normalized or classified."""


def _header_value(payload: object, name: str) -> str | None:
    if not isinstance(payload, dict):
        return None
    headers = payload.get("headers")
    if not isinstance(headers, list):
        return None
    for header in headers:
        if not isinstance(header, dict):
            continue
        key, value = header.get("name"), header.get("value")
        if isinstance(key, str) and key.casefold() == name.casefold():
            if isinstance(value, str) and value.strip():
                return value.strip()
            return None
    return None


def _normalize_message(message: object) -> _NormalizedGmailMessage:
    if not isinstance(message, dict):
        raise EmailPreviewError
    message_id = message.get("id")
    if not isinstance(message_id, str) or not message_id.strip():
        raise EmailPreviewError
    sender = _header_value(message.get("payload"), "From")
    subject = _header_value(message.get("payload"), "Subject")
    date = _header_value(message.get("payload"), "Date")
    received_at = None
    if date is not None:
        try:
            parsed = parsedate_to_datetime(date)
            received_at = parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed
        except (TypeError, ValueError, OverflowError):
            date = None
            received_at = None
    thread_id = message.get("thread_id")
    snippet = message.get("snippet")
    label_ids = message.get("label_ids")
    internal_date = message.get("internal_date")
    return _NormalizedGmailMessage(
        id=message_id.strip(),
        thread_id=thread_id if isinstance(thread_id, str) and thread_id else None,
        sender=sender,
        subject=subject,
        date=date,
        received_at=received_at,
        snippet=snippet if isinstance(snippet, str) else None,
        label_ids=[item for item in label_ids if isinstance(item, str)]
        if isinstance(label_ids, list)
        else [],
        internal_date=internal_date if isinstance(internal_date, str) else None,
    )


async def list_categorized_emails(
    session: AsyncSession,
    user_id: UUID,
    organization_id: UUID,
    *,
    start_at: datetime | None = None,
    end_at: datetime | None = None,
    limit: int = 10,
) -> EmailPreviewResponse:
    """Return categorized email for an authorized mailbox.

    Durable records are the primary source. They are refreshed when stale or
    absent, and they are served during a provider outage. With no stored record
    at all the request falls back to the original read-only live preview, which
    keeps the response contract and the Gmail-not-connected behaviour intact.
    """
    from app.integrations.service import IntegrationError, IntegrationService
    from app.services.email_sync import (
        EMAIL_SYNC_FRESHNESS,
        EmailSyncError,
        last_synced_at,
        read_stored_emails,
        sync_mailbox,
    )

    synced_at = await last_synced_at(session, organization_id, user_id)
    stale = synced_at is None or datetime.now(UTC) - synced_at > EMAIL_SYNC_FRESHNESS
    sync_error: EmailSyncError | None = None
    refreshed = False
    if stale:
        try:
            result = await sync_mailbox(session, organization_id, user_id)
            if result.status == "synced":
                refreshed = True
                synced_at = result.last_synced_at or datetime.now(UTC)
        except EmailSyncError as exc:
            sync_error = exc

    stored = await read_stored_emails(
        session,
        organization_id,
        user_id,
        start_at=start_at,
        end_at=end_at,
        limit=limit,
    )
    if refreshed:
        return EmailPreviewResponse(
            emails=stored, count=len(stored), last_synced_at=synced_at
        )
    if stored:
        # A provider outage must not empty the Daily Workspace.
        return EmailPreviewResponse(
            emails=stored, count=len(stored), last_synced_at=synced_at
        )
    if sync_error is not None and sync_error.code == "no_active_integration":
        sync_error = None
    if sync_error is not None:
        raise IntegrationError(
            str(sync_error), status_code=sync_error.status_code, code=sync_error.code
        )

    service = IntegrationService(session, user_id)
    messages = await service.gmail_preview(
        organization_id,
        start_at=start_at,
        end_at=end_at,
        limit=limit,
        read_only=True,
    )
    if not isinstance(messages, list):
        raise EmailPreviewError
    emails: list[EmailPreviewItem] = []
    try:
        for raw in messages:
            normalized = _normalize_message(raw)
            # Empty values are only classifier input when provider headers are
            # absent; the response retains null and does not invent metadata.
            context = EmailContext(
                message_id=normalized.id,
                thread_id=normalized.thread_id,
                sender=normalized.sender,
                subject=normalized.subject,
                body_preview=normalized.snippet or "",
                received_at=normalized.received_at,
                internal_date=normalized.internal_date,
                labels=normalized.label_ids,
                snippet=normalized.snippet,
            )
            classification = classify_email(context)
            emails.append(
                EmailPreviewItem(
                    **normalized.model_dump(),
                    category=classification.category,
                    classification=classification,
                )
            )
    except Exception as exc:
        if isinstance(exc, IntegrationError):
            raise
        raise EmailPreviewError from None
    return EmailPreviewResponse(emails=emails, count=len(emails))


__all__ = ["EmailPreviewError", "list_categorized_emails"]
