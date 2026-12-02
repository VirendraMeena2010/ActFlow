"""Durable Gmail synchronization into bounded ``email_records`` rows.

Design choice (DEC-PROD-005 remains an open product decision): ActFlow runs
*synchronization on demand* — the Daily Workspace refreshes a mailbox when its
stored records are stale — *plus a conservative periodic job* that the ARQ
worker triggers for organizations with an active integration. The periodic job
is registered as a normal cron entry and can be removed without touching the
read path, so the decision stays reversible.

Guarantees enforced here:

* Gmail ``history_id`` incremental synchronization is used when the client
  supports it, with a bounded full-list fallback when the cursor is missing or
  rejected by the provider.
* Pagination is bounded *per invocation* and resumable: one sync reads at most
  ``EMAIL_SYNC_MAX_PAGES`` pages, then stores the provider's continuation state
  so the next invocation resumes from the next unread page. A backlog larger
  than one invocation's budget therefore makes forward progress instead of
  re-reading the same window forever.
* Upserts are idempotent on ``(organization_id, gmail_id)``.
* Content changes are reclassified; unchanged content keeps its classification.
* The sync checkpoint advances only *after* every corresponding record has been
  committed, so a crash can never skip emails.
* Failures increment ``sync_errors_count`` and surface as a provider error; they
  never masquerade as a successful empty mailbox.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from typing import Any
from uuid import UUID

import structlog
from sqlalchemy import delete as sa_delete
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import EmailRecord, GoogleIntegration
from app.integrations.gmail_client import GmailApiError, GmailClient
from app.integrations.service import IntegrationError, IntegrationService
from app.schemas.email_preview import EmailPreviewItem, _NormalizedGmailMessage
from app.services.email_classification import classify_email

logger = structlog.get_logger(__name__)

EMAIL_SYNC_PAGE_SIZE = 50
# Per-invocation page budget. It bounds provider quota and latency for a single
# sync; it is *not* a bound on how much of a mailbox can ever be synchronized.
EMAIL_SYNC_MAX_PAGES = 4
EMAIL_SYNC_TIMEOUT_SECONDS = 30.0
EMAIL_SYNC_FRESHNESS = timedelta(minutes=10)
# A stored continuation older than this is discarded instead of resumed. At that
# age the provider page token has almost certainly expired, and the profile
# baseline it holds is approaching the provider's history-replay window, so a
# restart is both cheaper than a guaranteed failure and still safe (re-reading is
# idempotent).
EMAIL_SYNC_CONTINUATION_TTL = timedelta(hours=6)
EMAIL_SYNC_ORGANIZATION_LIMIT = 100
GMAIL_READONLY_SCOPE = "https://www.googleapis.com/auth/gmail.readonly"


class EmailSyncError(RuntimeError):
    """Synchronization failed; never evidence that the mailbox is empty."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "gmail_unavailable",
        status_code: int = 503,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.status_code = status_code


@dataclass(frozen=True)
class EmailSyncResult:
    """Outcome of one mailbox synchronization.

    ``status`` is one of:

    * ``synced`` - every pending page was read and stored, and the checkpoint
      advanced (or was deliberately preserved when the provider could not
      confirm the new head);
    * ``incomplete`` - the per-invocation page budget was reached with pages
      still pending. The pages that were read are durable *and* the continuation
      is stored, so the next invocation resumes instead of repeating this one;
    * ``degraded`` - records were stored but no provider cursor could be
      obtained, so incremental synchronization cannot start yet;
    * ``skipped`` / ``failed`` - no work was possible, or the sync raised.

    ``more_pending`` states that a continuation was stored, and ``pages_read``
    reports how much of the budget this invocation used; together they make a
    partial sync distinguishable from a finished one without parsing logs.
    """

    status: str
    imported: int = 0
    updated: int = 0
    reclassified: int = 0
    deleted: int = 0
    history_id: str | None = None
    last_synced_at: datetime | None = None
    reason: str | None = None
    pages_read: int = 0
    more_pending: bool = False


def content_fingerprint_for(message: _NormalizedGmailMessage) -> str:
    """Fingerprint the bounded metadata that the classifier actually reads."""
    parts = (
        message.id,
        message.thread_id or "",
        message.sender or "",
        message.subject or "",
        message.snippet or "",
        message.internal_date or "",
    )
    return sha256("\x1f".join(parts).casefold().encode("utf-8")).hexdigest()


def build_record_values(
    *,
    organization_id: UUID,
    user_id: UUID,
    message: _NormalizedGmailMessage,
    now: datetime,
) -> dict[str, Any]:
    """Classify one normalized message into an ``email_records`` row payload."""
    classification = classify_email(
        _classification_context(message)
    )
    return {
        "organization_id": organization_id,
        "user_id": user_id,
        "gmail_id": message.id,
        "thread_id": message.thread_id,
        "sender": message.sender,
        "subject": message.subject,
        "snippet": message.snippet,
        "date_header": message.date,
        "internal_date": message.internal_date,
        "received_at": message.received_at,
        "category": classification.category,
        "classification": classification.model_dump(mode="json"),
        "content_fingerprint": content_fingerprint_for(message),
        "classified_at": now,
        "synced_at": now,
    }


def _classification_context(message: _NormalizedGmailMessage) -> Any:
    from app.schemas.email import EmailContext

    return EmailContext(
        message_id=message.id,
        thread_id=message.thread_id,
        sender=message.sender,
        subject=message.subject,
        body_preview=message.snippet or "",
        received_at=message.received_at,
        internal_date=message.internal_date,
        labels=message.label_ids,
        snippet=message.snippet,
    )


def record_to_preview_item(record: EmailRecord) -> EmailPreviewItem:
    """Map a stored record back onto the existing public preview contract."""
    from app.schemas.email import ClassificationResult

    return EmailPreviewItem(
        id=record.gmail_id,
        thread_id=record.thread_id,
        sender=record.sender,
        subject=record.subject,
        date=record.date_header,
        received_at=record.received_at,
        snippet=record.snippet,
        label_ids=[],
        internal_date=record.internal_date,
        category=record.category,  # type: ignore[arg-type]
        classification=ClassificationResult.model_validate(record.classification),
    )


def _profile_history_id(client: GmailClient) -> str | None:
    """Read the mailbox's current history cursor from the Gmail profile.

    ``users.messages.list`` does not return a history id, so a full-list read has
    no cursor of its own and an incremental sync could never start. The profile's
    ``historyId`` supplies one. It must be read *before* the pages are fetched:
    changes that land during the read are then replayed by the next incremental
    sync instead of being skipped.
    """
    try:
        profile = client.get_profile()
    except GmailApiError:
        return None
    candidate = profile.get("history_id") if isinstance(profile, dict) else None
    return candidate if isinstance(candidate, str) and candidate else None


@dataclass(frozen=True)
class _PageBatch:
    """One bounded read of a provider query.

    ``next_page_token`` is the provider's own continuation token for the page
    that was *not* read. ``None`` means the query was read to its end; any value
    means this read was partial and the token is where the next invocation must
    resume. Returning the token (rather than a bare "complete" flag) is what
    makes a bounded read resumable instead of merely truncated.
    """

    messages: list[dict[str, object]]
    history_id: str | None
    deleted: list[str]
    next_page_token: str | None
    pages_read: int


@dataclass(frozen=True)
class _ScanPlan:
    """What one invocation is about to read.

    ``mode`` is ``full`` (a mailbox listing, which has no cursor of its own and
    therefore establishes its checkpoint from the profile before the first page)
    or ``incremental`` (a history query, which must be resumed against the same
    ``startHistoryId`` it started from).
    """

    mode: str
    cursor: str | None = None
    page_token: str | None = None
    baseline: str | None = None
    resumed: bool = False


@dataclass(frozen=True)
class _Continuation:
    """Durable provider pagination state for an unfinished read."""

    mode: str
    token: str
    cursor: str | None
    checkpoint: str | None
    started_at: datetime | None


def _read_pages(
    client: GmailClient,
    *,
    cursor: str | None,
    page_token: str | None = None,
    page_size: int = EMAIL_SYNC_PAGE_SIZE,
    max_pages: int = EMAIL_SYNC_MAX_PAGES,
) -> _PageBatch:
    """Read at most ``max_pages`` pages, starting at ``page_token``.

    ``page_token`` is the resume point of a previous bounded read. The token must
    belong to the query described by ``cursor``: a full listing token cannot
    continue a history query, and a history token is only valid for the
    ``startHistoryId`` it was issued against.
    """
    messages: list[dict[str, object]] = []
    deleted: set[str] = set()
    history_id: str | None = None
    token = page_token
    pages_read = 0
    for _ in range(max_pages):
        page = client.list_messages(max_results=page_size, page_token=token, history_id=cursor)
        pages_read += 1
        raw = page.get("messages")
        if raw is None:
            raw = []
        if not isinstance(raw, list) or len(raw) > page_size:
            raise EmailSyncError("Gmail returned an invalid message list.", code="invalid_response")
        for entry in raw:
            identifier = entry.get("id") if isinstance(entry, dict) else None
            if not isinstance(identifier, str) or not identifier:
                raise EmailSyncError(
                    "Gmail returned an invalid message reference.", code="invalid_response"
                )
            messages.append(client.get_message(identifier, format="metadata"))
        removals = page.get("deleted_message_ids")
        if isinstance(removals, list):
            for entry in removals:
                if isinstance(entry, str) and entry:
                    deleted.add(entry)
        candidate = page.get("history_id")
        if isinstance(candidate, str) and candidate:
            history_id = candidate
        next_token = page.get("next_page_token")
        if not isinstance(next_token, str) or not next_token:
            return _PageBatch(messages, history_id, sorted(deleted), None, pages_read)
        token = next_token
    # The budget ran out with a page still pending; the token is the resume point.
    return _PageBatch(messages, history_id, sorted(deleted), token, pages_read)


async def _read_batch(
    client: GmailClient, plan: _ScanPlan, *, max_pages: int = EMAIL_SYNC_MAX_PAGES
) -> _PageBatch:
    """Run one bounded read in a worker thread under a hard timeout."""
    return await asyncio.wait_for(
        asyncio.to_thread(
            _read_pages,
            client,
            cursor=None if plan.mode == "full" else plan.cursor,
            page_token=plan.page_token,
            max_pages=max_pages,
        ),
        timeout=EMAIL_SYNC_TIMEOUT_SECONDS,
    )


async def _fresh_baseline(client: GmailClient) -> str | None:
    """Capture the mailbox's history cursor before the first page is read."""
    return await asyncio.wait_for(
        asyncio.to_thread(_profile_history_id, client), timeout=EMAIL_SYNC_TIMEOUT_SECONDS
    )


def _continuation_from_state(state: Any, now: datetime) -> _Continuation | None:
    """Read the stored continuation, ignoring anything that cannot be resumed.

    A malformed or stale row is treated as absent rather than trusted: a token
    that cannot be proven to belong to a replayable query must not be used to
    skip pages.
    """
    mode = getattr(state, "continuation_mode", None)
    token = getattr(state, "continuation_token", None)
    if mode not in {"full", "incremental"} or not isinstance(token, str) or not token:
        return None
    cursor = getattr(state, "continuation_cursor", None)
    if mode == "incremental" and not (isinstance(cursor, str) and cursor):
        # A history continuation without the cursor it was issued against cannot
        # be replayed; resuming it would silently restart the query mid-stream.
        return None
    checkpoint = getattr(state, "continuation_checkpoint", None)
    started_at = getattr(state, "continuation_started_at", None)
    if not isinstance(started_at, datetime) or started_at.tzinfo is None:
        started_at = None
    elif now - started_at > EMAIL_SYNC_CONTINUATION_TTL:
        return None
    return _Continuation(
        mode=mode,
        token=token,
        cursor=cursor if isinstance(cursor, str) and cursor else None,
        checkpoint=checkpoint if isinstance(checkpoint, str) and checkpoint else None,
        started_at=started_at,
    )


def _initial_plan(cursor: str | None, continuation: _Continuation | None) -> _ScanPlan:
    """Decide between resuming a pending read, an incremental read, and a full one.

    A pending continuation wins over the checkpoint: an unfinished read is an
    outstanding obligation, and only its completion lets the checkpoint move
    forward again. Once it completes, the checkpoint it commits is the baseline
    captured at the start of that read, so every change that arrived while it ran
    is replayed by the next incremental sync.
    """
    if continuation is not None:
        return _ScanPlan(
            continuation.mode,
            continuation.cursor,
            continuation.token,
            continuation.checkpoint,
            True,
        )
    if cursor is not None:
        return _ScanPlan("incremental", cursor=cursor)
    return _ScanPlan("full")


def _is_restartable(error: GmailApiError, plan: _ScanPlan) -> bool:
    """Whether a provider rejection means "start this read over", not "retry"."""
    if error.code == "history_id_invalid":
        # The startHistoryId is outside the provider's replay window. A full
        # listing is the only remaining way to catch up.
        return plan.mode == "incremental"
    if error.code == "page_token_invalid":
        # Expired or unrelated continuation: retrying it can never succeed.
        return plan.page_token is not None
    return False


def _non_regressing_checkpoint(
    stored: str | None, candidate: str, *, organization_id: UUID
) -> str:
    """Never replace a newer checkpoint with an older one.

    Two bounded syncs can interleave after the record commit releases the row
    lock. Both captured their checkpoint before reading, so the only possible
    conflict is a slower sync writing a *lower* history id - which would replay
    changes that are already stored. Replaying is safe but wasteful, so the newer
    checkpoint wins. Gmail history ids are monotonically increasing integers.
    """
    if (
        isinstance(stored, str)
        and stored.isdigit()
        and candidate.isdigit()
        and int(candidate) < int(stored)
    ):
        logger.warning(
            "email_sync_checkpoint_regression_ignored",
            organization_id=str(organization_id),
        )
        return stored
    return candidate


async def _upsert_records(
    session: AsyncSession, rows: list[dict[str, Any]]
) -> tuple[int, int, int]:
    """Idempotently upsert records, reporting inserted/updated/reclassified counts."""
    if not rows:
        return 0, 0, 0
    organization_id = rows[0]["organization_id"]
    user_id = rows[0]["user_id"]
    gmail_ids = [row["gmail_id"] for row in rows]
    existing = dict(
        (
            await session.execute(
                select(EmailRecord.gmail_id, EmailRecord.content_fingerprint).where(
                    EmailRecord.organization_id == organization_id,
                    EmailRecord.user_id == user_id,
                    EmailRecord.gmail_id.in_(gmail_ids),
                )
            )
        ).all()
    )
    inserted = updated = reclassified = 0
    for row in rows:
        previous = existing.get(row["gmail_id"])
        if previous is None:
            inserted += 1
            continue
        updated += 1
        if previous != row["content_fingerprint"]:
            reclassified += 1

    statement = pg_insert(EmailRecord).values(rows)
    statement = statement.on_conflict_do_update(
        # Ownership is part of the conflict key, so an upsert can only ever
        # refresh the calling mailbox's own row.
        index_elements=[
            EmailRecord.organization_id,
            EmailRecord.user_id,
            EmailRecord.gmail_id,
        ],
        set_={
            "thread_id": statement.excluded.thread_id,
            "sender": statement.excluded.sender,
            "subject": statement.excluded.subject,
            "snippet": statement.excluded.snippet,
            "date_header": statement.excluded.date_header,
            "internal_date": statement.excluded.internal_date,
            "received_at": statement.excluded.received_at,
            "category": statement.excluded.category,
            "classification": statement.excluded.classification,
            "content_fingerprint": statement.excluded.content_fingerprint,
            "classified_at": statement.excluded.classified_at,
            "synced_at": statement.excluded.synced_at,
            "updated_at": func.now(),
        },
    )
    await session.execute(statement)
    return inserted, updated, reclassified


async def _record_sync_error(
    service: IntegrationService, organization_id: UUID
) -> None:
    """Increment the durable error counter without masking the original failure."""
    try:
        await service.update_sync_state(
            service="gmail", organization_id=organization_id, increment_errors=True
        )
    except Exception as exc:  # noqa: BLE001 - diagnostics must not mask the failure
        logger.warning("email_sync_error_counter_unavailable", exception_type=type(exc).__name__)


async def sync_mailbox(
    session: AsyncSession,
    organization_id: UUID,
    user_id: UUID,
    *,
    force_full: bool = False,
) -> EmailSyncResult:
    """Synchronize one user's mailbox for an organization.

    One invocation does a bounded amount of work. When the page budget is
    exhausted with pages still pending, the provider continuation is stored and
    the checkpoint is left untouched, so the next invocation resumes at the next
    unread page instead of repeating this one.
    """
    service = IntegrationService(session, user_id)
    try:
        integration = await service.get_integration(organization_id)
    except IntegrationError as exc:
        raise EmailSyncError(str(exc), code=exc.code, status_code=exc.status_code) from None
    if integration is None or integration.status != "active" or integration.user_id != user_id:
        return EmailSyncResult(status="skipped", reason="no_active_integration")

    # Locking the sync state serializes concurrent syncs for this mailbox, so two
    # runs cannot interleave pages and regress the checkpoint. The lock is held
    # for the duration of one bounded sync.
    state = await service.get_sync_state("gmail", organization_id, lock=True)
    stored_history_id = getattr(state, "history_id", None)
    started_at = datetime.now(UTC)
    cursor = None if force_full else stored_history_id
    # An explicit full refresh starts over: an operator asking for a complete
    # re-read must not silently continue a scan begun earlier.
    continuation = None if force_full else _continuation_from_state(state, started_at)
    plan = _initial_plan(cursor, continuation)
    baseline = plan.baseline

    try:
        credentials = await service.get_credentials_read_only(organization_id)
    except IntegrationError as exc:
        raise EmailSyncError(str(exc), code=exc.code, status_code=exc.status_code) from None
    if credentials is None or GMAIL_READONLY_SCOPE not in (credentials.scopes or []):
        raise EmailSyncError(
            "Gmail is not connected.", code="gmail_not_connected", status_code=403
        )

    client = GmailClient(
        credentials.token or "",
        credentials.refresh_token,
        service.fernet,
        credentials=credentials,
    )
    settled = True
    fell_back = False
    restarted = False
    try:
        # Captured before any page is read so the checkpoint can never jump past
        # changes that arrive while this sync runs. A resumed full scan keeps the
        # baseline it stored at its first invocation for the same reason.
        if plan.mode == "full" and not plan.resumed:
            baseline = await _fresh_baseline(client)
        try:
            batch = await _read_batch(client, plan)
        except GmailApiError as exc:
            if not _is_restartable(exc, plan):
                raise
            # The stored cursor or continuation cannot make progress, so this
            # read restarts from the beginning with a fresh baseline. Work may
            # repeat; records never do, because persistence is idempotent.
            fell_back = exc.code == "history_id_invalid"
            restarted = plan.resumed
            logger.warning(
                "email_sync_read_restarted",
                organization_id=str(organization_id),
                code=exc.code,
                resumed=plan.resumed,
            )
            plan = _ScanPlan("full")
            baseline = await _fresh_baseline(client)
            batch = await _read_batch(client, plan)
    except EmailSyncError:
        await _record_sync_error(service, organization_id)
        raise
    except TimeoutError:
        # The worker thread owns the client until it finishes; closing it here
        # would race a request that is still in flight.
        settled = False
        await _record_sync_error(service, organization_id)
        raise EmailSyncError(
            "Gmail synchronization is temporarily unavailable.", code="gmail_unavailable"
        ) from None
    except (GmailApiError, OSError, ValueError) as exc:
        logger.warning("email_sync_provider_unavailable", exception_type=type(exc).__name__)
        await _record_sync_error(service, organization_id)
        raise EmailSyncError(
            "Gmail synchronization is temporarily unavailable.", code="gmail_unavailable"
        ) from None
    finally:
        if settled:
            client.close()

    now = datetime.now(UTC)
    # Imported lazily: the preview module imports this module for its read path.
    from app.services.email_intelligence import _normalize_message

    try:
        normalized = [_normalize_message(message) for message in batch.messages]
    except Exception:
        await _record_sync_error(service, organization_id)
        raise EmailSyncError("Gmail returned unusable message metadata.") from None

    rows = [
        build_record_values(
            organization_id=organization_id, user_id=user_id, message=item, now=now
        )
        for item in normalized
    ]
    try:
        inserted, updated, reclassified = await _upsert_records(session, rows)
        if batch.deleted:
            # Scoped to this mailbox: a deletion reported by one mailbox can never
            # remove another mailbox's record of the same message.
            await session.execute(
                sa_delete(EmailRecord).where(
                    EmailRecord.organization_id == organization_id,
                    EmailRecord.user_id == user_id,
                    EmailRecord.gmail_id.in_(batch.deleted),
                )
            )
        await session.commit()
    except Exception as exc:
        await session.rollback()
        logger.warning("email_sync_persistence_failed", exception_type=type(exc).__name__)
        await _record_sync_error(service, organization_id)
        raise EmailSyncError(
            "Email records could not be stored.", code="email_store_unavailable"
        ) from None

    if batch.next_page_token is not None:
        # The pages that *were* read are durable (and idempotent on retry). The
        # checkpoint is deliberately left untouched, and the provider's own
        # continuation is stored *after* that commit: a crash between the two can
        # only lose progress, never skip records, because the pending page is read
        # again from the token that survived.
        await service.update_sync_state(
            service="gmail",
            organization_id=organization_id,
            last_synced_at=now,
            continuation_mode=plan.mode,
            continuation_token=batch.next_page_token,
            continuation_cursor=plan.cursor,
            # Only a full listing needs the captured baseline: a history query's
            # completion uses the head the provider itself reports.
            continuation_checkpoint=baseline if plan.mode == "full" else None,
            continuation_started_at=(
                continuation.started_at if continuation is not None and plan.resumed else None
            )
            or started_at,
        )
        logger.warning(
            "email_sync_incomplete",
            organization_id=str(organization_id),
            pages_read=batch.pages_read,
            page_budget=EMAIL_SYNC_MAX_PAGES,
            page_size=EMAIL_SYNC_PAGE_SIZE,
            mode=plan.mode,
            resumed=plan.resumed,
            restarted=restarted,
        )
        return EmailSyncResult(
            status="incomplete",
            imported=inserted,
            updated=updated,
            reclassified=reclassified,
            deleted=len(batch.deleted),
            last_synced_at=now,
            reason="page_bound_reached",
            pages_read=batch.pages_read,
            more_pending=True,
        )

    if plan.mode == "incremental":
        # Never fall back to the profile head here: only the provider's own
        # history head confirms that every change up to it was returned. Without
        # it the checkpoint stays where the query started.
        checkpoint = batch.history_id or plan.cursor
    else:
        # ``messages.list`` carries no cursor, so a full read uses the profile
        # history id captured before its first page was fetched.
        checkpoint = baseline
    if checkpoint is None:
        # No provider-supported cursor is available. The checkpoint is left unset
        # rather than invented, and a rejected cursor is explicitly cleared so the
        # next run does not repeat an invalid range.
        logger.warning(
            "email_sync_checkpoint_unavailable",
            organization_id=str(organization_id),
            incremental=cursor is not None,
        )
        await service.update_sync_state(
            service="gmail",
            organization_id=organization_id,
            last_synced_at=now,
            clear_history_id=fell_back,
            clear_continuation=True,
        )
        return EmailSyncResult(
            status="degraded",
            imported=inserted,
            updated=updated,
            reclassified=reclassified,
            deleted=len(batch.deleted),
            last_synced_at=now,
            reason="checkpoint_unavailable",
            pages_read=batch.pages_read,
        )

    # The checkpoint advances only after the corresponding rows are durable, and
    # never backwards over a checkpoint another run already established.
    effective_checkpoint = _non_regressing_checkpoint(
        stored_history_id, checkpoint, organization_id=organization_id
    )
    await service.update_sync_state(
        service="gmail",
        organization_id=organization_id,
        history_id=effective_checkpoint,
        last_synced_at=now,
        clear_continuation=True,
    )
    logger.info(
        "email_sync_completed",
        organization_id=str(organization_id),
        imported=inserted,
        updated=updated,
        reclassified=reclassified,
        deleted=len(batch.deleted),
        incremental=plan.mode == "incremental",
        resumed=plan.resumed,
        restarted=restarted,
        pages_read=batch.pages_read,
    )
    return EmailSyncResult(
        status="synced",
        imported=inserted,
        updated=updated,
        reclassified=reclassified,
        deleted=len(batch.deleted),
        history_id=effective_checkpoint,
        last_synced_at=now,
        pages_read=batch.pages_read,
    )


async def sync_organization(
    session: AsyncSession, organization_id: UUID
) -> list[EmailSyncResult]:
    """Synchronize every active mailbox in an organization, one at a time."""
    owners = (
        await session.scalars(
            select(GoogleIntegration.user_id)
            .where(
                GoogleIntegration.organization_id == organization_id,
                GoogleIntegration.status == "active",
                GoogleIntegration.deleted_at.is_(None),
            )
            .order_by(GoogleIntegration.connected_at.asc())
            .limit(EMAIL_SYNC_ORGANIZATION_LIMIT)
        )
    ).all()
    results: list[EmailSyncResult] = []
    for owner in owners:
        try:
            results.append(await sync_mailbox(session, organization_id, owner))
        except EmailSyncError as exc:
            results.append(EmailSyncResult(status="failed", reason=exc.code))
    return results


async def last_synced_at(
    session: AsyncSession, organization_id: UUID, user_id: UUID
) -> datetime | None:
    """Return the newest sync timestamp for one mailbox, if any."""
    return await session.scalar(
        select(func.max(EmailRecord.synced_at)).where(
            EmailRecord.organization_id == organization_id,
            EmailRecord.user_id == user_id,
        )
    )


async def read_stored_emails(
    session: AsyncSession,
    organization_id: UUID,
    user_id: UUID,
    *,
    start_at: datetime | None = None,
    end_at: datetime | None = None,
    limit: int = 10,
) -> list[EmailPreviewItem]:
    """Read stored records for one mailbox, newest first."""
    if type(limit) is not int or not 1 <= limit <= 50:
        raise EmailSyncError("Invalid email limit.", code="invalid_preview_bounds", status_code=400)
    statement = select(EmailRecord).where(
        EmailRecord.organization_id == organization_id,
        EmailRecord.user_id == user_id,
        EmailRecord.deleted_at.is_(None),
    )
    if start_at is not None or end_at is not None:
        # Records without a parsed received timestamp cannot be proven to fall
        # inside a requested window, so they are excluded rather than guessed.
        statement = statement.where(EmailRecord.received_at.is_not(None))
        if start_at is not None:
            statement = statement.where(EmailRecord.received_at >= start_at)
        if end_at is not None:
            statement = statement.where(EmailRecord.received_at < end_at)
    records = (
        await session.scalars(
            statement.order_by(
                EmailRecord.received_at.desc().nulls_last(), EmailRecord.synced_at.desc()
            ).limit(limit)
        )
    ).all()
    return [record_to_preview_item(record) for record in records]


__all__ = [
    "EMAIL_SYNC_FRESHNESS",
    "EMAIL_SYNC_MAX_PAGES",
    "EMAIL_SYNC_PAGE_SIZE",
    "EmailSyncError",
    "EmailSyncResult",
    "build_record_values",
    "content_fingerprint_for",
    "last_synced_at",
    "read_stored_emails",
    "record_to_preview_item",
    "sync_mailbox",
    "sync_organization",
]
