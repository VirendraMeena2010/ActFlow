"""Offline tests for authenticated, text-only email draft generation."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.deps import get_current_user
from app.api.routes.emails import router
from app.db import get_db_session
from app.db.models import User
from app.llm.types import LLMError
from app.schemas.email import DraftGenerationRequest, DraftRequest, EmailContext
from app.services.email_draft import DraftGenerationError, EmailDraftService


def _user() -> User:
    return User(
        id=uuid4(), email="draft-user@example.com", password_hash="hash",
        display_name="Draft User", status="active",
    )


def _app(user: User | None) -> FastAPI:
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    app.state.db_dependency_calls = 0

    async def session_dependency():
        app.state.db_dependency_calls += 1
        session = SimpleNamespace(execute=AsyncMock(return_value=SimpleNamespace(
            scalar_one_or_none=Mock(return_value=None)
        )))
        yield session

    app.dependency_overrides[get_db_session] = session_dependency
    if user is not None:
        app.dependency_overrides[get_current_user] = lambda: user
    return app


def _payload(**overrides):
    payload = {
        "original_email": {
            "message_id": "gmail-message-1",
            "sender": "person@example.com",
            "subject": "Project update",
            "body_preview": "Could you review the launch timeline?",
            "received_at": "2026-04-20T09:30:00Z",
        },
        "purpose": "answer",
        "tone": "professional",
        "key_points": ["Confirm receipt", "Share next steps"],
        "max_length": 350,
    }
    payload.update(overrides)
    return payload


def _install_fake_gateway(monkeypatch, *, result=None, failure=None):
    gateway = SimpleNamespace(complete=AsyncMock(return_value=result, side_effect=failure))
    build = Mock(return_value=gateway)
    monkeypatch.setattr("app.services.email_draft.build_gateway", build)
    return gateway, build


def test_unauthenticated_draft_request_is_rejected_without_gateway(monkeypatch):
    build = Mock(side_effect=AssertionError("gateway must not be created"))
    monkeypatch.setattr("app.services.email_draft.build_gateway", build)
    with TestClient(_app(None)) as client:
        response = client.post("/api/v1/emails/drafts", json=_payload())
    assert response.status_code == 401
    build.assert_not_called()


def test_authenticated_happy_path_uses_existing_draft_service(monkeypatch):
    result = SimpleNamespace(
        content="Subject: Re: Project update\n\nThanks. I will share the next steps.",
        model="mock-model",
    )
    gateway, build = _install_fake_gateway(monkeypatch, result=result)
    user = _user()
    app = _app(user)
    with TestClient(app) as client:
        response = client.post("/api/v1/emails/drafts", json=_payload())

    assert app.state.db_dependency_calls == 0
    assert response.status_code == 200
    body = response.json()
    assert body["reply_to_message_id"] == "gmail-message-1"
    assert body["subject"] == "Re: Project update"
    assert body["body"] == "Thanks. I will share the next steps."
    assert body["purpose"] == "answer" and body["tone"] == "professional"
    assert body["model_used"] == "mock-model"
    build.assert_called_once_with(persist_usage=False)
    gateway.complete.assert_awaited_once()
    request = gateway.complete.await_args.args[0]
    prompt = request.messages[1].content
    assert "From: person@example.com" in prompt
    assert "Subject: Project update" in prompt
    assert "Confirm receipt; Share next steps" in prompt
    assert request.organization_id is None and request.workspace_id is None


def test_optional_email_metadata_tone_and_default_fields_are_supported(monkeypatch):
    gateway, _ = _install_fake_gateway(
        monkeypatch,
        result=SimpleNamespace(content="Subject: Reply\n\nUnderstood.", model="mock"),
    )
    payload = {
        "original_email": {"message_id": "minimal-message", "body_preview": "Hello"},
        "purpose": "acknowledge",
        "tone": "casual",
    }
    with TestClient(_app(_user())) as client:
        response = client.post("/api/v1/emails/drafts", json=payload)
    assert response.status_code == 200
    assert response.json()["tone"] == "casual"
    assert response.json()["reply_to_message_id"] == "minimal-message"
    prompt = gateway.complete.await_args.args[0].messages[1].content
    assert "From: \n" in prompt and "Subject: \n" in prompt


@pytest.mark.parametrize("payload", [
    _payload(original_email={
        "message_id": "too-large",
        "body_preview": "x" * 5001,
    }),
    _payload(key_points=["x"] * 11),
    _payload(key_points=["x" * 501]),
    _payload(max_length=49),
    _payload(max_length=2001),
    {"original_email": {"body_preview": "Missing required message_id"}},
    _payload(unknown_provider_config="must be rejected"),
])
def test_invalid_request_is_rejected_before_gateway(monkeypatch, payload):
    gateway, build = _install_fake_gateway(monkeypatch)
    with TestClient(_app(_user())) as client:
        response = client.post("/api/v1/emails/drafts", json=payload)
    assert response.status_code == 422
    build.assert_not_called()
    gateway.complete.assert_not_awaited()


def test_schema_rejects_excessive_key_points_and_oversized_context():
    with pytest.raises(ValidationError):
        DraftGenerationRequest.model_validate(_payload(key_points=["point"] * 11))
    with pytest.raises(ValidationError):
        DraftGenerationRequest.model_validate(_payload(original_email={
            "message_id": "oversized",
            "body_preview": "x" * 5001,
        }))


def test_empty_or_invalid_generation_output_maps_to_safe_error(monkeypatch):
    gateway, _ = _install_fake_gateway(
        monkeypatch, result=SimpleNamespace(content="   ", model="mock")
    )
    with TestClient(_app(_user())) as client:
        response = client.post("/api/v1/emails/drafts", json=_payload())
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "draft_generation_empty_output"
    gateway.complete.assert_awaited_once()


def test_llm_failure_returns_generic_public_safe_error(monkeypatch):
    gateway, _ = _install_fake_gateway(
        monkeypatch, failure=LLMError("private-provider-key-and-stack")
    )
    with TestClient(_app(_user())) as client:
        response = client.post("/api/v1/emails/drafts", json=_payload())
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "draft_generation_provider_unavailable"
    assert "private-provider-key" not in response.text
    assert gateway.complete.await_count == 1


def test_timeout_is_bounded_and_public_safe(monkeypatch):
    async def delay(*args, **kwargs):
        await asyncio.sleep(0.05)

    gateway, _ = _install_fake_gateway(monkeypatch)
    gateway.complete.side_effect = delay
    monkeypatch.setattr("app.api.routes.emails.DRAFT_GENERATION_TIMEOUT_SECONDS", 0.001)
    with TestClient(_app(_user())) as client:
        response = client.post("/api/v1/emails/drafts", json=_payload())
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "draft_generation_timeout"
    assert "private" not in response.text


def test_draft_service_failure_message_and_code_are_preserved_without_leak(monkeypatch):
    async def fail(request):
        raise DraftGenerationError(
            "The assistant could not generate a draft right now.",
            code="draft_generation_unavailable",
            status_code=502,
        )

    monkeypatch.setattr(
        "app.api.routes.emails.EmailDraftService",
        lambda: SimpleNamespace(generate_draft=fail),
    )
    with TestClient(_app(_user())) as client:
        response = client.post("/api/v1/emails/drafts", json=_payload())
    assert response.status_code == 502
    assert response.json()["detail"]["code"] == "draft_generation_unavailable"
    assert "stack" not in response.text


def test_llm_usage_persistence_is_disabled_for_draft_generation(monkeypatch):
    from app.llm.factory import build_gateway

    # Building the default draft gateway must not attach the usage persistence callback.
    assert build_gateway(persist_usage=False).persist is None
    gateway = SimpleNamespace(complete=AsyncMock(return_value=SimpleNamespace(
        content="Subject: Re: Update\n\nThanks.", model="mock"
    )))
    service = EmailDraftService(gateway=gateway)
    response = asyncio.run(service.generate_draft(
        DraftRequest(
            reply_to_message_id="m",
            original_email=EmailContext(
                message_id="m", sender="x@example.com", subject="Update"
            ),
        )
    ))
    assert response.subject == "Re: Update"
    assert not hasattr(gateway, "persist")


def test_route_registration_has_no_conflicts_and_keeps_preview_route():
    from app.main import create_application

    paths = create_application().openapi()["paths"]
    assert "post" in paths["/api/v1/emails/drafts"]
    assert "get" in paths["/api/v1/emails"]
    parameters = paths["/api/v1/emails/drafts"]["post"].get("parameters", [])
    assert all(parameter["name"] != "organization_id" for parameter in parameters)
