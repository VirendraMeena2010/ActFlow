"""Executable handlers for consequential tools.

A handler is only ever invoked by :class:`app.services.action_execution.ActionExecutionService`
after the backend has validated an explicit user approval bound to the exact
parameters being executed. Handlers perform the real provider call and report a
structured outcome.

Rules enforced here:

* No handler reports success without a provider-identifiable reference.
* Provider failures are classified (retryable, reauthorization required,
  uncertain outcome) rather than swallowed or converted into success.
* Input parameters are validated with Pydantic before any provider call.
* Every provider call has a bounded timeout.
"""

from __future__ import annotations

import asyncio
import base64
from dataclasses import dataclass, field
from datetime import datetime
from email.message import EmailMessage
from email.utils import format_datetime
from typing import Any, Protocol
from uuid import UUID

import structlog
from email_validator import EmailNotValidError, validate_email
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from app.integrations.calendar_client import CalendarApiError, CalendarClient
from app.integrations.gmail_client import GmailApiError, GmailClient
from app.integrations.service import IntegrationError, IntegrationService

logger = structlog.get_logger(__name__)

DEFAULT_TOOL_TIMEOUT_SECONDS = 30.0

# Tool identities. These are the only action types the backend will execute.
GMAIL_SEND_EMAIL = "gmail.send_email"
GMAIL_CREATE_DRAFT = "gmail.create_draft"
CALENDAR_CREATE_EVENT = "calendar.create_event"
CALENDAR_UPDATE_EVENT = "calendar.update_event"
CALENDAR_CANCEL_EVENT = "calendar.cancel_event"

BUILTIN_TOOL_IDENTITIES = (
    GMAIL_SEND_EMAIL,
    GMAIL_CREATE_DRAFT,
    CALENDAR_CREATE_EVENT,
    CALENDAR_UPDATE_EVENT,
    CALENDAR_CANCEL_EVENT,
)


class ToolExecutionError(RuntimeError):
    """A provider or validation failure during tool execution.

    ``uncertain`` marks an outcome where the provider may have applied the
    side effect but the result could not be confirmed (for example a timeout).
    Such an outcome must be reconciled, never retried blindly.
    """

    def __init__(
        self,
        message: str,
        *,
        code: str = "execution_failed",
        retryable: bool = False,
        uncertain: bool = False,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.retryable = retryable
        self.uncertain = uncertain


@dataclass(frozen=True)
class ToolExecutionContext:
    """Authorized context for one tool execution."""

    session: AsyncSession
    user_id: UUID
    organization_id: UUID
    workspace_id: UUID | None
    idempotency_key: str


@dataclass(frozen=True)
class ToolExecutionResult:
    """Confirmed provider outcome for a tool execution."""

    provider_reference: str
    details: dict[str, Any] = field(default_factory=dict)


class ToolHandler(Protocol):
    """Callable that executes one approved tool action."""

    async def __call__(
        self, context: ToolExecutionContext, parameters: dict[str, Any]
    ) -> ToolExecutionResult: ...


def _validate_email_address(value: str) -> str:
    try:
        validated = validate_email(value, check_deliverability=False)
    except EmailNotValidError as exc:
        raise ValueError(f"Invalid email address: {value}") from exc
    return validated.normalized


class _EmailParameters(BaseModel):
    """Common, validated parameters for Gmail compose operations."""

    model_config = ConfigDict(extra="forbid")

    to: list[str] = Field(min_length=1, max_length=50)
    subject: str = Field(min_length=1, max_length=300)
    body: str = Field(min_length=1, max_length=50_000)
    cc: list[str] = Field(default_factory=list, max_length=50)
    bcc: list[str] = Field(default_factory=list, max_length=50)
    reply_to_message_id: str | None = Field(default=None, max_length=255)
    thread_id: str | None = Field(default=None, max_length=255)

    @field_validator("to", "cc", "bcc")
    @classmethod
    def _validate_recipients(cls, values: list[str]) -> list[str]:
        return [_validate_email_address(value) for value in values]


class SendEmailParameters(_EmailParameters):
    """Parameters for ``gmail.send_email``."""


class CreateDraftParameters(_EmailParameters):
    """Parameters for ``gmail.create_draft``."""


def _require_aware(value: datetime, field_name: str) -> datetime:
    if value.tzinfo is None:
        raise ValueError(f"{field_name} must include a timezone offset")
    return value


class CreateCalendarEventParameters(BaseModel):
    """Parameters for ``calendar.create_event``."""

    model_config = ConfigDict(extra="forbid")

    summary: str = Field(min_length=1, max_length=300)
    start: datetime
    end: datetime
    timezone: str = Field(default="UTC", min_length=1, max_length=64)
    description: str | None = Field(default=None, max_length=10_000)
    location: str | None = Field(default=None, max_length=500)
    attendees: list[str] = Field(default_factory=list, max_length=50)
    calendar_id: str = Field(default="primary", min_length=1, max_length=255)

    @field_validator("start", "end")
    @classmethod
    def _validate_times(cls, value: datetime, info: Any) -> datetime:
        return _require_aware(value, str(info.field_name))

    @field_validator("attendees")
    @classmethod
    def _validate_attendees(cls, values: list[str]) -> list[str]:
        return [_validate_email_address(value) for value in values]


class UpdateCalendarEventParameters(BaseModel):
    """Parameters for ``calendar.update_event``."""

    model_config = ConfigDict(extra="forbid")

    event_id: str = Field(min_length=1, max_length=1024)
    calendar_id: str = Field(default="primary", min_length=1, max_length=255)
    summary: str | None = Field(default=None, min_length=1, max_length=300)
    start: datetime | None = None
    end: datetime | None = None
    timezone: str | None = Field(default=None, min_length=1, max_length=64)
    description: str | None = Field(default=None, max_length=10_000)
    location: str | None = Field(default=None, max_length=500)
    attendees: list[str] | None = Field(default=None, max_length=50)


class CancelCalendarEventParameters(BaseModel):
    """Parameters for ``calendar.cancel_event``."""

    model_config = ConfigDict(extra="forbid")

    event_id: str = Field(min_length=1, max_length=1024)
    calendar_id: str = Field(default="primary", min_length=1, max_length=255)


def _parse[ModelT: BaseModel](
    model: type[ModelT], parameters: dict[str, Any]
) -> ModelT:
    try:
        return model.model_validate(parameters)
    except ValidationError as exc:
        first = exc.errors()[0]
        location = ".".join(str(part) for part in first.get("loc", ())) or "parameters"
        message = str(first.get("msg", "invalid value"))
        raise ToolExecutionError(
            f"Invalid action parameters ({location}): {message}",
            code="invalid_action_parameters",
        ) from None


def _build_raw_message(
    *,
    parameters: _EmailParameters,
    idempotency_key: str,
    in_reply_to: str | None,
) -> str:
    message = EmailMessage()
    message["To"] = ", ".join(parameters.to)
    if parameters.cc:
        message["Cc"] = ", ".join(parameters.cc)
    if parameters.bcc:
        message["Bcc"] = ", ".join(parameters.bcc)
    # The From header is intentionally omitted: Gmail sets it from the
    # authenticated account, so ActFlow never claims an unverified sender.
    message["Subject"] = parameters.subject
    message["Date"] = format_datetime(datetime.now().astimezone())
    # Deterministic Message-ID makes a duplicated send detectable by the provider
    # and by later reconciliation.
    message["Message-ID"] = f"<actflow-{idempotency_key}@actflow.invalid>"
    if in_reply_to:
        message["In-Reply-To"] = in_reply_to
        message["References"] = in_reply_to
    message.set_content(parameters.body)
    return base64.urlsafe_b64encode(message.as_bytes()).decode("ascii")


def _classify_gmail_error(exc: GmailApiError) -> ToolExecutionError:
    status = exc.status_code
    if exc.code == "reauthorization_required" or status == 401:
        return ToolExecutionError(
            "Reconnect Google to restore Gmail access.",
            code="reauthorization_required",
        )
    if status == 403:
        return ToolExecutionError(
            "The connected Google account has not granted permission for this Gmail action.",
            code="insufficient_permission",
        )
    if status == 429:
        return ToolExecutionError(
            "Gmail rate limit reached. Retry later.",
            code="provider_rate_limited",
            retryable=True,
        )
    if status is not None and status >= 500:
        return ToolExecutionError(
            "Gmail is temporarily unavailable.",
            code="provider_unavailable",
            retryable=True,
        )
    return ToolExecutionError("Gmail rejected the request.", code="provider_error")


def _classify_calendar_error(exc: CalendarApiError) -> ToolExecutionError:
    status = exc.status_code
    if exc.code == "reauthorization_required" or status == 401:
        return ToolExecutionError(
            "Reconnect Google to restore Calendar access.",
            code="reauthorization_required",
        )
    if status == 403:
        return ToolExecutionError(
            "The connected Google account has not granted permission for this Calendar action.",
            code="insufficient_permission",
        )
    if status == 404:
        return ToolExecutionError("Calendar event not found.", code="event_not_found")
    if status == 429:
        return ToolExecutionError(
            "Calendar rate limit reached. Retry later.",
            code="provider_rate_limited",
            retryable=True,
        )
    if status is not None and status >= 500:
        return ToolExecutionError(
            "Google Calendar is temporarily unavailable.",
            code="provider_unavailable",
            retryable=True,
        )
    return ToolExecutionError("Calendar rejected the request.", code="provider_error")


async def _gmail_client(
    context: ToolExecutionContext,
) -> GmailClient:
    service = IntegrationService(context.session, context.user_id)
    try:
        credentials = await service.get_credentials(context.organization_id)
    except IntegrationError as exc:
        raise ToolExecutionError(str(exc), code=exc.code) from None
    if credentials is None or not credentials.token:
        raise ToolExecutionError(
            "Google account is not connected.",
            code="integration_not_connected",
        )
    return GmailClient(
        access_token=credentials.token,
        refresh_token=credentials.refresh_token,
        fernet=service.fernet,
        credentials=credentials,
        token_expires_at=credentials.expiry,
    )


async def _calendar_client(
    context: ToolExecutionContext,
) -> CalendarClient:
    service = IntegrationService(context.session, context.user_id)
    try:
        credentials = await service.get_credentials(context.organization_id)
    except IntegrationError as exc:
        raise ToolExecutionError(str(exc), code=exc.code) from None
    if credentials is None or not credentials.token:
        raise ToolExecutionError(
            "Google account is not connected.",
            code="integration_not_connected",
        )
    return CalendarClient(
        access_token=credentials.token,
        refresh_token=credentials.refresh_token,
        fernet=service.fernet,
        credentials=credentials,
        token_expires_at=credentials.expiry,
    )


async def send_email(
    context: ToolExecutionContext, parameters: dict[str, Any]
) -> ToolExecutionResult:
    """Send an email through Gmail for an explicitly approved proposal."""
    parsed = _parse(SendEmailParameters, parameters)
    client = await _gmail_client(context)
    raw = _build_raw_message(
        parameters=parsed,
        idempotency_key=context.idempotency_key,
        in_reply_to=parsed.reply_to_message_id,
    )
    try:
        result = await asyncio.wait_for(
            asyncio.to_thread(client.send_message, raw, thread_id=parsed.thread_id),
            timeout=DEFAULT_TOOL_TIMEOUT_SECONDS,
        )
    except TimeoutError:
        raise ToolExecutionError(
            "Gmail did not confirm the send in time. The message may have been sent; "
            "reconcile before retrying.",
            code="execution_timeout",
            uncertain=True,
        ) from None
    except GmailApiError as exc:
        raise _classify_gmail_error(exc) from None
    finally:
        client.close()

    message_id = str(result.get("id") or "")
    if not message_id:
        raise ToolExecutionError(
            "Gmail returned no message reference; the outcome is unconfirmed.",
            code="unconfirmed_provider_result",
            uncertain=True,
        )
    return ToolExecutionResult(
        provider_reference=message_id,
        details={
            "message_id": message_id,
            "thread_id": result.get("thread_id"),
            "recipients": parsed.to,
        },
    )


async def create_draft(
    context: ToolExecutionContext, parameters: dict[str, Any]
) -> ToolExecutionResult:
    """Create a Gmail draft. Draft creation never sends the message."""
    parsed = _parse(CreateDraftParameters, parameters)
    client = await _gmail_client(context)
    raw = _build_raw_message(
        parameters=parsed,
        idempotency_key=context.idempotency_key,
        in_reply_to=parsed.reply_to_message_id,
    )
    try:
        result = await asyncio.wait_for(
            asyncio.to_thread(client.create_draft, raw, thread_id=parsed.thread_id),
            timeout=DEFAULT_TOOL_TIMEOUT_SECONDS,
        )
    except TimeoutError:
        raise ToolExecutionError(
            "Gmail did not confirm draft creation in time.",
            code="execution_timeout",
            uncertain=True,
        ) from None
    except GmailApiError as exc:
        raise _classify_gmail_error(exc) from None
    finally:
        client.close()

    draft_id = str(result.get("id") or "")
    if not draft_id:
        raise ToolExecutionError(
            "Gmail returned no draft reference.",
            code="unconfirmed_provider_result",
            uncertain=True,
        )
    return ToolExecutionResult(
        provider_reference=draft_id,
        details={
            "draft_id": draft_id,
            "message_id": result.get("message_id"),
            "thread_id": result.get("thread_id"),
        },
    )


async def create_calendar_event(
    context: ToolExecutionContext, parameters: dict[str, Any]
) -> ToolExecutionResult:
    """Create a Google Calendar event after explicit approval."""
    parsed = _parse(CreateCalendarEventParameters, parameters)
    if parsed.end <= parsed.start:
        raise ToolExecutionError(
            "Calendar event end must be after its start.",
            code="invalid_action_parameters",
        )
    body: dict[str, Any] = {
        "summary": parsed.summary,
        "start": {"dateTime": parsed.start.isoformat(), "timeZone": parsed.timezone},
        "end": {"dateTime": parsed.end.isoformat(), "timeZone": parsed.timezone},
    }
    if parsed.description:
        body["description"] = parsed.description
    if parsed.location:
        body["location"] = parsed.location
    if parsed.attendees:
        body["attendees"] = [{"email": address} for address in parsed.attendees]

    client = await _calendar_client(context)
    try:
        result = await asyncio.wait_for(
            asyncio.to_thread(client.create_event, body, calendar_id=parsed.calendar_id),
            timeout=DEFAULT_TOOL_TIMEOUT_SECONDS,
        )
    except TimeoutError:
        raise ToolExecutionError(
            "Google Calendar did not confirm event creation in time. Reconcile before retrying.",
            code="execution_timeout",
            uncertain=True,
        ) from None
    except CalendarApiError as exc:
        raise _classify_calendar_error(exc) from None
    finally:
        client.close()

    event_id = str(result.get("id") or "")
    if not event_id:
        raise ToolExecutionError(
            "Calendar returned no event reference.",
            code="unconfirmed_provider_result",
            uncertain=True,
        )
    return ToolExecutionResult(
        provider_reference=event_id,
        details={
            "event_id": event_id,
            "html_link": result.get("html_link"),
            "summary": result.get("summary"),
        },
    )


async def update_calendar_event(
    context: ToolExecutionContext, parameters: dict[str, Any]
) -> ToolExecutionResult:
    """Update an existing Google Calendar event after explicit approval."""
    parsed = _parse(UpdateCalendarEventParameters, parameters)
    body: dict[str, Any] = {}
    def _event_time(value: datetime) -> dict[str, str]:
        # Google rejects an explicit null timeZone; omitting it keeps the
        # calendar's own default for a partially updated event.
        payload = {"dateTime": value.isoformat()}
        if parsed.timezone:
            payload["timeZone"] = parsed.timezone
        return payload

    if parsed.summary is not None:
        body["summary"] = parsed.summary
    if parsed.start is not None:
        body["start"] = _event_time(_require_aware(parsed.start, "start"))
    if parsed.end is not None:
        body["end"] = _event_time(_require_aware(parsed.end, "end"))
    if parsed.description is not None:
        body["description"] = parsed.description
    if parsed.location is not None:
        body["location"] = parsed.location
    if parsed.attendees is not None:
        body["attendees"] = [
            {"email": _validate_email_address(address)} for address in parsed.attendees
        ]
    if not body:
        raise ToolExecutionError(
            "No calendar event fields were supplied to update.",
            code="invalid_action_parameters",
        )

    client = await _calendar_client(context)
    try:
        result = await asyncio.wait_for(
            asyncio.to_thread(
                client.update_event,
                parsed.event_id,
                body,
                calendar_id=parsed.calendar_id,
            ),
            timeout=DEFAULT_TOOL_TIMEOUT_SECONDS,
        )
    except TimeoutError:
        raise ToolExecutionError(
            "Google Calendar did not confirm the update in time. Reconcile before retrying.",
            code="execution_timeout",
            uncertain=True,
        ) from None
    except CalendarApiError as exc:
        raise _classify_calendar_error(exc) from None
    finally:
        client.close()

    event_id = str(result.get("id") or "")
    if not event_id:
        raise ToolExecutionError(
            "Calendar returned no event reference for the update.",
            code="unconfirmed_provider_result",
            uncertain=True,
        )
    return ToolExecutionResult(
        provider_reference=event_id,
        details={"event_id": event_id, "updated": result.get("updated")},
    )


async def cancel_calendar_event(
    context: ToolExecutionContext, parameters: dict[str, Any]
) -> ToolExecutionResult:
    """Cancel (delete) a Google Calendar event after explicit approval."""
    parsed = _parse(CancelCalendarEventParameters, parameters)
    client = await _calendar_client(context)
    try:
        await asyncio.wait_for(
            asyncio.to_thread(
                client.cancel_event,
                parsed.event_id,
                calendar_id=parsed.calendar_id,
            ),
            timeout=DEFAULT_TOOL_TIMEOUT_SECONDS,
        )
    except TimeoutError:
        raise ToolExecutionError(
            "Google Calendar did not confirm cancellation in time. Reconcile before retrying.",
            code="execution_timeout",
            uncertain=True,
        ) from None
    except CalendarApiError as exc:
        raise _classify_calendar_error(exc) from None
    finally:
        client.close()
    return ToolExecutionResult(
        provider_reference=parsed.event_id,
        details={"event_id": parsed.event_id, "cancelled": True},
    )


_HANDLERS: dict[str, ToolHandler] = {
    GMAIL_SEND_EMAIL: send_email,
    GMAIL_CREATE_DRAFT: create_draft,
    CALENDAR_CREATE_EVENT: create_calendar_event,
    CALENDAR_UPDATE_EVENT: update_calendar_event,
    CALENDAR_CANCEL_EVENT: cancel_calendar_event,
}


def get_handler(identity: str) -> ToolHandler | None:
    """Return the execution handler for a tool identity, if one exists."""
    return _HANDLERS.get(identity)


def registered_handlers() -> tuple[str, ...]:
    """Return the identities that have a real execution handler."""
    return tuple(sorted(_HANDLERS))


__all__ = [
    "BUILTIN_TOOL_IDENTITIES",
    "CALENDAR_CANCEL_EVENT",
    "CALENDAR_CREATE_EVENT",
    "CALENDAR_UPDATE_EVENT",
    "GMAIL_CREATE_DRAFT",
    "GMAIL_SEND_EMAIL",
    "ToolExecutionContext",
    "ToolExecutionError",
    "ToolExecutionResult",
    "ToolHandler",
    "get_handler",
    "registered_handlers",
]
