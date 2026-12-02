"""Mocked queue receipts, scoped integration probes and bounded pagination."""

import asyncio
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from arq import Retry
from fastapi import HTTPException

from app.background import client, jobs
from app.integrations.calendar_client import CalendarApiError


def scenario(monkeypatch, service_name="gmail"):
    actor, organization, integration_id, job_id = (uuid4() for _ in range(4))
    session = MagicMock()
    session.commit = AsyncMock()
    session.get = AsyncMock(return_value=None)
    session.scalar = AsyncMock(return_value=True)

    @asynccontextmanager
    async def factory():
        yield session

    integration = SimpleNamespace(
        id=integration_id, user_id=actor, organization_id=organization, status="active"
    )
    credentials = SimpleNamespace(
        token="test-only-token",
        refresh_token=None,
        scopes=["https://www.googleapis.com/auth/" + service_name + ".readonly"],
    )
    service = SimpleNamespace(
        user_id=actor,
        fernet=object(),
        get_integration=AsyncMock(return_value=integration),
        get_sync_state=AsyncMock(
            return_value=SimpleNamespace(history_id="old-history", sync_token="old-sync")
        ),
        get_credentials=AsyncMock(return_value=credentials),
        update_sync_state=AsyncMock(),
    )
    monkeypatch.setattr(jobs, "IntegrationService", MagicMock(return_value=service))
    api = MagicMock()
    if service_name == "gmail":
        api.list_messages.side_effect = [
            {
                "messages": [{"id": "one"}, {"id": "gone"}],
                "deleted_message_ids": ["gone"],
                "next_page_token": "next",
            },
            {"messages": [{"id": "two"}], "next_page_token": None},
        ]
    else:
        api.list_events.side_effect = [
            {
                "items": [
                    {"id": "one", "status": "confirmed"},
                    {"id": "gone", "status": "cancelled"},
                ],
                "next_page_token": "next",
            },
            {
                "items": [{"id": "two"}],
                "next_page_token": None,
                "next_sync_token": "must-not-advance",
            },
        ]
    constructor = MagicMock(return_value=api)
    monkeypatch.setattr(
        jobs, "GmailClient" if service_name == "gmail" else "CalendarClient", constructor
    )
    ctx = {"session_factory": factory, "job_id": str(job_id), "job_try": 1, "max_tries": 4}
    return ctx, actor, organization, session, service, integration, credentials, api, constructor


def test_legacy_job_without_organization_never_touches_session_or_provider(monkeypatch):
    constructor = MagicMock()
    monkeypatch.setattr(jobs, "IntegrationService", constructor)
    result = asyncio.run(jobs.sync_gmail_job({}, str(uuid4())))
    assert result["status"] == "skipped" and result["reason"] == "organization_required"
    constructor.assert_not_called()


@pytest.mark.parametrize("name", ["gmail", "calendar"])
def test_scoped_full_pagination_is_probe_only_with_no_cursor_or_freshness_advance(
    monkeypatch, name
):
    ctx, actor, organization, session, service, integration, credentials, api, constructor = (
        scenario(monkeypatch, name)
    )
    job = jobs.sync_gmail_job if name == "gmail" else jobs.sync_calendar_job
    result = asyncio.run(job(ctx, str(actor), str(organization)))
    assert result["status"] == "probed" and result["imported"] is False
    assert result["record_count"] == 2 and result["deleted_count"] == 1
    assert result["pages"] == 2 and result["pagination_complete"] is True
    service.get_integration.assert_awaited_once_with(organization, lock=True)
    service.get_sync_state.assert_awaited_once_with(name, organization, lock=True)
    service.get_credentials.assert_awaited_once_with(organization)
    service.update_sync_state.assert_not_awaited()
    assert constructor.call_args.kwargs == {"credentials": credentials}
    api.close.assert_called_once_with()
    session.commit.assert_awaited_once()
    event = session.add.call_args.args[0]
    assert event.organization_id == organization and event.actor_user_id == actor
    assert "test-only-token" not in str(event.details)
    if name == "calendar":
        assert all(
            "time_min" not in call.kwargs and "time_max" not in call.kwargs
            for call in api.list_events.call_args_list
        )


def test_foreign_integration_owner_is_rejected_before_credentials_or_client(monkeypatch):
    ctx, actor, organization, session, service, integration, credentials, api, constructor = (
        scenario(monkeypatch)
    )
    integration.user_id = uuid4()
    with pytest.raises(jobs.ExtractionJobFailed):
        asyncio.run(jobs.sync_gmail_job(ctx, str(actor), str(organization)))
    service.get_credentials.assert_not_awaited()
    constructor.assert_not_called()


def test_invalid_calendar_cursor_reset_is_explicit_and_does_not_mark_synced(monkeypatch):
    ctx, actor, organization, session, service, integration, credentials, api, constructor = (
        scenario(monkeypatch, "calendar")
    )
    api.list_events.side_effect = [
        CalendarApiError("sync_token_invalid", code="sync_token_invalid", status_code=410),
        {"items": [{"id": "one"}], "next_page_token": None},
    ]
    result = asyncio.run(jobs.sync_calendar_job(ctx, str(actor), str(organization)))
    assert result["status"] == "probed"
    service.update_sync_state.assert_awaited_once_with(
        service="calendar",
        organization_id=organization,
        clear_history_id=False,
        clear_sync_token=True,
    )
    assert api.list_events.call_args.kwargs["sync_token"] is None
    assert "last_synced_at" not in service.update_sync_state.call_args.kwargs


def test_page_loop_or_page_cap_never_claims_complete_import():
    api = MagicMock()
    api.list_messages.return_value = {"messages": [{"id": "one"}], "next_page_token": "repeat"}
    with pytest.raises(ValueError):
        jobs._read_probe(api, "gmail", None)
    api.list_messages.side_effect = [
        {"messages": [{"id": str(index)}], "next_page_token": str(index)}
        for index in range(jobs.PROBE_MAX_PAGES)
    ]
    result = jobs._read_probe(api, "gmail", None)
    assert result["pagination_complete"] is False
    assert result["pages"] == jobs.PROBE_MAX_PAGES


def test_job_retry_budget_is_bounded_and_provider_error_is_redacted(monkeypatch):
    ctx, actor, organization, session, service, integration, credentials, api, constructor = (
        scenario(monkeypatch, "calendar")
    )
    api.list_events.side_effect = CalendarApiError("synthetic private diagnostic", status_code=503)
    with pytest.raises(Retry):
        asyncio.run(jobs.sync_calendar_job(ctx, str(actor), str(organization)))
    ctx["job_try"] = 4
    with pytest.raises(jobs.ExtractionJobFailed) as error:
        asyncio.run(jobs.sync_calendar_job(ctx, str(actor), str(organization)))
    assert "synthetic private" not in str(error.value)
    assert api.close.call_count == 2


def receipt(job_id, organization, actor, workspace, conversation):
    return SimpleNamespace(
        event_type=jobs.COMPLETION_EVENT,
        organization_id=organization,
        actor_user_id=actor,
        details={
            "workspace_id": str(workspace),
            "conversation_id": str(conversation),
            "result": {
                "status": "completed",
                "job_id": str(job_id),
                "conversation_id": str(conversation),
                "suggestion_count": 2,
                "completed_at": datetime.now(UTC).isoformat(),
            },
        },
    )


def test_completion_receipt_requires_scope_and_bounded_count():
    job_id, organization, actor, workspace, conversation = (uuid4() for _ in range(5))
    record = receipt(job_id, organization, actor, workspace, conversation)
    args = dict(
        job_id=job_id,
        organization_id=organization,
        actor=actor,
        workspace=workspace,
        conversation=conversation,
    )
    assert jobs.completion_result(record, **args)["suggestion_count"] == 2
    record.details["result"]["suggestion_count"] = True
    with pytest.raises(jobs.ExtractionJobFailed):
        jobs.completion_result(record, **args)
    record.details["result"]["suggestion_count"] = 2
    record.actor_user_id = uuid4()
    with pytest.raises(jobs.ExtractionJobFailed):
        jobs.completion_result(record, **args)


def test_redis_success_without_authoritative_receipt_is_not_completion(monkeypatch):
    job_id, organization, actor, workspace, conversation = (uuid4() for _ in range(5))
    session = SimpleNamespace(get=AsyncMock(return_value=None))
    service = SimpleNamespace(
        user_id=actor,
        session=session,
        validate_request=AsyncMock(return_value=SimpleNamespace(organization_id=organization)),
    )
    queued = SimpleNamespace(
        info=AsyncMock(
            return_value=SimpleNamespace(
                function="process_extraction",
                kwargs={
                    "conversation_id": str(conversation),
                    "workspace_id": str(workspace),
                    "user_id": str(actor),
                },
            )
        ),
        result_info=AsyncMock(
            return_value=SimpleNamespace(success=True, result={"suggestion_count": 2})
        ),
    )
    monkeypatch.setattr(client, "Job", MagicMock(return_value=queued))
    with pytest.raises(HTTPException) as error:
        asyncio.run(client.job_status(service, MagicMock(), job_id, conversation, workspace))
    assert error.value.status_code == 503


def test_extraction_job_reuses_owned_receipt_without_reexecution(monkeypatch):
    job_id, organization, actor, workspace, conversation = (uuid4() for _ in range(5))
    session = MagicMock()
    session.scalar = AsyncMock(return_value=True)
    session.get = AsyncMock(
        return_value=receipt(job_id, organization, actor, workspace, conversation)
    )

    @asynccontextmanager
    async def factory():
        yield session

    service = SimpleNamespace(
        validate_request=AsyncMock(return_value=SimpleNamespace(organization_id=organization)),
        extract_suggestions=AsyncMock(),
    )
    constructor = MagicMock(return_value=service)
    monkeypatch.setattr(jobs, "ExtractionService", constructor)
    result = asyncio.run(
        jobs.process_extraction(
            {"job_id": str(job_id), "session_factory": factory},
            str(conversation),
            str(workspace),
            str(actor),
        )
    )
    assert result["status"] == "completed"
    service.extract_suggestions.assert_not_awaited()
    assert constructor.call_args.kwargs["request_id"] == str(job_id)
