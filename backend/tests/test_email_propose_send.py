"""Offline and database-gated tests for email send proposal creation."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.api.deps import get_current_user
from app.api.routes.emails import router
from app.db import get_db_session
from app.db.models import ActionProposal, Organization, User
from app.db.models.audit_event import AuditEvent
from app.db.models.membership import OrganizationMembership
from app.schemas.actions import ActionProposalResponse
from tests.database import bind_database


def _user() -> User:
    return User(
        id=uuid4(), email="proposal-user@example.com", password_hash="hash",
        display_name="Proposal User", status="active",
    )


def _payload(organization_id: str | None = None, **overrides):
    payload = {
        "organization_id": organization_id or str(uuid4()),
        "to": ["person@example.com"],
        "subject": "Project update",
        "body": "I will share the next steps.",
        "reply_to_message_id": "original-message-1",
        "thread_id": "thread-1",
    }
    payload.update(overrides)
    return payload


def _app(user: User | None, *, session=None) -> FastAPI:
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")

    async def session_dependency():
        yield session or SimpleNamespace()

    app.dependency_overrides[get_db_session] = session_dependency
    if user is not None:
        app.dependency_overrides[get_current_user] = lambda: user
    return app


def test_unauthenticated_request_is_rejected_before_proposal_service(monkeypatch):
    service = Mock(side_effect=AssertionError("proposal service must not run"))
    monkeypatch.setattr("app.api.routes.emails.ActionExecutionService", service)
    with TestClient(_app(None)) as client:
        response = client.post("/api/v1/emails/drafts/propose-send", json=_payload())
    assert response.status_code == 401
    service.assert_not_called()


@pytest.mark.parametrize(
    "overrides",
    [
        {"to": []},
        {"to": ["not-an-email"]},
        {"subject": ""},
        {"subject": "x" * 301},
        {"body": ""},
        {"body": "x" * 50001},
        {"cc": ["bad"]},
        {"bcc": ["bad"]},
        {"reply_to_message_id": "x" * 256},
        {"thread_id": "x" * 256},
        {"expires_in_minutes": 0},
        {"extra_parameter": "rejected"},
    ],
)
def test_invalid_request_is_rejected_before_proposal_creation(monkeypatch, overrides):
    service = Mock(side_effect=AssertionError("invalid parameters must not create proposal"))
    monkeypatch.setattr("app.api.routes.emails.ActionExecutionService", service)
    with TestClient(_app(_user())) as client:
        response = client.post(
            "/api/v1/emails/drafts/propose-send", json=_payload(**overrides)
        )
    assert response.status_code == 422
    service.assert_not_called()


def test_registry_schema_validation_precedes_service_persistence(monkeypatch):
    service = Mock(side_effect=AssertionError("schema-invalid parameters must not persist"))
    monkeypatch.setattr("app.api.routes.emails.ActionExecutionService", service)
    tool = SimpleNamespace(
        input_schema={
            "type": "object",
            "required": ["to", "subject", "body"],
            "properties": {"subject": {"type": "string", "maxLength": 3}},
            "additionalProperties": False,
        }
    )
    monkeypatch.setattr(
        "app.api.routes.emails.default_registry",
        lambda: SimpleNamespace(
            lookup=lambda _identity: SimpleNamespace(found=True, tool=tool)
        ),
    )
    with TestClient(_app(_user())) as client:
        response = client.post("/api/v1/emails/drafts/propose-send", json=_payload())
    assert response.status_code == 422
    service.assert_not_called()


def test_route_creates_pending_approval_proposal_with_exact_parameters(monkeypatch):
    user = _user()
    organization_id = uuid4()
    response_model = ActionProposalResponse(
        id=uuid4(), organization_id=organization_id, workspace_id=None,
        user_id=user.id, action_type="gmail.send_email",
        action_parameters={"to": ["Person@example.com"], "cc": ["copy@example.com"],
                           "subject": "Project update", "body": "Next steps.",
                           "reply_to_message_id": "message-1"},
        status="pending", approval_required=True, approved_by=None, approved_at=None,
        approval_parameters=None, approval_binding_hash=None, execution_result=None,
        executed_at=None, error_message=None, expires_at=None,
        created_at=datetime.now(UTC), updated_at=datetime.now(UTC), version_number=1,
    )
    create = AsyncMock(return_value=response_model)
    service = Mock()
    service.create_proposal = create
    service_factory = Mock(return_value=service)
    monkeypatch.setattr("app.api.routes.emails.ActionExecutionService", service_factory)
    payload = _payload(
        str(organization_id), to=["Person@example.com"], cc=["copy@example.com"],
        subject="Project update", body="Next steps.", reply_to_message_id="message-1",
        thread_id="thread-1",
    )
    with TestClient(_app(user)) as client:
        response = client.post("/api/v1/emails/drafts/propose-send", json=payload)

    assert response.status_code == 201
    assert response.json()["status"] == "pending"
    assert response.json()["approval_required"] is True
    create.assert_awaited_once()
    kwargs = create.await_args.kwargs
    assert kwargs["organization_id"] == organization_id
    assert kwargs["workspace_id"] is None
    request = kwargs["request"]
    assert request.action_type == "gmail.send_email"
    assert request.approval_required is True
    assert request.action_parameters == {
        "to": ["Person@example.com"], "cc": ["copy@example.com"],
        "subject": "Project update", "body": "Next steps.",
        "reply_to_message_id": "message-1", "thread_id": "thread-1",
    }
    assert request.expires_in_minutes is None


def test_workspace_organization_mismatch_is_denied_before_proposal_creation(monkeypatch):
    workspace = SimpleNamespace(organization_id=uuid4())
    authorize_workspace = AsyncMock(return_value=workspace)
    monkeypatch.setattr("app.api.routes.emails.get_authorized_workspace", authorize_workspace)
    service = Mock(side_effect=AssertionError("mismatched workspace must not create proposal"))
    monkeypatch.setattr("app.api.routes.emails.ActionExecutionService", service)
    user = _user()
    with TestClient(_app(user)) as client:
        response = client.post(
            "/api/v1/emails/drafts/propose-send",
            json=_payload(workspace_id=str(uuid4())),
        )
    assert response.status_code == 403
    authorize_workspace.assert_awaited_once()
    service.assert_not_called()


def test_proposal_route_is_registered():
    route = next(
        route for route in router.routes
        if getattr(route, "path", None) == "/emails/drafts/propose-send"
    )
    assert "POST" in route.methods


def test_database_proposal_requires_membership_and_never_executes(database_engine, monkeypatch):
    async def setup():
        factory = async_sessionmaker(database_engine, expire_on_commit=False)
        async with factory() as session:
            org = Organization(name="Proposal Org", slug=f"proposal-{uuid4().hex}")
            outsider_org = Organization(name="Other Org", slug=f"other-{uuid4().hex}")
            session.add_all([org, outsider_org])
            await session.flush()
            admin = User(
                email=f"admin-{uuid4().hex}@example.com", password_hash="hash",
                display_name="Admin", status="active",
            )
            member = _user()
            outsider = User(
                email=f"outsider-{uuid4().hex}@example.com", password_hash="hash",
                display_name="Outsider", status="active",
            )
            session.add_all([admin, member, outsider])
            await session.flush()
            session.add_all([
                OrganizationMembership(organization_id=org.id, user_id=admin.id,
                                       role="admin", status="active"),
                OrganizationMembership(organization_id=org.id, user_id=member.id,
                                       role="member", status="active"),
                OrganizationMembership(organization_id=outsider_org.id, user_id=outsider.id,
                                       role="admin", status="active"),
            ])
            await session.commit()
            return org.id, outsider_org.id, member

    org_id, outsider_org_id, member = asyncio.run(setup())
    handler = AsyncMock(side_effect=AssertionError("proposal creation must not execute"))
    monkeypatch.setattr("app.services.action_execution.tool_handler", lambda _identity: handler)
    app = bind_database(_app(member), database_engine)
    with TestClient(app) as client:
        created = client.post(
            "/api/v1/emails/drafts/propose-send",
            json=_payload(str(org_id), to=["Person@example.com"], cc=["copy@example.com"]),
        )
        denied = client.post(
            "/api/v1/emails/drafts/propose-send",
            json=_payload(str(outsider_org_id)),
        )

    assert created.status_code == 201, created.text
    proposal = created.json()
    assert proposal["status"] == "pending"
    assert proposal["approval_required"] is True
    assert proposal["approved_by"] is None
    assert proposal["action_parameters"] == {
        "to": ["Person@example.com"], "cc": ["copy@example.com"],
        "subject": "Project update", "body": "I will share the next steps.",
        "reply_to_message_id": "original-message-1", "thread_id": "thread-1",
    }
    assert denied.status_code == 403
    handler.assert_not_awaited()

    async def counts():
        factory = async_sessionmaker(database_engine, expire_on_commit=False)
        async with factory() as session:
            proposals = await session.scalar(select(func.count()).select_from(ActionProposal))
            audits = await session.scalar(
                select(func.count()).select_from(AuditEvent).where(
                    AuditEvent.event_type == "action_proposal.created"
                )
            )
            return proposals, audits

    assert asyncio.run(counts()) == (1, 1)
