from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from datetime import UTC, datetime, timedelta
from datetime import time as clock_time
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

import structlog

from app.context.relevance import (
    deduplicate_context_items,
    extract_query_tokens,
    filter_and_rank_items,
    merge_context_items,
    select_sources,
)
from app.context.types import (
    CONTEXT_PREFIX,
    AssembledContext,
    ContextAssemblyConfig,
    ContextAssemblyError,
    ContextItem,
    ContextItemType,
    ContextSource,
    SemanticRetriever,
    SourceResult,
    render_context_item,
)
from app.integrations.calendar_client import CalendarClient
from app.integrations.gmail_client import GmailClient
from app.integrations.service import IntegrationService
from app.memory.context import MemoryContext, build_memory_context
from app.memory.service import MemoryService, is_current
from app.memory.types import MemoryError, MemoryScope
from app.observability.langfuse import observer
from app.schemas.memory import MemorySearchRequest
from app.services.access import get_authorized_workspace
from app.services.work import WorkService

logger = structlog.get_logger(__name__)
ALL_CONTEXT_SOURCES = [
    ContextSource.PERSISTENT_MEMORY,
    ContextSource.TASKS,
    ContextSource.COMMITMENTS,
    ContextSource.GMAIL,
    ContextSource.CALENDAR,
]
DEFAULT_CONFIG = ContextAssemblyConfig()


class ContextAssemblyService:
    """Authorized, bounded reference retrieval. History remains in its own roles."""

    def __init__(
        self,
        *,
        session: Any,
        user_id: UUID,
        workspace_id: UUID,
        organization_id: UUID,
        memory_service: MemoryService | None = None,
        work_service: WorkService | None = None,
        integration_service: IntegrationService | None = None,
        gmail_client: GmailClient | None = None,
        calendar_client: CalendarClient | None = None,
        config: ContextAssemblyConfig | None = None,
        session_factory: Callable[[], AbstractAsyncContextManager[Any]] | None = None,
        semantic_retriever: SemanticRetriever | None = None,
    ) -> None:
        self.session = session
        self.session_factory = session_factory
        self.user_id = user_id
        self.workspace_id = workspace_id
        self.organization_id = organization_id
        self.memory_service = memory_service or MemoryService(session, user_id)
        self.work_service = work_service or WorkService(session, user_id)
        self.integration_service = integration_service or IntegrationService(session, user_id)
        self.gmail_client = gmail_client
        self.calendar_client = calendar_client
        self.config = config or DEFAULT_CONFIG
        self.semantic_retriever = semantic_retriever

    async def assemble_context(
        self,
        *,
        conversation_id: UUID,
        query: str,
        history_messages: list[Any] | None = None,
        config: ContextAssemblyConfig | None = None,
        daily_workspace_id: UUID | None = None,
        read_only_integrations: bool = False,
    ) -> AssembledContext:
        from types import SimpleNamespace

        from app.services.conversation import _authorized_day, get_conversation

        cfg = config or self.config
        now = datetime.now(UTC)
        started = time.perf_counter()
        conversation: Any = None
        if daily_workspace_id is None:
            async with asyncio.timeout(cfg.source_timeout_seconds):
                conversation = await get_conversation(
                    self.session, conversation_id, user_id=self.user_id
                )
        else:
            workspace = await get_authorized_workspace(
                self.session, self.workspace_id, self.user_id
            )
            if workspace.organization_id != self.organization_id:
                raise ContextAssemblyError("Context not found.", status_code=404)
            day = await _authorized_day(self.session, workspace, self.user_id, daily_workspace_id)
            if day.id != conversation_id:
                raise ContextAssemblyError("Context not found.", status_code=404)
            conversation = SimpleNamespace(
                id=day.id,
                workspace_id=day.workspace_id,
                organization_id=day.organization_id,
                daily_workspace_id=day.id,
            )
        if (
            conversation is None
            or conversation.id != conversation_id
            or conversation.workspace_id != self.workspace_id
            or conversation.organization_id != self.organization_id
        ):
            raise ContextAssemblyError("Context not found.", status_code=404)
        for message in history_messages or []:
            if (
                message.conversation_id != conversation_id
                or message.organization_id != self.organization_id
                or (message.sender_type == "user" and message.sender_id != self.user_id)
            ):
                raise ContextAssemblyError("Context not found.", status_code=404)

        connected: dict[str, bool] = {"gmail": False, "calendar": False}
        unavailable_integrations: list[SourceResult] = []
        if self.integration_service is not None:
            if self.integration_service.user_id != self.user_id:
                raise ContextAssemblyError("Context not found.", status_code=404)
            try:
                async with asyncio.timeout(cfg.source_timeout_seconds):
                    status = await self.integration_service.get_connection_status(
                        organization_id=self.organization_id
                    )
                services = status.get("services", {})
                if not isinstance(services, dict):
                    raise ValueError("Invalid integration status")
                for name in connected:
                    info = services.get(name, {})
                    connected[name] = isinstance(info, dict) and info.get("connected") is True
            except Exception as exc:
                self._raise_authorization_failure(exc)
                logger.warning("integration_status_unavailable", error_type=type(exc).__name__)
                unavailable_integrations = [
                    SourceResult(source=source, items=[], succeeded=False, error="unavailable")
                    for source, enabled in (
                        (ContextSource.GMAIL, cfg.enable_gmail),
                        (ContextSource.CALENDAR, cfg.enable_calendar),
                    )
                    if enabled
                ]

        tokens = extract_query_tokens(query)
        retrieval_map: dict[ContextSource, Callable[[], Awaitable[SourceResult]]] = {
            ContextSource.PERSISTENT_MEMORY: lambda: self._retrieve_memories(query, cfg),
            ContextSource.TASKS: lambda: self._retrieve_work_items("tasks", tokens, cfg),
            ContextSource.COMMITMENTS: lambda: self._retrieve_work_items(
                "commitments", tokens, cfg
            ),
        }
        if connected["gmail"] and self.integration_service is not None:
            retrieval_map[ContextSource.GMAIL] = lambda: self._retrieve_gmail(
                tokens, cfg, read_only=read_only_integrations
            )
        if connected["calendar"] and self.integration_service is not None:
            retrieval_map[ContextSource.CALENDAR] = lambda: self._retrieve_calendar(
                tokens,
                cfg,
                day_id=getattr(conversation, "daily_workspace_id", None),
                read_only=read_only_integrations,
            )
        selected = select_sources(
            available_sources=ALL_CONTEXT_SOURCES,
            enable_gmail=connected["gmail"],
            enable_calendar=connected["calendar"],
        )[: cfg.max_sources]
        retrieval_map = {
            source: fetch for source, fetch in retrieval_map.items() if source in selected
        }
        # SQLAlchemy sessions cannot be used concurrently. Independent sessions
        # permit parallel retrieval; injected services remain serialized otherwise.
        if self.session_factory is not None:
            results = await asyncio.gather(
                *(
                    self._bounded_source(source, fetch, cfg)
                    for source, fetch in retrieval_map.items()
                ),
                return_exceptions=True,
            )
            for result in results:
                if isinstance(result, BaseException):
                    raise result
            source_results = [result for result in results if isinstance(result, SourceResult)]
        else:
            source_results = [
                await self._bounded_source(source, fetch, cfg)
                for source, fetch in retrieval_map.items()
            ]
        source_results.extend(unavailable_integrations)

        memory_result = next(
            result for result in source_results if result.source == ContextSource.PERSISTENT_MEMORY
        )
        records_with_scores = list(memory_result.memory_records)
        if cfg.enable_semantic and self.semantic_retriever is not None and records_with_scores:
            try:
                async with asyncio.timeout(cfg.source_timeout_seconds):
                    ranked = await self.semantic_retriever.retrieve_with_records(
                        records=[record for record, _ in records_with_scores],
                        query=query[:1000],
                        limit=cfg.semantic_limit,
                        min_score=cfg.semantic_min_score,
                        now=now,
                        session=self.session,
                    )
                # The retriever supplies ranks only. Its content and provenance
                # never replace the authorized authoritative candidate records.
                ranks = {item.id: index for index, item in enumerate(ranked)}
                records_with_scores.sort(key=lambda pair: ranks.get(str(pair[0].id), len(ranks)))
            except Exception as exc:
                self._raise_authorization_failure(exc)
                logger.warning("semantic_retrieval_unavailable", error_type=type(exc).__name__)
        memory_context = build_memory_context(records_with_scores)
        memory_characters = len(memory_context.message.content) if memory_context.message else 0
        if memory_characters > cfg.max_total_characters:
            memory_context = MemoryContext(None, ())
            memory_characters = 0
        memory_ids = {str(reference.id) for reference in memory_context.references}
        memory_items = [item for item in memory_result.items if item.id in memory_ids]
        other_items = [
            item
            for result in source_results
            if result.succeeded
            for item in result.items
            if item.source != ContextSource.PERSISTENT_MEMORY
        ]
        ranked_items = filter_and_rank_items(
            items=deduplicate_context_items(other_items),
            query_tokens=tokens,
            now=now,
            min_score=cfg.min_relevance_score,
            max_items=cfg.max_items_per_source * len(selected),
        )
        failed = tuple(result.source for result in source_results if not result.succeeded)
        note = self.failure_note(failed)
        overhead = len(CONTEXT_PREFIX) + len(note)
        bounded_items, characters = merge_context_items(
            source_results=ranked_items,
            max_total_characters=max(0, cfg.max_total_characters - memory_characters - overhead),
            max_items=cfg.max_items_per_source * len(selected),
        )
        context_message = ""
        if overhead + memory_characters <= cfg.max_total_characters and (bounded_items or failed):
            context_message = (
                CONTEXT_PREFIX
                + "".join(render_context_item(item) + "\n" for item in bounded_items)
                + note
            )
        generic_characters = len(context_message)
        assembled = AssembledContext(
            conversation_id=str(conversation_id),
            user_id=str(self.user_id),
            workspace_id=str(self.workspace_id),
            organization_id=str(self.organization_id),
            items=tuple([*memory_items, *bounded_items]),
            source_results=tuple(source_results),
            total_characters=memory_characters + generic_characters,
            item_count=len(memory_items) + len(bounded_items),
            failed_sources=failed,
            assembled_at=now,
            memory_context=memory_context,
            context_message=context_message,
        )
        observer.record_workflow_step(
            trace_id=conversation_id.hex,
            workflow="context_assembly",
            step="retrieval",
            output_metadata={
                "item_count": assembled.item_count,
                "failed_source_count": len(failed),
            },
            duration_ms=(time.perf_counter() - started) * 1000,
        )
        return assembled

    @staticmethod
    def failure_note(sources: tuple[ContextSource, ...]) -> str:
        if not sources:
            return ""
        return "\nNote: context retrieval failed for: " + ", ".join(
            source.value for source in sources
        )

    @staticmethod
    def _raise_authorization_failure(exc: Exception) -> None:
        if getattr(exc, "status_code", None) in {401, 403, 404}:
            raise ContextAssemblyError("Context not found.", status_code=404) from exc

    async def _bounded_source(
        self,
        source: ContextSource,
        fetch: Callable[[], Awaitable[SourceResult]],
        cfg: ContextAssemblyConfig,
    ) -> SourceResult:
        started = time.perf_counter()
        try:
            async with asyncio.timeout(cfg.source_timeout_seconds):
                result = await fetch()
            return result
        except Exception as exc:
            self._raise_authorization_failure(exc)
            if source == ContextSource.PERSISTENT_MEMORY:
                raise MemoryError(
                    "Memory context is temporarily unavailable.",
                    status_code=503,
                    code="memory_context_unavailable",
                ) from exc
            logger.warning(
                "context_source_unavailable", source=source.value, error_type=type(exc).__name__
            )
            return SourceResult(
                source=source,
                items=[],
                succeeded=False,
                error="unavailable",
                latency_ms=(time.perf_counter() - started) * 1000,
            )

    async def _retrieve_memories(self, query: str, cfg: ContextAssemblyConfig) -> SourceResult:
        started = time.perf_counter()
        payload = MemorySearchRequest(
            workspace_id=self.workspace_id, query=query[:1000] or "context", limit=cfg.memory_limit
        )
        async with self._isolated_session() as session:
            service = (
                MemoryService(session, self.user_id)
                if self.session_factory
                else self.memory_service
            )
            candidates = await service.search(payload, include_private=False)
            records: list[tuple[Any, float]] = []
            items = []
            for record, score in candidates[: cfg.memory_limit]:
                if record.organization_id != self.organization_id:
                    raise ContextAssemblyError("Context not found.", status_code=404)
                if record.scope not in {MemoryScope.WORKSPACE, MemoryScope.ORGANIZATION}:
                    continue
                if (
                    record.scope == MemoryScope.WORKSPACE
                    and record.workspace_id != self.workspace_id
                ):
                    raise ContextAssemblyError("Context not found.", status_code=404)
                if not is_current(record):
                    continue
                records.append((record, score))
                items.append(
                    ContextItem(
                        source=ContextSource.PERSISTENT_MEMORY,
                        item_type=ContextItemType.MEMORY,
                        id=str(record.id),
                        title=record.summary or record.memory_type,
                        content=record.content,
                        relevance_score=score,
                        updated_at=record.updated_at,
                        status=record.status,
                        metadata={
                            "version": record.version_number,
                            "memory_type": record.memory_type,
                            "scope": record.scope,
                            "verification": record.verification_status,
                            "fact_key": record.fact_key,
                            "source_type": record.source_type,
                            "source_reference": record.source_reference,
                        },
                    )
                )
        return SourceResult(
            source=ContextSource.PERSISTENT_MEMORY,
            items=items,
            succeeded=True,
            latency_ms=(time.perf_counter() - started) * 1000,
            memory_records=tuple(records),
        )

    async def _retrieve_work_items(
        self, name: str, tokens: set[str], cfg: ContextAssemblyConfig
    ) -> SourceResult:
        started = time.perf_counter()
        source = ContextSource.TASKS if name == "tasks" else ContextSource.COMMITMENTS
        item_type = ContextItemType.TASK if name == "tasks" else ContextItemType.COMMITMENT
        async with self._isolated_session() as session:
            service = (
                WorkService(session, self.user_id) if self.session_factory else self.work_service
            )
            limit = cfg.task_limit if name == "tasks" else cfg.commitment_limit
            response = await getattr(service, "list_" + name)(self.workspace_id, limit=limit)
        items = []
        for record in response.items[:limit]:
            if (
                record.organization_id != self.organization_id
                or record.workspace_id != self.workspace_id
            ):
                raise ContextAssemblyError("Context not found.", status_code=404)
            items.append(
                ContextItem(
                    source=source,
                    item_type=item_type,
                    id=str(record.id),
                    title=record.title,
                    content=record.description or "",
                    relevance_score=0.0,
                    updated_at=record.updated_at,
                    status=record.status,
                    metadata={
                        "priority": record.priority,
                        "due_at": record.due_at.isoformat() if record.due_at else None,
                        "source_type": record.source_type,
                        "source_reference": record.source_reference,
                        "version": record.version_number,
                    },
                )
            )
        return SourceResult(
            source=source,
            items=filter_and_rank_items(
                items=items,
                query_tokens=tokens,
                now=datetime.now(UTC),
                min_score=cfg.min_relevance_score,
                max_items=cfg.max_items_per_source,
            ),
            succeeded=True,
            latency_ms=(time.perf_counter() - started) * 1000,
        )

    async def _retrieve_gmail(
        self, tokens: set[str], cfg: ContextAssemblyConfig, *, read_only: bool = False
    ) -> SourceResult:
        assert self.integration_service is not None
        async with self._isolated_session() as session:
            service = (
                IntegrationService(session, self.user_id)
                if self.session_factory
                else self.integration_service
            )
            if read_only:
                raw = await service.gmail_preview(
                    organization_id=self.organization_id, limit=cfg.gmail_limit, read_only=True
                )
            else:
                raw = await service.gmail_preview(
                    organization_id=self.organization_id, limit=cfg.gmail_limit
                )
        messages = raw
        if not isinstance(messages, list):
            raise ValueError("Invalid email context response")
        items = [
            ContextItem(
                source=ContextSource.GMAIL,
                item_type=ContextItemType.EMAIL,
                id=str(message.get("id", "")),
                title=str(message.get("subject") or "Email"),
                content=str(message.get("snippet", "")),
                relevance_score=0.0,
                metadata={
                    "thread_id": message.get("thread_id"),
                    "source_type": "gmail",
                    "completeness": "preview_only",
                    "uncertainty": "Email preview may omit qualifications; "
                    "do not infer missing content or obligations.",
                },
            )
            for message in messages[: cfg.gmail_limit]
            if isinstance(message, dict)
        ]
        return SourceResult(
            source=ContextSource.GMAIL,
            items=filter_and_rank_items(
                items=items,
                query_tokens=tokens,
                now=datetime.now(UTC),
                min_score=cfg.min_relevance_score,
                max_items=cfg.max_items_per_source,
            ),
            succeeded=True,
        )

    async def _retrieve_calendar(
        self,
        tokens: set[str],
        cfg: ContextAssemblyConfig,
        *,
        day_id: UUID | None = None,
        read_only: bool = False,
    ) -> SourceResult:
        assert self.integration_service is not None
        async with self._isolated_session() as session:
            workspace = await get_authorized_workspace(session, self.workspace_id, self.user_id)
            if (
                workspace.id != self.workspace_id
                or workspace.organization_id != self.organization_id
            ):
                raise ContextAssemblyError("Context not found.", status_code=404)
            if day_id is not None:
                from app.services.conversation import _authorized_day

                day = await _authorized_day(session, workspace, self.user_id, day_id)
                start, end = day.day_start_at, day.day_end_at
            else:
                timezone = ZoneInfo(workspace.timezone)
                today = datetime.now(UTC).astimezone(timezone).date()
                start = datetime.combine(today, clock_time.min, tzinfo=timezone)
                end = start + timedelta(days=1)
            if start.tzinfo is None or end.tzinfo is None or start >= end:
                raise ContextAssemblyError("Daily context bounds are unavailable.", status_code=503)
            service = (
                IntegrationService(session, self.user_id)
                if self.session_factory
                else self.integration_service
            )
            if read_only:
                raw = await service.calendar_preview(
                    self.organization_id,
                    start_at=start.astimezone(UTC),
                    end_at=end.astimezone(UTC),
                    limit=cfg.calendar_limit,
                    read_only=True,
                )
            else:
                raw = await service.calendar_preview(
                    self.organization_id,
                    start_at=start.astimezone(UTC),
                    end_at=end.astimezone(UTC),
                    limit=cfg.calendar_limit,
                )
        events = raw.get("items", [])
        if not isinstance(events, list):
            raise ValueError("Invalid calendar context response")
        items = []
        for event in events[: cfg.calendar_limit]:
            if not isinstance(event, dict) or event.get("status") == "cancelled":
                continue
            start = event.get("start", {})
            items.append(
                ContextItem(
                    source=ContextSource.CALENDAR,
                    item_type=ContextItemType.CALENDAR_EVENT,
                    id=str(event.get("id", "")),
                    title=str(event.get("summary", "(no title)")),
                    content=str(event.get("description", "")),
                    relevance_score=0.0,
                    status=str(event.get("status", "")),
                    metadata={
                        "source_type": "calendar",
                        "start": start.get("dateTime") or start.get("date")
                        if isinstance(start, dict)
                        else None,
                    },
                )
            )
        return SourceResult(
            source=ContextSource.CALENDAR,
            items=filter_and_rank_items(
                items=items,
                query_tokens=tokens,
                now=datetime.now(UTC),
                min_score=cfg.min_relevance_score,
                max_items=cfg.max_items_per_source,
            ),
            succeeded=True,
        )

    @asynccontextmanager
    async def _isolated_session(self) -> AsyncIterator[Any]:
        if self.session_factory is not None:
            async with self.session_factory() as session:
                yield session
        else:
            yield self.session
