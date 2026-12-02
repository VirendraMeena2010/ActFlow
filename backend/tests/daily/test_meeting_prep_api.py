"""Controlled-PostgreSQL API coverage for meeting-prep authorization and persistence."""

from __future__ import annotations

import asyncio
import os
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import UUID

import pytest
from sqlalchemy import select

from app.db.models import Conversation, DailyWorkspace, Message
from app.db.models.audit_event import AuditEvent
from app.llm.factory import get_llm_gateway
from app.services import meeting_prep
from tests.daily.helpers import initialize
from tests.work.scenario import scenario

pytestmark = pytest.mark.skipif(
    not os.environ.get("ACTFLOW_TEST_DATABASE_URL"),
    reason="Explicit isolated test database required",
)


class FakeGateway:
    async def complete(self, request):
        return SimpleNamespace(content="Purpose: review the known budget questions.")


class FakeGuardrails:
    def evaluate_output(self, *, context, output):
        from app.guardrails.policy import EnforcementDecision, GuardrailResult, GuardrailStage

        return GuardrailResult(
            decision=EnforcementDecision.ALLOW,
            policy_id="output_validation_policy",
            policy_version=1,
            stage=GuardrailStage.OUTPUT,
            violation_category=None,
            reason=None,
        )


class FakeContext:
    def __init__(self, day, user_id, workspace_id, organization_id):
        self.day = day
        self.user_id = user_id
        self.workspace_id = workspace_id
        self.organization_id = organization_id

    async def assemble_context(self, **kwargs):
        from app.context.types import AssembledContext

        return AssembledContext(
            conversation_id=str(self.day.id),
            user_id=str(self.user_id),
            workspace_id=str(self.workspace_id),
            organization_id=str(self.organization_id),
            items=(),
            source_results=(),
            total_characters=0,
            item_count=0,
            failed_sources=(),
            assembled_at=datetime.now(UTC),
            context_message="Authorized context",
        )


class FakeIntegration:
    def __init__(self, items):
        self.items = items

    async def get_integration(self, *, organization_id):
        return SimpleNamespace(
            status="active",
            scopes=["https://www.googleapis.com/auth/calendar.readonly"],
        )

    async def calendar_preview(self, **kwargs):
        assert kwargs["read_only"] is True
        return {"items": self.items}


def event(event_id="event-1"):
    return {
        "id": event_id,
        "summary": "Budget review",
        "status": "confirmed",
        "description": "Review budget risks",
        "start": {"dateTime": "2026-11-07T10:00:00Z"},
        "end": {"dateTime": "2026-11-07T11:00:00Z"},
        "attendees": [],
        "organizer": {},
    }


def test_meeting_prep_endpoint_binds_system_conversation_message_and_audit(monkeypatch):
    async def run():
        async with scenario() as context:
            day_json = await initialize(context, "2026-11-07")
            day_id = UUID(day_json["id"])
            user_id = context.users["creator"].id
            workspace = context.workspaces["daily"]
            async with context.factory() as session:
                day = await session.get(DailyWorkspace, day_id)
            monkeypatch.setattr(
                meeting_prep, "IntegrationService", lambda *_args: FakeIntegration([event()])
            )
            monkeypatch.setattr(
                meeting_prep,
                "ContextAssemblyService",
                lambda **_kwargs: FakeContext(
                    day, user_id, workspace.id, workspace.organization_id
                ),
            )
            monkeypatch.setattr(meeting_prep, "GuardrailsService", lambda *_args: FakeGuardrails())
            context.client._transport.app.dependency_overrides[get_llm_gateway] = lambda: (
                FakeGateway()
            )

            response = await context.client.post(
                "/api/v1/daily-workspaces/2026-11-07/meeting-prep",
                headers=context.headers(),
                json={"workspace_id": str(workspace.id), "event_id": "event-1"},
            )
            assert response.status_code == 201, response.text
            result = response.json()
            assert result["conversation_type"] == "daily_system"
            assert result["daily_workspace_id"] == str(day_id)
            assert result["created_by"] is None
            async with context.factory() as session:
                conversation = await session.get(Conversation, UUID(result["id"]))
                messages = list(
                    (
                        await session.scalars(
                            select(Message).where(Message.conversation_id == UUID(result["id"]))
                        )
                    ).all()
                )
                audit = (
                    await session.scalars(
                        select(AuditEvent).where(AuditEvent.target_id == result["id"])
                    )
                ).all()
                assert conversation is not None
                assert conversation.workspace_id == workspace.id
                assert conversation.daily_workspace_id == day_id
                assert len(messages) == 1
                assert messages[0].sender_type == "assistant"
                assert messages[0].sequence_number == 1
                assert messages[0].content == "Purpose: review the known budget questions."
                assert [row.event_type for row in audit] == ["daily.meeting_preparation.created"]
                assert audit[0].details["event_id"] == "event-1"

    asyncio.run(run())


def test_meeting_prep_endpoint_rejects_foreign_workspace_and_unlisted_event(monkeypatch):
    async def run():
        async with scenario() as context:
            day_json = await initialize(context, "2026-11-07")
            workspace = context.workspaces["daily"]
            user_id = context.users["creator"].id
            async with context.factory() as session:
                day = await session.get(DailyWorkspace, UUID(day_json["id"]))
            monkeypatch.setattr(
                meeting_prep, "IntegrationService", lambda *_args: FakeIntegration([])
            )
            monkeypatch.setattr(
                meeting_prep,
                "ContextAssemblyService",
                lambda **_kwargs: FakeContext(
                    day, user_id, workspace.id, workspace.organization_id
                ),
            )
            monkeypatch.setattr(meeting_prep, "GuardrailsService", lambda *_args: FakeGuardrails())
            context.client._transport.app.dependency_overrides[get_llm_gateway] = lambda: (
                FakeGateway()
            )

            foreign_workspace = await context.client.post(
                "/api/v1/daily-workspaces/2026-11-07/meeting-prep",
                headers=context.headers("outsider"),
                json={"workspace_id": str(context.workspaces["daily"].id), "event_id": "event-1"},
            )
            assert foreign_workspace.status_code in {403, 404}
            missing_event = await context.client.post(
                "/api/v1/daily-workspaces/2026-11-07/meeting-prep",
                headers=context.headers(),
                json={"workspace_id": str(workspace.id), "event_id": "not-listed"},
            )
            assert missing_event.status_code == 404
            async with context.factory() as session:
                assert (
                    await session.scalar(
                        select(Conversation.id).where(
                            Conversation.conversation_type == "daily_system"
                        )
                    )
                    is None
                )

    asyncio.run(run())
