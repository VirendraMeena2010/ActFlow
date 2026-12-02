"""Offline tests for the authenticated read-only Gmail preview route."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.deps import get_current_user
from app.api.routes.emails import router
from app.db import get_db_session
from app.db.models import User
from app.integrations.service import IntegrationError
from app.services import email_intelligence as module
from app.services import email_sync as sync_module
from app.services.email_intelligence import EmailPreviewError, list_categorized_emails


@pytest.fixture(autouse=True)
def _no_durable_records(monkeypatch: pytest.MonkeyPatch) -> None:
    """Model the documented live-preview fallback: this mailbox has no stored records."""

    async def _no_sync_timestamp(*_args, **_kwargs):
        return None

    async def _no_stored_records(*_args, **_kwargs):
        return []

    async def _skipped(*_args, **_kwargs):
        return sync_module.EmailSyncResult(status="skipped", reason="no_active_integration")

    monkeypatch.setattr(sync_module, "last_synced_at", _no_sync_timestamp)
    monkeypatch.setattr(sync_module, "read_stored_emails", _no_stored_records)
    monkeypatch.setattr(sync_module, "sync_mailbox", _skipped)


def _preview_item(**overrides):
    from app.schemas.email import ClassificationResult
    from app.schemas.email_preview import EmailPreviewItem

    values = {
        "id": "stored-1",
        "thread_id": "thread-stored",
        "sender": "stored@example.com",
        "subject": "Stored message",
        "date": None,
        "received_at": None,
        "snippet": "Stored snippet",
        "label_ids": [],
        "internal_date": None,
        "category": "informational",
        "classification": ClassificationResult(
            message_id="stored-1",
            category="informational",
            confidence=0.5,
            reasoning="Stored classification.",
        ),
    }
    values.update(overrides)
    return EmailPreviewItem(**values)


def _session() -> AsyncMock:
    session = AsyncMock()
    session.execute = AsyncMock()
    session.flush = AsyncMock()
    session.commit = AsyncMock()
    session.add = Mock()
    return session


def _app(session: AsyncMock, user: User | None) -> FastAPI:
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")

    async def get_session():
        yield session

    app.dependency_overrides[get_db_session] = get_session
    if user is not None:
        app.dependency_overrides[get_current_user] = lambda: user
    return app


def _user() -> User:
    return User(
        id=uuid4(), email="reader@example.com", password_hash="hash",
        display_name="Reader", status="active"
    )


def test_metadata_headers_normalize_and_classifier_is_reused(monkeypatch):
    session, user, organization = _session(), _user(), uuid4()
    raw = [{
        "id": "message-1",
        "thread_id": "thread-1",
        "snippet": "Please approve this budget.",
        "label_ids": ["INBOX", 2],
        "internal_date": "1700000000000",
        "payload": {"headers": [
            {"name": "From", "value": "founder@example.com"},
            {"name": "Subject", "value": "Please approve"},
            {"name": "Date", "value": "Tue, 14 Nov 2023 10:00:00 +0000"},
        ]},
    }]
    preview = AsyncMock(return_value=raw)
    monkeypatch.setattr("app.integrations.service.IntegrationService.gmail_preview", preview)
    classifier = Mock(wraps=module.classify_email)
    monkeypatch.setattr(module, "classify_email", classifier)
    result = asyncio.run(list_categorized_emails(session, user.id, organization, limit=5))
    item = result.emails[0]
    assert result.count == 1
    assert (item.sender, item.subject, item.date, item.thread_id) == (
        "founder@example.com", "Please approve", "Tue, 14 Nov 2023 10:00:00 +0000", "thread-1"
    )
    assert item.category == "awaiting_founders_action"
    assert item.received_at == datetime(2023, 11, 14, 10, tzinfo=UTC)
    assert item.label_ids == ["INBOX"]
    classifier.assert_called_once()
    preview.assert_awaited_once_with(
        organization, start_at=None, end_at=None, limit=5, read_only=True
    )
    session.add.assert_not_called()
    session.flush.assert_not_awaited()
    session.commit.assert_not_awaited()


@pytest.mark.parametrize("message", [
    {"id": "missing-payload"},
    {"id": "empty-headers", "payload": {"headers": []}},
    {"id": "missing-headers", "payload": {}},
    {"id": "empty-values", "payload": {"headers": [
        {"name": "From", "value": "  "},
        {"name": "Subject", "value": ""},
        {"name": "Date", "value": "not a date"},
    ]}},
])
def test_missing_or_empty_metadata_is_nullable_without_fabrication(monkeypatch, message):
    session, user, organization = _session(), _user(), uuid4()
    monkeypatch.setattr(
        "app.integrations.service.IntegrationService.gmail_preview",
        AsyncMock(return_value=[message]),
    )
    result = asyncio.run(list_categorized_emails(session, user.id, organization))
    item = result.emails[0]
    assert item.sender is None and item.subject is None and item.date is None
    assert item.received_at is None


def test_missing_sender_classifies_safely(monkeypatch):
    session, user, organization = _session(), _user(), uuid4()
    monkeypatch.setattr(
        "app.integrations.service.IntegrationService.gmail_preview",
        AsyncMock(return_value=[{"id": "no-sender", "payload": {"headers": [
            {"name": "Subject", "value": "Newsletter"}
        ]}}]),
    )
    result = asyncio.run(list_categorized_emails(session, user.id, organization))
    assert result.emails[0].sender is None
    assert result.emails[0].category == "informational"


def test_malformed_provider_response_fails_controlled(monkeypatch):
    session, user, organization = _session(), _user(), uuid4()
    monkeypatch.setattr(
        "app.integrations.service.IntegrationService.gmail_preview", AsyncMock(return_value=[None])
    )
    with pytest.raises(EmailPreviewError):
        asyncio.run(list_categorized_emails(session, user.id, organization))


def test_classification_failure_is_sanitized_and_has_no_database_writes(monkeypatch):
    session, user, organization = _session(), _user(), uuid4()
    monkeypatch.setattr(
        "app.integrations.service.IntegrationService.gmail_preview",
        AsyncMock(return_value=[{"id": "message"}]),
    )
    monkeypatch.setattr(module, "classify_email", Mock(side_effect=RuntimeError("private-token")))
    with pytest.raises(EmailPreviewError) as error:
        asyncio.run(list_categorized_emails(session, user.id, organization))
    assert "private-token" not in str(error.value)
    session.add.assert_not_called()
    session.flush.assert_not_awaited()
    session.commit.assert_not_awaited()


def test_classifies_external_and_informational_categories(monkeypatch):
    session, user, organization = _session(), _user(), uuid4()
    monkeypatch.setattr(
        "app.integrations.service.IntegrationService.gmail_preview",
        AsyncMock(return_value=[
            {"id": "external", "snippet": "Please submit the form"},
            {"id": "info", "snippet": "FYI newsletter"},
        ]),
    )
    result = asyncio.run(list_categorized_emails(session, user.id, organization))
    assert [email.category for email in result.emails] == [
        "awaiting_external_action", "informational"
    ]


def test_api_requires_authentication_and_has_expected_registered_route():
    app = _app(_session(), None)
    with TestClient(app) as client:
        response = client.get("/api/v1/emails", params={"organization_id": str(uuid4())})
    assert response.status_code == 401


def test_api_missing_integration_returns_controlled_error(monkeypatch):
    session, user = _session(), _user()
    organization = uuid4()
    from fastapi import HTTPException

    async def no_org_access(*args, **kwargs):
        raise HTTPException(status_code=403, detail="no organization access")

    monkeypatch.setattr("app.integrations.service.get_authorized_organization", no_org_access)
    app = _app(session, user)
    with TestClient(app) as client:
        response = client.get("/api/v1/emails", params={"organization_id": str(organization)})
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "no_organization_access"


def test_endpoint_rejects_user_without_organization_membership(monkeypatch):
    session, user, organization = _session(), _user(), uuid4()
    from fastapi import HTTPException

    async def no_org_access(*args, **kwargs):
        raise HTTPException(status_code=403, detail="no organization access")

    monkeypatch.setattr("app.integrations.service.get_authorized_organization", no_org_access)
    app = _app(session, user)
    with TestClient(app) as client:
        response = client.get("/api/v1/emails", params={"organization_id": str(organization)})
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "no_organization_access"


def test_endpoint_maps_missing_gmail_integration(monkeypatch):
    session, user, organization = _session(), _user(), uuid4()
    from app.db.models import Organization, OrganizationMembership

    org = Organization(id=organization, name="Org", slug="org", status="active")
    membership = OrganizationMembership(
        id=uuid4(), organization_id=organization, user_id=user.id, role="member", status="active"
    )

    async def authorized(*args, **kwargs):
        return org, membership

    monkeypatch.setattr("app.integrations.service.get_authorized_organization", authorized)
    session.execute = AsyncMock(return_value=type("Result", (), {
        "scalar_one_or_none": lambda self: None
    })())
    monkeypatch.setattr(
        "app.integrations.service.IntegrationService.gmail_preview",
        AsyncMock(
            side_effect=IntegrationError("Gmail is not connected.", code="gmail_not_connected")
        ),
    )
    app = _app(session, user)
    with TestClient(app) as client:
        response = client.get("/api/v1/emails", params={"organization_id": str(organization)})
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "gmail_not_connected"


def test_registered_application_exposes_email_route():
    from app.main import create_application

    app = create_application()
    paths = app.openapi()["paths"]
    assert "/api/v1/emails" in paths and "get" in paths["/api/v1/emails"]


def test_fresh_stored_records_are_served_without_a_provider_call(monkeypatch):
    session, user, organization = _session(), _user(), uuid4()
    synced_at = datetime.now(UTC)
    stored = [_preview_item()]
    sync_call = AsyncMock()
    monkeypatch.setattr(sync_module, "last_synced_at", AsyncMock(return_value=synced_at))
    monkeypatch.setattr(sync_module, "read_stored_emails", AsyncMock(return_value=stored))
    monkeypatch.setattr(sync_module, "sync_mailbox", sync_call)
    preview = AsyncMock()
    monkeypatch.setattr("app.integrations.service.IntegrationService.gmail_preview", preview)

    result = asyncio.run(list_categorized_emails(session, user.id, organization))

    assert [email.id for email in result.emails] == ["stored-1"]
    assert result.last_synced_at == synced_at
    sync_call.assert_not_awaited()
    preview.assert_not_awaited()


def test_stale_stored_records_refresh_before_being_served(monkeypatch):
    session, user, organization = _session(), _user(), uuid4()
    stale = datetime.now(UTC) - sync_module.EMAIL_SYNC_FRESHNESS * 2
    refreshed = datetime.now(UTC)
    stored = [_preview_item()]
    sync_call = AsyncMock(
        return_value=sync_module.EmailSyncResult(status="synced", last_synced_at=refreshed)
    )
    monkeypatch.setattr(sync_module, "last_synced_at", AsyncMock(return_value=stale))
    monkeypatch.setattr(sync_module, "read_stored_emails", AsyncMock(return_value=stored))
    monkeypatch.setattr(sync_module, "sync_mailbox", sync_call)

    result = asyncio.run(list_categorized_emails(session, user.id, organization))

    sync_call.assert_awaited_once()
    assert result.last_synced_at == refreshed
    assert [email.id for email in result.emails] == ["stored-1"]


def test_provider_failure_serves_stored_records(monkeypatch):
    session, user, organization = _session(), _user(), uuid4()
    stored = [_preview_item()]
    monkeypatch.setattr(
        sync_module, "last_synced_at", AsyncMock(return_value=datetime.now(UTC))
    )
    monkeypatch.setattr(sync_module, "read_stored_emails", AsyncMock(return_value=stored))
    monkeypatch.setattr(
        sync_module,
        "sync_mailbox",
        AsyncMock(side_effect=sync_module.EmailSyncError("Gmail is unavailable.")),
    )
    preview = AsyncMock()
    monkeypatch.setattr("app.integrations.service.IntegrationService.gmail_preview", preview)

    result = asyncio.run(list_categorized_emails(session, user.id, organization))

    assert [email.id for email in result.emails] == ["stored-1"]
    preview.assert_not_awaited()


def test_provider_failure_without_stored_records_is_reported(monkeypatch):
    session, user, organization = _session(), _user(), uuid4()
    monkeypatch.setattr(sync_module, "last_synced_at", AsyncMock(return_value=None))
    monkeypatch.setattr(sync_module, "read_stored_emails", AsyncMock(return_value=[]))
    monkeypatch.setattr(
        sync_module,
        "sync_mailbox",
        AsyncMock(side_effect=sync_module.EmailSyncError("Gmail is unavailable.")),
    )
    preview = AsyncMock()
    monkeypatch.setattr("app.integrations.service.IntegrationService.gmail_preview", preview)

    with pytest.raises(IntegrationError) as error:
        asyncio.run(list_categorized_emails(session, user.id, organization))

    assert error.value.code == "gmail_unavailable"
    assert error.value.status_code == 503
    preview.assert_not_awaited()


def test_limit_bounds_are_rejected_before_service(monkeypatch):
    session, user, organization = _session(), _user(), uuid4()
    preview = AsyncMock()
    monkeypatch.setattr("app.integrations.service.IntegrationService.gmail_preview", preview)
    app = _app(session, user)
    with TestClient(app) as client:
        response = client.get("/api/v1/emails", params={
            "organization_id": str(organization), "limit": 51
        })
    assert response.status_code == 422
    preview.assert_not_awaited()
