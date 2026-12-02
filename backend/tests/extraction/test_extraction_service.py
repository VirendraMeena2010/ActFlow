from __future__ import annotations

import asyncio
import json
import os
from contextlib import asynccontextmanager
from uuid import UUID

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.db.models import Commitment, Message, Task, WorkExtractionSuggestion
from app.db.models.conversation import Conversation
from app.guardrails.policy import Policy, PolicyRegistry, PolicyRule
from app.llm.types import LLMRequest, LLMResponse, ProviderUnavailableError, TokenUsage
from app.schemas.extraction import SuggestionEditRequest
from app.services.extraction import ExtractionService
from tests.work.scenario import scenario

pytestmark = pytest.mark.skipif(
    not os.environ.get("ACTFLOW_TEST_DATABASE_URL"),
    reason="Explicit isolated test database required",
)

EXTRACT_CONTENT = json.dumps(
    {
        "items": [
            {
                "kind": "task",
                "title": "Review Q3 proposal",
                "description": "Review the draft Q3 proposal",
                "priority": "high",
                "due_at": "2026-12-01T09:00:00+00:00",
                "assigned_to": None,
                "evidence_quote": "Please review the Q3 proposal by Friday",
            },
            {
                "kind": "commitment",
                "title": "Deliver proposal to client",
                "description": "Deliver the final proposal",
                "priority": "medium",
                "due_at": None,
                "owner_id": None,
                "committed_to": "Acme Client",
                "evidence_quote": "I will deliver the proposal to Acme",
            },
        ]
    }
)


class FakeGateway:
    def __init__(self, content: str = EXTRACT_CONTENT, fail: bool = False, fail_times: int = 0):
        self.content = content
        self.fail = fail
        self.fail_times = fail_times
        self.calls = 0
        self.last_request: LLMRequest | None = None

    async def complete(self, request: LLMRequest) -> LLMResponse:
        self.calls += 1
        self.last_request = request
        if self.fail or self.calls <= self.fail_times:
            raise ProviderUnavailableError("provider down")
        return LLMResponse(
            content=self.content,
            model="fake-model",
            provider="fake",
            usage=TokenUsage(total_tokens=5),
            request_id=request.request_id,
        )


async def general_conversation_id(session, workspace_id: UUID) -> UUID:
    result = await session.execute(
        select(Conversation.id).where(
            Conversation.workspace_id == workspace_id,
            Conversation.conversation_type == "general",
            Conversation.deleted_at.is_(None),
        )
    )
    value = result.scalar_one_or_none()
    if value is None:
        raise AssertionError("general conversation not found")
    return value


@asynccontextmanager
async def _service(context, workspace_id, gateway=None, guardrails_service=None):
    factory = async_sessionmaker(context.engine, expire_on_commit=False)
    session = factory()
    service = ExtractionService(
        session, context.users["creator"].id, gateway, guardrails_service
    )
    try:
        yield service
    finally:
        await session.close()


def test_extract_creates_pending_suggestions_for_task_and_commitment() -> None:
    async def run() -> None:
        async with scenario() as context:
            async with context.factory() as session:
                workspace = context.workspaces["general"]
                conversation_id = await general_conversation_id(session, workspace.id)
                org_id = workspace.organization_id
                creator_id = context.users["creator"].id
                source = await session.get(Message, context.messages["own"])
                source.sender_id = creator_id
                source.organization_id = org_id
                await session.commit()

            async with _service(context, workspace.id, FakeGateway()) as service:
                suggestions = await service.extract_suggestions(conversation_id, workspace.id)
                gateway = service.gateway
                assert isinstance(gateway, FakeGateway)

            assert len(suggestions) == 2
            kinds = {s.kind for s in suggestions}
            assert kinds == {"task", "commitment"}
            for s in suggestions:
                assert s.status == "pending"
                assert s.workspace_id == workspace.id
                assert s.organization_id == workspace.organization_id
                assert s.conversation_id == conversation_id
                assert s.message_id == context.messages["own"]
                assert s.version_number == 1
                assert s.decided_at is None
            task_suggestion = next(s for s in suggestions if s.kind == "task")
            assert task_suggestion.proposed_title == "Review Q3 proposal"
            assert task_suggestion.proposed_priority == "high"
            assert task_suggestion.proposed_due_at is not None
            commitment_suggestion = next(s for s in suggestions if s.kind == "commitment")
            assert commitment_suggestion.proposed_title == "Deliver proposal to client"
            assert commitment_suggestion.proposed_committed_to == "Acme Client"
            assert commitment_suggestion.proposed_owner_id is None
            assert "UTC" in (
                gateway.last_request.messages[0].content if gateway.last_request else ""
            )

    asyncio.run(run())


def test_extract_returns_none_when_model_yields_no_items() -> None:
    async def run() -> None:
        async with scenario() as context:
            async with context.factory() as session:
                workspace = context.workspaces["general"]
                conversation_id = await general_conversation_id(session, workspace.id)
            async with _service(
                context, workspace.id, FakeGateway(content=json.dumps({"items": []}))
            ) as service:
                suggestions = await service.extract_suggestions(conversation_id, workspace.id)
                assert suggestions == []
                assert service.gateway.calls == 1

    asyncio.run(run())


def test_extract_dedupes_against_existing_work_record() -> None:
    async def run() -> None:
        async with scenario() as context:
            async with context.factory() as session:
                workspace = context.workspaces["general"]
                conversation_id = await general_conversation_id(session, workspace.id)
                org_id = workspace.organization_id
                creator_id = context.users["creator"].id
                source = await session.get(Message, context.messages["own"])
                source.sender_id = creator_id
                source.organization_id = org_id
                await session.commit()

                task = Task(
                    organization_id=org_id,
                    workspace_id=workspace.id,
                    created_by=creator_id,
                    title="Review Q3 proposal",
                    source_type="conversation",
                    source_reference=str(context.messages["own"]),
                    version_number=1,
                )
                session.add(task)
                await session.commit()

            async with _service(context, workspace.id, FakeGateway()) as service:
                suggestions = await service.extract_suggestions(conversation_id, workspace.id)
                titles = {s.proposed_title for s in suggestions}
                assert "Review Q3 proposal" not in titles

    asyncio.run(run())


def test_extract_dedupes_against_existing_pending_suggestion() -> None:
    async def run() -> None:
        async with scenario() as context:
            async with context.factory() as session:
                workspace = context.workspaces["general"]
                conversation_id = await general_conversation_id(session, workspace.id)
                org_id = workspace.organization_id
                creator_id = context.users["creator"].id
                source = await session.get(Message, context.messages["own"])
                source.sender_id = creator_id
                source.organization_id = org_id
                await session.commit()

            async with _service(context, workspace.id, FakeGateway()) as service:
                await service.extract_suggestions(conversation_id, workspace.id)
                assert service.gateway.calls == 1

            async with context.factory() as session:
                existing = (
                    await session.execute(
                        select(WorkExtractionSuggestion).where(
                            WorkExtractionSuggestion.conversation_id == conversation_id,
                            WorkExtractionSuggestion.status == "pending",
                        )
                    )
                ).scalars()
                existing_list = list(existing)
                assert len(existing_list) == 2

            async with _service(context, workspace.id, FakeGateway()) as service:
                await service.extract_suggestions(conversation_id, workspace.id)
                assert service.gateway.calls == 1

            async with context.factory() as session:
                after = (
                    await session.execute(
                        select(WorkExtractionSuggestion).where(
                            WorkExtractionSuggestion.conversation_id == conversation_id
                        )
                    )
                ).scalars()
                assert len(list(after)) == 2

    asyncio.run(run())


def test_approve_task_creates_record_and_marks_approved() -> None:
    async def run() -> None:
        async with scenario() as context:
            async with context.factory() as session:
                workspace = context.workspaces["general"]
                conversation_id = await general_conversation_id(session, workspace.id)
                org_id = workspace.organization_id
                creator_id = context.users["creator"].id
                source = await session.get(Message, context.messages["own"])
                source.sender_id = creator_id
                source.organization_id = org_id
                await session.commit()

            async with _service(context, workspace.id, FakeGateway()) as service:
                suggestions = await service.extract_suggestions(conversation_id, workspace.id)
                task_suggestion = next(s for s in suggestions if s.kind == "task")

                approved = await service.approve_suggestion(
                    task_suggestion.id, workspace.id, task_suggestion.version_number
                )
                assert approved.record_id is not None
                assert approved.kind == "task"

            async with context.factory() as session:
                task = await session.get(Task, approved.record_id)
                assert task is not None
                assert task.title == "Review Q3 proposal"
                assert task.source_type == "conversation"
                assert task.source_reference == str(context.messages["own"])
                assert task.created_by == context.users["creator"].id
                assert task.status == "pending"
                suggestion = await session.get(WorkExtractionSuggestion, task_suggestion.id)
                assert suggestion.status == "approved"
                assert suggestion.decided_at is not None
                assert suggestion.decided_by == context.users["creator"].id
                assert suggestion.version_number == 2

    asyncio.run(run())


def test_approve_commitment_uses_creator_when_owner_omitted() -> None:
    async def run() -> None:
        async with scenario() as context:
            async with context.factory() as session:
                workspace = context.workspaces["general"]
                conversation_id = await general_conversation_id(session, workspace.id)
                org_id = workspace.organization_id
                creator_id = context.users["creator"].id
                source = await session.get(Message, context.messages["own"])
                source.sender_id = creator_id
                source.organization_id = org_id
                await session.commit()

            async with _service(context, workspace.id, FakeGateway()) as service:
                suggestions = await service.extract_suggestions(conversation_id, workspace.id)
                commitment_suggestion = next(s for s in suggestions if s.kind == "commitment")

                approved = await service.approve_suggestion(
                    commitment_suggestion.id,
                    workspace.id,
                    commitment_suggestion.version_number,
                )
                assert approved.kind == "commitment"

            async with context.factory() as session:
                commitment = await session.get(Commitment, approved.record_id)
                assert commitment is not None
                assert commitment.title == "Deliver proposal to client"
                assert commitment.owner_id == context.users["creator"].id
                assert commitment.committed_to == "Acme Client"
                assert commitment.source_type == "conversation"
                suggestion = await session.get(WorkExtractionSuggestion, commitment_suggestion.id)
                assert suggestion.status == "approved"

    asyncio.run(run())


def test_approve_applies_user_edits() -> None:
    async def run() -> None:
        async with scenario() as context:
            async with context.factory() as session:
                workspace = context.workspaces["general"]
                conversation_id = await general_conversation_id(session, workspace.id)
                org_id = workspace.organization_id
                creator_id = context.users["creator"].id
                source = await session.get(Message, context.messages["own"])
                source.sender_id = creator_id
                source.organization_id = org_id
                await session.commit()

            async with _service(context, workspace.id, FakeGateway()) as service:
                suggestions = await service.extract_suggestions(conversation_id, workspace.id)
                task_suggestion = next(s for s in suggestions if s.kind == "task")

                edits = SuggestionEditRequest(
                    expected_version=task_suggestion.version_number,
                    title="Revised proposal review",
                    priority="urgent",
                    due_at=None,
                )
                approved = await service.approve_suggestion(
                    task_suggestion.id, workspace.id, task_suggestion.version_number, edits
                )

            async with context.factory() as session:
                task = await session.get(Task, approved.record_id)
                assert task.title == "Revised proposal review"
                assert task.priority == "urgent"
                assert task.due_at is None
                suggestion = await session.get(WorkExtractionSuggestion, task_suggestion.id)
                assert suggestion.status == "approved"

    asyncio.run(run())


def test_reject_marks_rejected() -> None:
    async def run() -> None:
        async with scenario() as context:
            async with context.factory() as session:
                workspace = context.workspaces["general"]
                conversation_id = await general_conversation_id(session, workspace.id)
                org_id = workspace.organization_id
                creator_id = context.users["creator"].id
                source = await session.get(Message, context.messages["own"])
                source.sender_id = creator_id
                source.organization_id = org_id
                await session.commit()

            async with _service(context, workspace.id, FakeGateway()) as service:
                suggestions = await service.extract_suggestions(conversation_id, workspace.id)
                suggestion = suggestions[0]

                rejected = await service.reject_suggestion(
                    suggestion.id, workspace.id, suggestion.version_number
                )
                assert rejected.status == "rejected"
                assert rejected.decided_at is not None
                assert rejected.decided_by == context.users["creator"].id

            async with context.factory() as session:
                assert (
                    await session.scalar(select(func.count()).select_from(Task))
                    == 0
                )
                assert (
                    await session.scalar(select(func.count()).select_from(Commitment))
                    == 0
                )

    asyncio.run(run())


def test_dismiss_marks_dismissed() -> None:
    async def run() -> None:
        async with scenario() as context:
            async with context.factory() as session:
                workspace = context.workspaces["general"]
                conversation_id = await general_conversation_id(session, workspace.id)
                org_id = workspace.organization_id
                creator_id = context.users["creator"].id
                source = await session.get(Message, context.messages["own"])
                source.sender_id = creator_id
                source.organization_id = org_id
                await session.commit()

            async with _service(context, workspace.id, FakeGateway()) as service:
                suggestions = await service.extract_suggestions(conversation_id, workspace.id)
                suggestion = suggestions[0]

                dismissed = await service.dismiss_suggestion(
                    suggestion.id, workspace.id, suggestion.version_number
                )
                assert dismissed.status == "dismissed"
                assert dismissed.decided_by == context.users["creator"].id

    asyncio.run(run())


def test_stale_version_rejected() -> None:
    async def run() -> None:
        async with scenario() as context:
            async with context.factory() as session:
                workspace = context.workspaces["general"]
                conversation_id = await general_conversation_id(session, workspace.id)
                org_id = workspace.organization_id
                creator_id = context.users["creator"].id
                source = await session.get(Message, context.messages["own"])
                source.sender_id = creator_id
                source.organization_id = org_id
                await session.commit()

            async with _service(context, workspace.id, FakeGateway()) as service:
                suggestions = await service.extract_suggestions(conversation_id, workspace.id)
                suggestion = suggestions[0]

                with pytest.raises(Exception) as exc:
                    await service.reject_suggestion(suggestion.id, workspace.id, 999)
                assert exc.value.status_code == 409
                assert exc.value.code == "stale_extraction_version"

            async with context.factory() as session:
                row = await session.get(WorkExtractionSuggestion, suggestion.id)
                assert row.status == "pending"

    asyncio.run(run())


def test_already_decided_cannot_be_decided_again() -> None:
    async def run() -> None:
        async with scenario() as context:
            async with context.factory() as session:
                workspace = context.workspaces["general"]
                conversation_id = await general_conversation_id(session, workspace.id)
                org_id = workspace.organization_id
                creator_id = context.users["creator"].id
                source = await session.get(Message, context.messages["own"])
                source.sender_id = creator_id
                source.organization_id = org_id
                await session.commit()

            async with _service(context, workspace.id, FakeGateway()) as service:
                suggestions = await service.extract_suggestions(conversation_id, workspace.id)
                suggestion = suggestions[0]
                await service.reject_suggestion(
                    suggestion.id, workspace.id, suggestion.version_number
                )

                with pytest.raises(Exception) as exc:
                    await service.dismiss_suggestion(
                        suggestion.id, workspace.id, suggestion.version_number
                    )
                assert exc.value.status_code == 409
                assert exc.value.code == "extraction_already_decided"

    asyncio.run(run())


def test_provider_failure_returns_error_and_creates_nothing() -> None:
    async def run() -> None:
        async with scenario() as context:
            async with context.factory() as session:
                workspace = context.workspaces["general"]
                conversation_id = await general_conversation_id(session, workspace.id)
                org_id = workspace.organization_id
                creator_id = context.users["creator"].id
                source = await session.get(Message, context.messages["own"])
                source.sender_id = creator_id
                source.organization_id = org_id
                await session.commit()

            async with _service(
                context, workspace.id, FakeGateway(fail_times=1)
            ) as service:
                with pytest.raises(Exception) as exc:
                    await service.extract_suggestions(conversation_id, workspace.id)
                assert exc.value.status_code == 502
                assert exc.value.code == "extraction_provider_unavailable"

            async with context.factory() as session:
                assert (
                    await session.scalar(
                        select(func.count()).select_from(WorkExtractionSuggestion)
                    )
                    == 0
                )

    asyncio.run(run())


def test_invalid_model_output_returns_422() -> None:
    async def run() -> None:
        async with scenario() as context:
            async with context.factory() as session:
                workspace = context.workspaces["general"]
                conversation_id = await general_conversation_id(session, workspace.id)

            async with _service(
                context, workspace.id, FakeGateway(content="not json")
            ) as service:
                with pytest.raises(Exception) as exc:
                    await service.extract_suggestions(conversation_id, workspace.id)
                assert exc.value.status_code == 422
                assert exc.value.code == "extraction_invalid_output"

    asyncio.run(run())


def test_extract_respects_workspace_tenant_isolation() -> None:
    async def run() -> None:
        async with scenario() as context:
            async with context.factory() as session:
                workspace = context.workspaces["general"]
                conversation_id = await general_conversation_id(session, workspace.id)
                org_id = workspace.organization_id
                creator_id = context.users["creator"].id
                source = await session.get(Message, context.messages["own"])
                source.sender_id = creator_id
                source.organization_id = org_id
                await session.commit()

            async with _service(context, workspace.id, FakeGateway()) as service:
                await service.extract_suggestions(conversation_id, workspace.id)

            async with context.factory() as session:
                count = await session.scalar(
                    select(func.count()).select_from(WorkExtractionSuggestion).where(
                        WorkExtractionSuggestion.organization_id == org_id,
                        WorkExtractionSuggestion.workspace_id == workspace.id,
                    )
                )
                assert count == 2
                foreign_count = await session.scalar(
                    select(func.count()).select_from(WorkExtractionSuggestion).where(
                        WorkExtractionSuggestion.workspace_id
                        == context.workspaces["foreign"].id
                    )
                )
                assert foreign_count == 0

    asyncio.run(run())


def test_list_suggestions_returns_pending() -> None:
    async def run() -> None:
        async with scenario() as context:
            async with context.factory() as session:
                workspace = context.workspaces["general"]
                conversation_id = await general_conversation_id(session, workspace.id)
                org_id = workspace.organization_id
                creator_id = context.users["creator"].id
                source = await session.get(Message, context.messages["own"])
                source.sender_id = creator_id
                source.organization_id = org_id
                await session.commit()

            async with _service(context, workspace.id, FakeGateway()) as service:
                await service.extract_suggestions(conversation_id, workspace.id)
                pending = await service.list_suggestions(conversation_id, workspace.id)
                assert len(pending) == 2
                assert all(s.status == "pending" for s in pending)

    asyncio.run(run())


def test_extraction_propagates_input_guardrail_rejection() -> None:
    async def run() -> None:
        async with scenario() as context:
            async with context.factory() as session:
                workspace = context.workspaces["general"]
                conversation_id = await general_conversation_id(session, workspace.id)
                org_id = workspace.organization_id
                creator_id = context.users["creator"].id
                source = await session.get(Message, context.messages["own"])
                source.sender_id = creator_id
                source.organization_id = org_id
                await session.commit()

            # A policy with a zero-size input limit rejects every non-empty input,
            # exercising the integration between extraction and guardrails.
            registry = PolicyRegistry()
            registry.register(
                Policy(
                    id="input_validation_policy",
                    version=1,
                    name="tiny input limit",
                    description="rejects all input",
                    rules=(
                        PolicyRule(
                            id="input_size_limit",
                            type="input_size_limit",
                            config={"max_chars": 0},
                        ),
                    ),
                )
            )
            from app.guardrails.service import GuardrailsService

            guardrails_service = GuardrailsService(registry)
            async with _service(
                context, workspace.id, FakeGateway(), guardrails_service
            ) as service:
                with pytest.raises(Exception) as exc:
                    await service.extract_suggestions(conversation_id, workspace.id)
                assert exc.value.status_code == 400
                assert exc.value.code == "extraction_input_rejected"

    asyncio.run(run())

