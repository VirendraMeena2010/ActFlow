"""Unit tests for the tool execution layer.

These exercise validation, provider-error classification and uncertain-outcome
handling without any network access; the Google clients are replaced with
in-memory fakes.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import Mock
from uuid import UUID, uuid4

import pytest

from app.integrations.calendar_client import CalendarApiError
from app.integrations.gmail_client import GmailApiError
from app.tools import handlers
from app.tools.builtin import (
    CALENDAR_CANCEL_EVENT,
    CALENDAR_CREATE_EVENT,
    CALENDAR_UPDATE_EVENT,
    GMAIL_CREATE_DRAFT,
    GMAIL_SEND_EMAIL,
)
from app.tools.handlers import (
    ToolExecutionContext,
    ToolExecutionError,
    _classify_calendar_error,
    _classify_gmail_error,
    create_draft,
    get_handler,
    registered_handlers,
    send_email,
)


def _context() -> ToolExecutionContext:
    return ToolExecutionContext(
        session=Mock(),
        user_id=uuid4(),
        organization_id=uuid4(),
        workspace_id=None,
        idempotency_key="idem-key-1",
    )


def _params(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "to": ["recipient@example.com"],
        "subject": "Weekly update",
        "body": "Here is the update.",
    }
    payload.update(overrides)
    return payload


def _install_client(monkeypatch: pytest.MonkeyPatch, client: Any) -> None:
    async def fake_client(context: ToolExecutionContext) -> Any:
        return client

    monkeypatch.setattr(handlers, "_gmail_client", fake_client)


def test_invalid_recipient_is_rejected_before_any_provider_call() -> None:
    with pytest.raises(ToolExecutionError) as error:
        asyncio.run(send_email(_context(), _params(to=["not-an-email"])))
    assert error.value.code == "invalid_action_parameters"
    assert error.value.uncertain is False


def test_unknown_parameters_are_rejected() -> None:
    with pytest.raises(ToolExecutionError) as error:
        asyncio.run(send_email(_context(), _params(unexpected="value")))
    assert error.value.code == "invalid_action_parameters"


@pytest.mark.parametrize(
    ("status", "code", "retryable"),
    [
        (401, "reauthorization_required", False),
        (403, "insufficient_permission", False),
        (429, "provider_rate_limited", True),
        (500, "provider_unavailable", True),
        (None, "provider_error", False),
    ],
)
def test_gmail_errors_are_classified(status: int | None, code: str, retryable: bool) -> None:
    classified = _classify_gmail_error(GmailApiError("boom", status_code=status))
    assert classified.code == code
    assert classified.retryable is retryable
    assert classified.uncertain is False


def test_reauthorization_code_wins_over_status() -> None:
    classified = _classify_gmail_error(
        GmailApiError("boom", code="reauthorization_required", status_code=500)
    )
    assert classified.code == "reauthorization_required"


@pytest.mark.parametrize(
    ("status", "code"),
    [
        (401, "reauthorization_required"),
        (403, "insufficient_permission"),
        (404, "event_not_found"),
        (429, "provider_rate_limited"),
        (503, "provider_unavailable"),
    ],
)
def test_calendar_errors_are_classified(status: int, code: str) -> None:
    assert _classify_calendar_error(CalendarApiError("boom", status_code=status)).code == code


def test_send_success_returns_provider_reference_and_closes_client(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = Mock()
    client.send_message.return_value = {"id": "msg-1", "thread_id": "thread-1"}
    _install_client(monkeypatch, client)

    result = asyncio.run(send_email(_context(), _params()))

    assert result.provider_reference == "msg-1"
    assert result.details["thread_id"] == "thread-1"
    client.close.assert_called_once()


def test_send_without_provider_reference_is_uncertain(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = Mock()
    client.send_message.return_value = {}
    _install_client(monkeypatch, client)

    with pytest.raises(ToolExecutionError) as error:
        asyncio.run(send_email(_context(), _params()))
    assert error.value.uncertain is True
    assert error.value.code == "unconfirmed_provider_result"


def test_send_timeout_is_uncertain_and_never_reports_success(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = Mock()

    def slow_send(*_: Any, **__: Any) -> dict[str, Any]:
        raise TimeoutError

    client.send_message.side_effect = slow_send
    _install_client(monkeypatch, client)

    async def no_wait(awaitable: Any, timeout: float | None = None) -> Any:
        if asyncio.iscoroutine(awaitable):
            awaitable.close()
        raise TimeoutError

    monkeypatch.setattr(asyncio, "wait_for", no_wait)

    with pytest.raises(ToolExecutionError) as error:
        asyncio.run(send_email(_context(), _params()))
    assert error.value.code == "execution_timeout"
    assert error.value.uncertain is True


def test_provider_failure_is_not_reported_as_success(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = Mock()
    client.send_message.side_effect = GmailApiError("denied", status_code=403)
    _install_client(monkeypatch, client)

    with pytest.raises(ToolExecutionError) as error:
        asyncio.run(send_email(_context(), _params()))
    assert error.value.code == "insufficient_permission"
    assert error.value.uncertain is False
    client.close.assert_called_once()


def test_draft_creation_never_mentions_sending(monkeypatch: pytest.MonkeyPatch) -> None:
    client = Mock()
    client.create_draft.return_value = {"id": "draft-1", "message_id": "msg-2"}
    _install_client(monkeypatch, client)

    result = asyncio.run(create_draft(_context(), _params()))

    assert result.provider_reference == "draft-1"
    client.send_message.assert_not_called()
    client.close.assert_called_once()


def test_naive_calendar_datetimes_are_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    naive = datetime(2026, 1, 1, 9, 0).isoformat()
    with pytest.raises(ToolExecutionError) as error:
        asyncio.run(
            handlers.create_calendar_event(
                _context(),
                {"summary": "Sync", "start": naive, "end": naive},
            )
        )
    assert error.value.code == "invalid_action_parameters"


def test_aware_calendar_event_passes_parsed_values(monkeypatch: pytest.MonkeyPatch) -> None:
    start = datetime.now(UTC) + timedelta(hours=1)
    client = Mock()
    client.create_event.return_value = {"id": "event-1"}

    async def fake_client(context: ToolExecutionContext) -> Any:
        return client

    monkeypatch.setattr(handlers, "_calendar_client", fake_client)

    result = asyncio.run(
        handlers.create_calendar_event(
            _context(),
            {
                "summary": "Sync",
                "start": start.isoformat(),
                "end": (start + timedelta(hours=1)).isoformat(),
            },
        )
    )

    assert result.provider_reference == "event-1"
    client.close.assert_called_once()


def test_registry_covers_every_builtin_identity() -> None:
    identities = {
        GMAIL_SEND_EMAIL,
        GMAIL_CREATE_DRAFT,
        CALENDAR_CREATE_EVENT,
        CALENDAR_UPDATE_EVENT,
        CALENDAR_CANCEL_EVENT,
    }
    assert set(registered_handlers()) == identities
    for identity in identities:
        assert get_handler(identity) is not None
    assert get_handler("unknown.tool") is None


def test_context_requires_uuid_identifiers() -> None:
    context = _context()
    assert isinstance(context.user_id, UUID)
    assert context.idempotency_key
