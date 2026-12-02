"""Real registered jobs only. External writes and durable integration imports are absent."""

import asyncio
from datetime import UTC, datetime
from time import perf_counter
from typing import Any
from uuid import UUID, uuid4

import structlog
from arq import Retry
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError

from app.db.models import GoogleIntegration
from app.db.models.audit_event import AuditEvent
from app.domains.extraction import ExtractionError
from app.integrations.calendar_client import CalendarApiError, CalendarClient
from app.integrations.gmail_client import GmailApiError, GmailClient
from app.integrations.service import IntegrationError, IntegrationService
from app.observability.langfuse import observer
from app.services.background_jobs import mark_finished, mark_in_progress
from app.services.extraction import ExtractionService

logger = structlog.get_logger(__name__)
COMPLETION_EVENT = "background.extraction.completed"
GMAIL_SYNC_EVENT = "background.gmail.probe.completed"
CALENDAR_SYNC_EVENT = "background.calendar.probe.completed"
PROBE_MAX_PAGES = 20
PROBE_PAGE_SIZE = 100


class ExtractionJobFailed(RuntimeError):
    """Redacted terminal ARQ failure, never provider diagnostics or evidence."""


async def _mark_extraction_started(
    factory: Any,
    *,
    job_id: UUID,
    organization_id: UUID,
    workspace_id: UUID,
    user_id: UUID,
    attempt: int,
) -> bool:
    async with factory() as session:
        return await mark_in_progress(
            session,
            job_id=str(job_id),
            function_name="process_extraction",
            organization_id=organization_id,
            workspace_id=workspace_id,
            user_id=user_id,
            attempt=attempt,
        )


async def _mark_extraction_finished(
    factory: Any,
    *,
    job_id: UUID,
    organization_id: UUID,
    workspace_id: UUID,
    user_id: UUID,
    status: str,
    error_class: str | None = None,
) -> bool:
    async with factory() as session:
        return await mark_finished(
            session,
            job_id=str(job_id),
            function_name="process_extraction",
            organization_id=organization_id,
            workspace_id=workspace_id,
            user_id=user_id,
            status=status,
            error_class=error_class,
        )


def completion_result(
    receipt: Any,
    *,
    job_id: UUID,
    organization_id: UUID,
    actor: UUID,
    workspace: UUID,
    conversation: UUID,
) -> dict[str, Any]:
    details = receipt.details
    if (
        receipt.event_type != COMPLETION_EVENT
        or receipt.organization_id != organization_id
        or receipt.actor_user_id != actor
        or not isinstance(details, dict)
        or details.get("workspace_id") != str(workspace)
        or details.get("conversation_id") != str(conversation)
    ):
        raise ExtractionJobFailed("Extraction receipt scope does not match.")
    result = details.get("result")
    if (
        not isinstance(result, dict)
        or result.get("status") != "completed"
        or result.get("job_id") != str(job_id)
        or result.get("conversation_id") != str(conversation)
        or type(result.get("suggestion_count")) is not int
        or not 0 <= result["suggestion_count"] <= 50
        or not isinstance(result.get("completed_at"), str)
    ):
        raise ExtractionJobFailed("Extraction receipt is invalid.")
    try:
        completed_at = datetime.fromisoformat(result["completed_at"])
    except ValueError as exc:
        raise ExtractionJobFailed("Extraction receipt is invalid.") from exc
    if completed_at.tzinfo is None:
        raise ExtractionJobFailed("Extraction receipt is invalid.")
    return {
        key: result[key]
        for key in ("status", "job_id", "conversation_id", "suggestion_count", "completed_at")
    }


def _retry(ctx: dict[str, Any]) -> bool:
    attempt, maximum = ctx.get("job_try", 1), ctx.get("max_tries", 4)
    return type(attempt) is int and type(maximum) is int and 1 <= attempt < maximum <= 8


async def process_extraction(
    ctx: dict[str, Any], conversation_id: str, workspace_id: str, user_id: str
) -> dict[str, Any]:
    started = perf_counter()
    try:
        job_id, conversation, workspace, actor = (
            UUID(str(ctx["job_id"])),
            UUID(conversation_id),
            UUID(workspace_id),
            UUID(user_id),
        )
        factory = ctx["session_factory"]
        if not callable(factory):
            raise TypeError
    except (KeyError, TypeError, ValueError):
        raise ExtractionJobFailed("Invalid extraction job context.") from None
    authorized: Any | None = None
    try:
        async with asyncio.timeout(55.0):
            async with factory() as session:
                service = ExtractionService(
                    session,
                    actor,
                    gateway=ctx.get("gateway"),
                    commit_on_write=False,
                    request_id=str(job_id),
                )
                authorized = await service.validate_request(conversation, workspace)
                try:
                    started_record = await _mark_extraction_started(
                        factory,
                        job_id=job_id,
                        organization_id=authorized.organization_id,
                        workspace_id=workspace,
                        user_id=actor,
                        attempt=ctx.get("job_try", 1),
                    )
                except Exception as tracking_error:
                    logger.warning(
                        "extraction_job_start_record_unavailable",
                        job_id=str(job_id),
                        exception_type=type(tracking_error).__name__,
                    )
                    started_record = True
                lock_key = int.from_bytes(job_id.bytes[:8], "big", signed=True)
                acquired = await session.scalar(select(func.pg_try_advisory_xact_lock(lock_key)))
                if not acquired:
                    if _retry(ctx):
                        raise Retry(defer=1)
                    raise ExtractionJobFailed("Extraction is already running.")
                receipt = await session.get(AuditEvent, job_id)
                if receipt is not None:
                    result = completion_result(
                        receipt,
                        job_id=job_id,
                        organization_id=authorized.organization_id,
                        actor=actor,
                        workspace=workspace,
                        conversation=conversation,
                    )
                    try:
                        await _mark_extraction_finished(
                            factory,
                            job_id=job_id,
                            organization_id=authorized.organization_id,
                            workspace_id=workspace,
                            user_id=actor,
                            status="succeeded",
                        )
                    except Exception as tracking_error:
                        logger.warning(
                            "extraction_job_terminal_record_unavailable",
                            job_id=str(job_id),
                            exception_type=type(tracking_error).__name__,
                        )
                    return result
                if not started_record:
                    raise ExtractionJobFailed("Extraction job is no longer active.")
                suggestions = await service.extract_suggestions(conversation, workspace)
                if len(suggestions) > 50:
                    raise ExtractionJobFailed("Extraction exceeded its result bound.")
                result = {
                    "status": "completed",
                    "job_id": str(job_id),
                    "conversation_id": str(conversation),
                    "suggestion_count": len(suggestions),
                    "completed_at": datetime.now(UTC).isoformat(),
                }
                session.add(
                    AuditEvent(
                        id=job_id,
                        organization_id=authorized.organization_id,
                        actor_user_id=actor,
                        event_type=COMPLETION_EVENT,
                        target_type="background_job",
                        target_id=str(job_id),
                        details={
                            "workspace_id": str(workspace),
                            "conversation_id": str(conversation),
                            "result": result,
                        },
                    )
                )
                await session.commit()
                try:
                    await _mark_extraction_finished(
                        factory,
                        job_id=job_id,
                        organization_id=authorized.organization_id,
                        workspace_id=workspace,
                        user_id=actor,
                        status="succeeded",
                    )
                except Exception as tracking_error:
                    logger.warning(
                        "extraction_job_terminal_record_unavailable",
                        job_id=str(job_id),
                        exception_type=type(tracking_error).__name__,
                    )
                logger.info(
                    "extraction_job_completed",
                    job_id=str(job_id),
                    organization_id=str(authorized.organization_id),
                    suggestion_count=len(suggestions),
                    duration_ms=(perf_counter() - started) * 1000,
                )
                observer.record_workflow_step(
                    trace_id=job_id.hex,
                    workflow="extraction",
                    step="job_completed",
                    output_metadata={
                        "job_id": str(job_id),
                        "request_id": str(job_id),
                        "organization_id": str(authorized.organization_id),
                        "workspace_id": str(workspace),
                        "user_id": str(actor),
                        "suggestion_count": len(suggestions),
                    },
                )
                return result
    except Retry:
        raise
    except (SQLAlchemyError, ExtractionError, TimeoutError) as exc:
        retryable = isinstance(exc, (SQLAlchemyError, TimeoutError)) or getattr(
            exc, "status_code", None
        ) in {502, 503}
        logger.warning(
            "extraction_job_failed",
            job_id=str(job_id),
            exception_type=type(exc).__name__,
            retryable=retryable,
        )
        if retryable and _retry(ctx):
            raise Retry(defer=min(60, 2 ** (ctx.get("job_try", 1) - 1))) from None
        if authorized is not None:
            try:
                await _mark_extraction_finished(
                    factory,
                    job_id=job_id,
                    organization_id=authorized.organization_id,
                    workspace_id=workspace,
                    user_id=actor,
                    status="failed",
                    error_class=type(exc).__name__,
                )
            except Exception as tracking_error:
                logger.warning(
                    "extraction_job_terminal_record_unavailable",
                    job_id=str(job_id),
                    exception_type=type(tracking_error).__name__,
                )
        raise ExtractionJobFailed("Extraction job was unavailable or rejected.") from None
    except Exception as exc:
        logger.error(
            "extraction_job_unexpected_failure",
            job_id=str(job_id),
            exception_type=type(exc).__name__,
        )
        if authorized is not None:
            try:
                await _mark_extraction_finished(
                    factory,
                    job_id=job_id,
                    organization_id=authorized.organization_id,
                    workspace_id=workspace,
                    user_id=actor,
                    status="failed",
                    error_class=type(exc).__name__,
                )
            except Exception as tracking_error:
                logger.warning(
                    "extraction_job_terminal_record_unavailable",
                    job_id=str(job_id),
                    exception_type=type(tracking_error).__name__,
                )
        raise ExtractionJobFailed("Extraction job failed.") from None


def _read_probe(client: Any, service: str, cursor: str | None) -> dict[str, Any]:
    page_token: str | None = None
    seen_tokens: set[str] = set()
    seen: set[str] = set()
    deleted: set[str] = set()
    started = perf_counter()
    for page_number in range(PROBE_MAX_PAGES):
        if perf_counter() - started > 30:
            raise TimeoutError("Integration probe deadline exceeded.")
        if service == "gmail":
            data = client.list_messages(
                max_results=PROBE_PAGE_SIZE, page_token=page_token, history_id=cursor
            )
            records = data.get("messages", [])
            removals = data.get("deleted_message_ids", [])
        else:
            # Incremental Calendar queries must not carry timeMin/timeMax. Full
            # probes also remain unbounded by date so pagination is consistent.
            data = client.list_events(
                max_results=PROBE_PAGE_SIZE, page_token=page_token, sync_token=cursor
            )
            records = data.get("items", [])
            removals = (
                [
                    record.get("id")
                    for record in records
                    if isinstance(record, dict) and record.get("status") == "cancelled"
                ]
                if isinstance(records, list)
                else []
            )
        if (
            not isinstance(records, list)
            or len(records) > PROBE_PAGE_SIZE
            or not isinstance(removals, list)
            or len(removals) > 2000
        ):
            raise ValueError("Invalid integration probe response.")
        for record in records:
            identifier = record.get("id") if isinstance(record, dict) else None
            if not isinstance(identifier, str) or not identifier or len(identifier) > 256:
                raise ValueError("Invalid integration probe record.")
            seen.add(identifier)
        for identifier in removals:
            if not isinstance(identifier, str) or len(identifier) > 256:
                raise ValueError("Invalid integration probe deletion.")
            deleted.add(identifier)
        next_token = data.get("next_page_token")
        if not next_token:
            return {
                "record_count": len(seen - deleted),
                "deleted_count": len(deleted),
                "pages": page_number + 1,
                "pagination_complete": True,
            }
        if not isinstance(next_token, str) or len(next_token) > 2048 or next_token in seen_tokens:
            raise ValueError("Invalid integration pagination.")
        seen_tokens.add(next_token)
        page_token = next_token
    return {
        "record_count": len(seen - deleted),
        "deleted_count": len(deleted),
        "pages": PROBE_MAX_PAGES,
        "pagination_complete": False,
    }


async def _probe_integration(
    ctx: dict[str, Any], user_id: str, organization_id: str | None, service_name: str
) -> dict[str, Any]:
    supplied_org = organization_id if organization_id is not None else ctx.get("organization_id")
    if supplied_org is None:
        return {
            "status": "skipped",
            "service": service_name,
            "reason": "organization_required",
            "imported": False,
        }
    try:
        actor, organization = UUID(user_id), UUID(str(supplied_org))
        if (
            ctx.get("organization_id") is not None
            and UUID(str(ctx["organization_id"])) != organization
        ):
            raise ValueError
        factory = ctx["session_factory"]
        if not callable(factory):
            raise TypeError
    except (TypeError, ValueError, KeyError):
        raise ExtractionJobFailed("Invalid integration job scope.") from None
    job_id = str(ctx.get("job_id") or uuid4())
    client: Any = None
    try:
        async with asyncio.timeout(45.0):
            async with factory() as session:
                service = IntegrationService(session, actor)
                integration = await service.get_integration(organization, lock=True)
                if integration is None or integration.status != "active":
                    return {
                        "status": "skipped",
                        "service": service_name,
                        "reason": "no_active_integration",
                        "imported": False,
                    }
                if integration.user_id != actor or integration.organization_id != organization:
                    raise ExtractionJobFailed("Integration job scope does not match.")
                state = await service.get_sync_state(service_name, organization, lock=True)
                cursor = getattr(
                    state, "history_id" if service_name == "gmail" else "sync_token", None
                )
                credentials = await service.get_credentials(organization)
                if credentials is None:
                    return {
                        "status": "skipped",
                        "service": service_name,
                        "reason": "credentials_unavailable",
                        "imported": False,
                    }
                required_scope = "https://www.googleapis.com/auth/" + (
                    "gmail.readonly" if service_name == "gmail" else "calendar.readonly"
                )
                if required_scope not in (credentials.scopes or []):
                    return {
                        "status": "skipped",
                        "service": service_name,
                        "reason": "read_only_scope_required",
                        "imported": False,
                    }
                client_type = GmailClient if service_name == "gmail" else CalendarClient
                client = client_type(
                    credentials.token or "",
                    credentials.refresh_token,
                    service.fernet,
                    credentials=credentials,
                )
                try:
                    summary = await asyncio.to_thread(_read_probe, client, service_name, cursor)
                except (GmailApiError, CalendarApiError) as exc:
                    invalid_cursor = cursor is not None and (
                        (service_name == "gmail" and exc.status_code == 404)
                        or (service_name == "calendar" and exc.code == "sync_token_invalid")
                    )
                    if not invalid_cursor:
                        raise
                    await service.update_sync_state(
                        service=service_name,
                        organization_id=organization,
                        clear_history_id=service_name == "gmail",
                        clear_sync_token=service_name == "calendar",
                    )
                    summary = await asyncio.to_thread(_read_probe, client, service_name, None)
                # Reads are not an import. Never advance provider cursors or
                # freshness until authoritative mail/event rows are durably stored.
                result = {
                    "status": "probed",
                    "service": service_name,
                    "imported": False,
                    "reason": "durable_import_unavailable",
                    **summary,
                }
                session.add(
                    AuditEvent(
                        organization_id=organization,
                        actor_user_id=actor,
                        event_type=GMAIL_SYNC_EVENT
                        if service_name == "gmail"
                        else CALENDAR_SYNC_EVENT,
                        target_type="google_integration",
                        target_id=str(integration.id),
                        details={"job_id": job_id, **result},
                    )
                )
                await session.commit()
                observer.record_workflow_step(
                    trace_id=job_id,
                    workflow="integration_probe",
                    step="read_completed",
                    output_metadata={
                        "job_id": job_id,
                        "organization_id": str(organization),
                        "user_id": str(actor),
                        "item_count": summary["record_count"],
                    },
                )
                return result
    except (
        SQLAlchemyError,
        GmailApiError,
        CalendarApiError,
        IntegrationError,
        TimeoutError,
    ) as exc:
        retryable = isinstance(exc, (SQLAlchemyError, TimeoutError)) or getattr(
            exc, "status_code", 0
        ) in {429, 500, 502, 503, 504}
        logger.warning(
            "integration_probe_failed",
            job_id=job_id,
            service=service_name,
            exception_type=type(exc).__name__,
            retryable=retryable,
        )
        if retryable and _retry(ctx):
            raise Retry(defer=min(60, 2 ** (ctx.get("job_try", 1) - 1))) from None
        raise ExtractionJobFailed("Integration probe was unavailable or rejected.") from None
    except Exception as exc:
        logger.warning(
            "integration_probe_failed",
            job_id=job_id,
            service=service_name,
            exception_type=type(exc).__name__,
        )
        raise ExtractionJobFailed("Integration probe failed.") from None
    finally:
        if client is not None:
            try:
                async with asyncio.timeout(2.0):
                    await asyncio.to_thread(client.close)
            except Exception as exc:
                logger.warning(
                    "integration_probe_cleanup_failed", exception_type=type(exc).__name__
                )


async def sync_gmail_job(
    ctx: dict[str, Any], user_id: str, organization_id: str | None = None
) -> dict[str, Any]:
    return await _probe_integration(ctx, user_id, organization_id, "gmail")


EMAIL_SYNC_EVENT = "background.email_sync.completed"


def _email_sync_factory(ctx: dict[str, Any]) -> Any:
    factory = ctx.get("session_factory")
    if not callable(factory):
        raise TypeError
    return factory


async def sync_email_records_job(
    ctx: dict[str, Any], organization_id: str
) -> dict[str, Any]:
    """Synchronize durable email records for one organization.

    Organization-scoped and bounded: only counts are returned, never message
    content or provider diagnostics.
    """
    from app.services.email_sync import sync_organization

    try:
        organization = UUID(str(organization_id))
        factory = _email_sync_factory(ctx)
    except (KeyError, TypeError, ValueError):
        raise ExtractionJobFailed("Invalid email sync job scope.") from None
    job_id = str(ctx.get("job_id") or uuid4())
    try:
        async with asyncio.timeout(60.0):
            async with factory() as session:
                results = await sync_organization(session, organization)
                session.add(
                    AuditEvent(
                        organization_id=organization,
                        event_type=EMAIL_SYNC_EVENT,
                        target_type="google_integration",
                        target_id=str(organization),
                        details={
                            "job_id": job_id,
                            "mailboxes": len(results),
                            "synced": sum(1 for item in results if item.status == "synced"),
                            "failed": sum(1 for item in results if item.status == "failed"),
                        },
                    )
                )
                await session.commit()
    except (SQLAlchemyError, TimeoutError) as exc:
        logger.warning(
            "email_sync_job_failed",
            job_id=job_id,
            exception_type=type(exc).__name__,
        )
        if _retry(ctx):
            raise Retry(defer=min(60, 2 ** (ctx.get("job_try", 1) - 1))) from None
        raise ExtractionJobFailed("Email synchronization was unavailable.") from None
    return {
        "status": "synced",
        "organization_id": str(organization),
        "mailboxes": len(results),
        "synced": sum(1 for item in results if item.status == "synced"),
        "failed": sum(1 for item in results if item.status == "failed"),
    }


async def sync_all_email_records(ctx: dict[str, Any]) -> dict[str, Any]:
    """Conservative periodic sweep over organizations with an active integration.

    Registered as an ordinary ARQ cron entry; removing that entry disables the
    periodic behaviour without affecting the on-demand read path.
    """
    from app.services.email_sync import EMAIL_SYNC_ORGANIZATION_LIMIT, sync_organization

    try:
        factory = _email_sync_factory(ctx)
    except (KeyError, TypeError, ValueError):
        raise ExtractionJobFailed("Invalid email sync job scope.") from None
    job_id = str(ctx.get("job_id") or uuid4())
    try:
        async with factory() as session:
            organizations = (
                await session.scalars(
                    select(GoogleIntegration.organization_id)
                    .where(
                        GoogleIntegration.status == "active",
                        GoogleIntegration.deleted_at.is_(None),
                    )
                    .distinct()
                    .limit(EMAIL_SYNC_ORGANIZATION_LIMIT)
                )
            ).all()
        synced = failed = 0
        for organization in organizations:
            async with factory() as session:
                results = await sync_organization(session, organization)
            synced += sum(1 for item in results if item.status == "synced")
            failed += sum(1 for item in results if item.status == "failed")
    except (SQLAlchemyError, TimeoutError) as exc:
        logger.warning(
            "email_sync_sweep_failed",
            job_id=job_id,
            exception_type=type(exc).__name__,
        )
        if _retry(ctx):
            raise Retry(defer=min(120, 2 ** (ctx.get("job_try", 1) - 1))) from None
        raise ExtractionJobFailed("Email synchronization sweep was unavailable.") from None
    logger.info(
        "email_sync_sweep_completed",
        job_id=job_id,
        organizations=len(organizations),
        synced=synced,
        failed=failed,
    )
    return {
        "status": "completed",
        "organizations": len(organizations),
        "synced": synced,
        "failed": failed,
    }


async def sync_calendar_job(
    ctx: dict[str, Any], user_id: str, organization_id: str | None = None
) -> dict[str, Any]:
    return await _probe_integration(ctx, user_id, organization_id, "calendar")
