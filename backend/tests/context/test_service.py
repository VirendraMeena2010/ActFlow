"""Unit tests for ContextAssemblyService with mocked dependencies.

No PostgreSQL is used; all service boundaries are mocked.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException

from app.context.service import ContextAssemblyService as _ContextAssemblyService
from app.context.types import (
    AssembledContext,
    ContextAssemblyConfig,
    ContextAssemblyError,
    ContextItem,
    ContextItemType,
    ContextSource,
    SourceResult,
)
from app.memory.types import MemoryError


@pytest.fixture(autouse=True)
def authorized_conversation(monkeypatch):
    async def authorize(session, conversation_id, *, user_id, lock=False):
        if session.user_id != user_id:
            raise HTTPException(404, "Conversation not found")
        return SimpleNamespace(
            id=conversation_id,
            workspace_id=session.workspace_id,
            organization_id=session.organization_id,
        )

    monkeypatch.setattr(
        "app.services.conversation.get_conversation", AsyncMock(side_effect=authorize)
    )

    async def workspace(session, workspace_id, user_id):
        if session.user_id != user_id or session.workspace_id != workspace_id:
            raise HTTPException(404, "Workspace not found")
        return SimpleNamespace(
            id=workspace_id, organization_id=session.organization_id, timezone="UTC"
        )

    monkeypatch.setattr(
        "app.context.service.get_authorized_workspace", AsyncMock(side_effect=workspace)
    )


def ContextAssemblyService(**kwargs) -> _ContextAssemblyService:
    # Explicit authorized backend doubles; no application DB/session is used.
    kwargs["session"] = SimpleNamespace(
        user_id=kwargs["user_id"],
        workspace_id=kwargs["workspace_id"],
        organization_id=kwargs["organization_id"],
    )
    kwargs.setdefault("memory_service", FakeMemoryService([]))
    kwargs.setdefault("work_service", FakeWorkService())
    kwargs.setdefault("integration_service", FakeIntegrationService())
    memory = kwargs["memory_service"]
    if isinstance(memory, FakeMemoryService):
        for record, _ in memory._records:
            record.organization_id = kwargs["organization_id"]
            record.workspace_id = kwargs["workspace_id"]
    work = kwargs["work_service"]
    if isinstance(work, FakeWorkService):
        for record in [*work._tasks, *work._commitments]:
            record.organization_id = kwargs["organization_id"]
            record.workspace_id = kwargs["workspace_id"]
    integration = kwargs.get("integration_service")
    if isinstance(integration, FakeIntegrationService):
        integration.user_id = kwargs["user_id"]
        integration.organization_id = kwargs["organization_id"]
        integration.gmail_client = kwargs.get("gmail_client")
        integration.calendar_client = kwargs.get("calendar_client")
    return _ContextAssemblyService(**kwargs)


class FakeMemoryService:
    """Mock of MemoryService that returns canned search results."""

    def __init__(self, records: list[tuple[Any, float]]) -> None:
        self._records = records

    async def search(
        self, payload: object, *, include_private: bool = True
    ) -> list[tuple[object, float]]:
        return self._records

    async def current_shared_versions(
        self, workspace_id: UUID, memory_ids: set[UUID]
    ) -> dict[str, object]:
        return {}


class FakeWorkService:
    """Mock of WorkService that returns canned task/commitment lists."""

    def __init__(
        self,
        tasks: list[Any] | None = None,
        commitments: list[Any] | None = None,
    ) -> None:
        self._tasks = tasks or []
        self._commitments = commitments or []

    async def list_tasks(self, workspace_id: UUID, *, limit: int = 50) -> SimpleNamespace:
        return SimpleNamespace(items=self._tasks[:limit])

    async def list_commitments(self, workspace_id: UUID, *, limit: int = 50) -> SimpleNamespace:
        return SimpleNamespace(items=self._commitments[:limit])


class FakeIntegrationService:
    """Mock of IntegrationService that reports connection status."""

    def __init__(self, gmail_connected: bool = False, calendar_connected: bool = False) -> None:
        self._gmail = gmail_connected
        self._calendar = calendar_connected

    async def get_connection_status(self, organization_id: UUID | None = None) -> dict[str, object]:
        return {
            "connected": self._gmail or self._calendar,
            "provider": "google",
            "services": {
                "gmail": {"connected": self._gmail},
                "calendar": {"connected": self._calendar},
            },
        }

    async def gmail_preview(self, *, organization_id, limit):
        if organization_id != self.organization_id:
            raise HTTPException(404, "Scope not found")
        return (
            self.gmail_client.list_messages(max_results=limit)["messages"]
            if self.gmail_client
            else []
        )

    async def calendar_preview(self, *, organization_id, limit, start_at, end_at):
        if organization_id != self.organization_id:
            raise HTTPException(404, "Scope not found")
        assert start_at < end_at
        return (
            self.calendar_client.list_events(max_results=limit, time_min=start_at.isoformat())
            if self.calendar_client
            else {"items": []}
        )


class FakeGmailClient:
    """Mock of GmailClient."""

    def __init__(self, messages: list[dict[str, object]] | None = None) -> None:
        self._messages = messages or []

    def get_profile(self) -> dict[str, object]:
        return {"email_address": "user@example.com"}

    def list_messages(self, max_results: int = 10) -> dict[str, object]:
        return {
            "messages": self._messages[:max_results],
            "result_size_estimate": len(self._messages),
        }


class FakeCalendarClient:
    """Mock of CalendarClient."""

    def __init__(self, events: list[dict[str, object]] | None = None) -> None:
        self._events = events or []

    def list_events(self, max_results: int = 10, time_min: str | None = None) -> dict[str, object]:
        return {
            "items": self._events[:max_results],
            "next_sync_token": "tok123",
        }


def _make_record(
    id_val: UUID | None = None,
    title: str = "Test item",
    description: str = "",
    status: str = "pending",
    priority: str = "medium",
    due_at: datetime | None = None,
    updated_at: datetime | None = None,
) -> SimpleNamespace:
    return SimpleNamespace(
        id=id_val or uuid4(),
        title=title,
        description=description,
        status=status,
        priority=priority,
        due_at=due_at,
        updated_at=updated_at or datetime.now(UTC),
        source_type="user_input",
        source_reference=str(uuid4()),
        version_number=1,
    )


def _make_memory_record(
    id_val: UUID | None = None,
    content: str = "Test memory content",
    summary: str | None = None,
    memory_type: str = "business_knowledge",
    scope: str = "workspace",
    status: str = "active",
    valid_from: datetime | None = None,
    valid_until: datetime | None = None,
    updated_at: datetime | None = None,
) -> SimpleNamespace:
    return SimpleNamespace(
        id=id_val or uuid4(),
        content=content,
        summary=summary,
        memory_type=memory_type,
        scope=scope,
        status=status,
        deleted_at=None,
        valid_from=valid_from or datetime.now(UTC) - timedelta(days=1),
        valid_until=valid_until,
        updated_at=updated_at or datetime.now(UTC),
        source_type="user_input",
        source_reference=str(uuid4()),
        verification_status="user_confirmed",
        fact_key=None,
        version_number=1,
    )


def test_assemble_context_returns_items_from_all_sources() -> None:
    user_id = uuid4()
    workspace_id = uuid4()
    org_id = uuid4()
    conversation_id = uuid4()
    now = datetime.now(UTC)

    svc = ContextAssemblyService(
        session=object(),
        user_id=user_id,
        workspace_id=workspace_id,
        organization_id=org_id,
        memory_service=FakeMemoryService(  # type: ignore[arg-type]
            [(_make_memory_record(content="Q3 budget planning notes"), 1.0)]
        ),
        work_service=FakeWorkService(  # type: ignore[arg-type]
            tasks=[
                _make_record(
                    title="Review Q3 budget",
                    description="Budget review",
                    updated_at=now,
                )
            ],
            commitments=[
                _make_record(
                    title="Commit to vendor",
                    description="Vendor commitment",
                    updated_at=now,
                )
            ],
        ),
    )

    import asyncio

    result = asyncio.run(
        svc.assemble_context(conversation_id=conversation_id, query="budget review")
    )

    assert isinstance(result, AssembledContext)
    assert result.item_count > 0
    assert result.conversation_id == str(conversation_id)
    assert result.user_id == str(user_id)
    assert result.workspace_id == str(workspace_id)
    assert result.organization_id == str(org_id)
    assert ContextSource.TASKS in result.succeeded_sources
    assert ContextSource.PERSISTENT_MEMORY in result.succeeded_sources


def test_assemble_context_excludes_gmail_when_not_connected() -> None:
    user_id = uuid4()
    workspace_id = uuid4()
    org_id = uuid4()
    conversation_id = uuid4()

    svc = ContextAssemblyService(
        session=object(),
        user_id=user_id,
        workspace_id=workspace_id,
        organization_id=org_id,
        integration_service=FakeIntegrationService(  # type: ignore[arg-type]
            gmail_connected=False, calendar_connected=False
        ),
    )

    import asyncio

    result = asyncio.run(svc.assemble_context(conversation_id=conversation_id, query="anything"))

    assert ContextSource.GMAIL not in result.succeeded_sources
    assert ContextSource.CALENDAR not in result.succeeded_sources


def test_assemble_context_includes_gmail_when_connected() -> None:
    user_id = uuid4()
    workspace_id = uuid4()
    org_id = uuid4()
    conversation_id = uuid4()

    svc = ContextAssemblyService(
        session=object(),
        user_id=user_id,
        workspace_id=workspace_id,
        organization_id=org_id,
        integration_service=FakeIntegrationService(  # type: ignore[arg-type]
            gmail_connected=True, calendar_connected=False
        ),
        gmail_client=FakeGmailClient(  # type: ignore[arg-type]
            messages=[{"id": "msg1", "snippet": "Budget approval needed", "thread_id": "t1"}]
        ),
    )

    import asyncio

    result = asyncio.run(
        svc.assemble_context(conversation_id=conversation_id, query="budget approval")
    )

    assert ContextSource.GMAIL in result.succeeded_sources
    gmail_items = [i for i in result.items if i.source == ContextSource.GMAIL]
    assert len(gmail_items) == 1
    assert "Budget approval" in gmail_items[0].content


def test_assemble_context_isolates_source_failures() -> None:
    """A failing Gmail source should not prevent other sources from contributing."""

    class FailingGmailClient:
        def get_profile(self) -> dict[str, object]:
            return {"email_address": "user@example.com"}

        def list_messages(self, max_results: int = 10) -> None:
            raise RuntimeError("Gmail API down")

    user_id = uuid4()
    workspace_id = uuid4()
    org_id = uuid4()
    conversation_id = uuid4()

    svc = ContextAssemblyService(
        session=object(),
        user_id=user_id,
        workspace_id=workspace_id,
        organization_id=org_id,
        integration_service=FakeIntegrationService(  # type: ignore[arg-type]
            gmail_connected=True, calendar_connected=False
        ),
        gmail_client=FailingGmailClient(),  # type: ignore[arg-type]
        work_service=FakeWorkService(  # type: ignore[arg-type]
            tasks=[_make_record(title="Review Q3 budget", updated_at=datetime.now(UTC))]
        ),
    )

    import asyncio

    result = asyncio.run(svc.assemble_context(conversation_id=conversation_id, query="budget"))

    assert ContextSource.GMAIL in result.failed_sources
    assert ContextSource.TASKS in result.succeeded_sources
    assert result.item_count > 0  # tasks still contributed


def test_assemble_context_bounded_by_max_characters() -> None:
    user_id = uuid4()
    workspace_id = uuid4()
    org_id = uuid4()
    conversation_id = uuid4()

    # Create many task items that would exceed the default 8000 char limit
    many_tasks = [
        _make_record(
            title=f"Task {i}",
            description="x" * 500,
            updated_at=datetime.now(UTC),
        )
        for i in range(30)
    ]

    svc = ContextAssemblyService(
        session=object(),
        user_id=user_id,
        workspace_id=workspace_id,
        organization_id=org_id,
        work_service=FakeWorkService(tasks=many_tasks),  # type: ignore[arg-type]
    )

    import asyncio

    result = asyncio.run(svc.assemble_context(conversation_id=conversation_id, query="task"))

    assert result.total_characters <= 8000  # default max_total_characters
    assert result.item_count < len(many_tasks)  # bounded


def test_assemble_context_tenant_isolation_scopes_to_workspace() -> None:
    """Verify that all services are constructed with the correct workspace/org/user IDs."""
    user_id = uuid4()
    workspace_id = uuid4()
    org_id = uuid4()
    conversation_id = uuid4()

    captured: dict[str, object] = {}

    class CapturingWorkService:
        async def list_tasks(self, workspace_id: UUID, *, limit: int = 50) -> SimpleNamespace:
            captured["workspace_id"] = workspace_id
            captured["limit"] = limit
            return SimpleNamespace(items=[])

        async def list_commitments(self, workspace_id: UUID, *, limit: int = 50) -> SimpleNamespace:
            return SimpleNamespace(items=[])

    svc = ContextAssemblyService(
        session=object(),
        user_id=user_id,
        workspace_id=workspace_id,
        organization_id=org_id,
        work_service=CapturingWorkService(),  # type: ignore[arg-type]
    )

    import asyncio

    asyncio.run(svc.assemble_context(conversation_id=conversation_id, query="anything"))

    assert captured["workspace_id"] == workspace_id


def test_source_result_tracks_success_and_failure() -> None:
    success = SourceResult(
        source=ContextSource.TASKS,
        items=[
            ContextItem(
                source=ContextSource.TASKS,
                item_type=ContextItemType.TASK,
                id="1",
                title="T",
                content="C",
                relevance_score=0.8,
            )
        ],
        succeeded=True,
        latency_ms=10.0,
    )
    assert success.succeeded
    assert success.item_count == 1

    failure = SourceResult(
        source=ContextSource.GMAIL,
        items=[],
        succeeded=False,
        error="API error",
        latency_ms=5.0,
    )
    assert not failure.succeeded
    assert failure.item_count == 0
    assert failure.error == "API error"


def test_context_item_creation() -> None:
    item = ContextItem(
        source=ContextSource.COMMITMENTS,
        item_type=ContextItemType.COMMITMENT,
        id="abc",
        title="Review contract",
        content="Need to review the vendor contract by Friday.",
        relevance_score=0.9,
        updated_at=datetime.now(UTC),
        status="pending",
        metadata={"priority": "high"},
    )
    assert item.source == ContextSource.COMMITMENTS
    assert item.item_type == ContextItemType.COMMITMENT
    assert item.id == "abc"
    assert item.relevance_score == 0.9
    assert item.metadata["priority"] == "high"


def test_authorized_other_organization_conversation_is_rejected_before_retrieval(monkeypatch):
    user, workspace, organization = uuid4(), uuid4(), uuid4()
    service = ContextAssemblyService(
        user_id=user, workspace_id=workspace, organization_id=organization
    )
    retrieval = AsyncMock()
    monkeypatch.setattr(service.memory_service, "search", retrieval)
    monkeypatch.setattr(
        "app.services.conversation.get_conversation",
        AsyncMock(
            return_value=SimpleNamespace(id=uuid4(), workspace_id=uuid4(), organization_id=uuid4())
        ),
    )
    import asyncio

    with pytest.raises(ContextAssemblyError):
        asyncio.run(service.assemble_context(conversation_id=uuid4(), query="budget"))
    retrieval.assert_not_awaited()


@pytest.mark.parametrize(
    "failure", [HTTPException(403, "Denied"), MemoryError("Unavailable", status_code=503)]
)
def test_memory_authorization_and_source_failure_fail_closed(monkeypatch, failure):
    service = ContextAssemblyService(user_id=uuid4(), workspace_id=uuid4(), organization_id=uuid4())
    monkeypatch.setattr(service.memory_service, "search", AsyncMock(side_effect=failure))
    import asyncio

    with pytest.raises((ContextAssemblyError, MemoryError)):
        asyncio.run(service.assemble_context(conversation_id=uuid4(), query="budget"))


def test_history_is_never_returned_as_reference_context():
    import asyncio

    conversation_id = uuid4()
    user, workspace, organization = uuid4(), uuid4(), uuid4()
    service = ContextAssemblyService(
        user_id=user, workspace_id=workspace, organization_id=organization
    )
    history = [
        SimpleNamespace(
            conversation_id=conversation_id,
            organization_id=organization,
            sender_type="user",
            sender_id=user,
            content="Do not duplicate this",
            status="completed",
        )
    ]
    result = asyncio.run(
        service.assemble_context(
            conversation_id=conversation_id, query="budget", history_messages=history
        )
    )
    assert all(item.source != ContextSource.CONVERSATION_HISTORY for item in result.items)
    assert "Do not duplicate" not in result.context_message


def test_complete_conflicting_memory_and_provenance_are_preserved():
    import asyncio

    first = _make_memory_record(content="Budget is 10,000, unless the board rejects the increase.")
    second = _make_memory_record(content="Budget is 8,000 until the board approves the increase.")
    first.fact_key = second.fact_key = "budget"
    service = ContextAssemblyService(
        user_id=uuid4(),
        workspace_id=uuid4(),
        organization_id=uuid4(),
        memory_service=FakeMemoryService([(first, 1.0), (second, 0.9)]),
    )
    result = asyncio.run(service.assemble_context(conversation_id=uuid4(), query="budget"))
    assert result.memory_context is not None
    text = result.memory_context.message.content
    assert first.content in text and second.content in text
    assert "Conflicting topic facts" in text
    assert first.source_reference in text and second.source_reference in text
    assert len(result.memory_context.references) == 2


def test_optional_source_timeout_preserves_memory_and_cancellation_propagates(monkeypatch):
    import asyncio

    service = ContextAssemblyService(
        user_id=uuid4(),
        workspace_id=uuid4(),
        organization_id=uuid4(),
        config=ContextAssemblyConfig(source_timeout_seconds=0.01),
    )

    async def slow(*args, **kwargs):
        await asyncio.sleep(0.1)

    monkeypatch.setattr(service.work_service, "list_tasks", slow)
    result = asyncio.run(service.assemble_context(conversation_id=uuid4(), query="budget"))
    assert ContextSource.TASKS in result.failed_sources
    assert ContextSource.PERSISTENT_MEMORY in result.succeeded_sources
    monkeypatch.setattr(
        service.memory_service, "search", AsyncMock(side_effect=asyncio.CancelledError())
    )
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(service.assemble_context(conversation_id=uuid4(), query="budget"))


def test_calendar_uses_saved_owned_daily_bounds_not_current_date(monkeypatch):
    import asyncio

    day_id, conversation_id = uuid4(), uuid4()
    service = ContextAssemblyService(
        user_id=uuid4(),
        workspace_id=uuid4(),
        organization_id=uuid4(),
        integration_service=FakeIntegrationService(calendar_connected=True),
    )
    start = datetime(2025, 3, 8, 14, tzinfo=UTC)
    end = datetime(2025, 3, 9, 13, tzinfo=UTC)
    day_reader = AsyncMock(return_value=SimpleNamespace(day_start_at=start, day_end_at=end))
    monkeypatch.setattr("app.services.conversation._authorized_day", day_reader)
    monkeypatch.setattr(
        "app.services.conversation.get_conversation",
        AsyncMock(
            return_value=SimpleNamespace(
                id=conversation_id,
                workspace_id=service.workspace_id,
                organization_id=service.organization_id,
                daily_workspace_id=day_id,
            )
        ),
    )
    preview = AsyncMock(return_value={"items": []})
    monkeypatch.setattr(service.integration_service, "calendar_preview", preview)
    asyncio.run(service.assemble_context(conversation_id=conversation_id, query="calendar"))
    assert preview.call_args.kwargs["start_at"] == start
    assert preview.call_args.kwargs["end_at"] == end
    assert day_reader.call_args.args[3] == day_id
    assert day_reader.call_args.args[2] == service.user_id


def test_raw_provider_client_cannot_replace_authorized_preview(monkeypatch):
    import asyncio

    raw = MagicMock()
    integration = FakeIntegrationService(gmail_connected=True)
    service = ContextAssemblyService(
        user_id=uuid4(),
        workspace_id=uuid4(),
        organization_id=uuid4(),
        integration_service=integration,
        gmail_client=raw,
    )
    preview = AsyncMock(return_value=[])
    monkeypatch.setattr(integration, "gmail_preview", preview)
    asyncio.run(service.assemble_context(conversation_id=uuid4(), query="email"))
    preview.assert_awaited_once_with(
        organization_id=service.organization_id, limit=service.config.gmail_limit
    )
    raw.list_messages.assert_not_called()
