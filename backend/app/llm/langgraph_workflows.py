"""Authorized extraction orchestration with durable PostgreSQL checkpoints.

By default, extraction workflows use a PostgreSQL-backed LangGraph checkpointer
(``AsyncPostgresSaver`` via ``app.checkpoint.postgres.PostgresCheckpointer``),
which persists checkpoints across application restarts. In test mode
(``langgraph_checkpointer_test_mode=True``), a process-local ``MemorySaver``
is used instead.

Thread IDs are SHA-256 hashes of ``organization_id:workspace_id:user_id:thread_id``,
which provides tenant isolation at the LangGraph key-namespace level. Every
read/write is additionally validated against organization/workspace/user
ownership.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from collections.abc import Awaitable, Callable
from typing import Any, Literal
from uuid import UUID, uuid4

import structlog
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, StateGraph
from pydantic import BaseModel, ConfigDict, Field

from app.ai.extraction import GroundedExtractionResult
from app.checkpoint.postgres import (
    CheckpointerNotInitializedError,
    get_checkpointer,
)
from app.core.config import get_settings
from app.guardrails.policy import EnforcementDecision, GuardrailContext, build_default_registry
from app.guardrails.service import GuardrailsService
from app.llm.factory import get_llm_gateway
from app.llm.langchain_integration import ActFlowChatModel, ExtractionChain
from app.observability.langfuse import LangfuseLangGraphHandler, observer

logger = structlog.get_logger(__name__)


class ExtractionWorkflowState(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    conversation_history: str = Field(max_length=9000)
    workspace_id: UUID
    user_id: UUID
    organization_id: UUID
    suggestions: list[dict[str, Any]] = Field(default_factory=list, max_length=50)
    status: Literal["pending", "rejected", "failed", "completed"] = "pending"
    error: str | None = None
    guardrail_decision: dict[str, Any] | None = None
    step: str = "start"
    thread_id: str | None = Field(default=None, max_length=128)
    request_id: UUID = Field(default_factory=uuid4)


class ExtractionWorkflow:
    """Read-only proposals. Authorizers are mandatory for run/checkpoint/resume.

    Checkpoints are stored durably in PostgreSQL via
    ``app.checkpoint.postgres.PostgresCheckpointer``. In test mode
    (``langgraph_checkpointer_test_mode=True``), a process-local
    ``MemorySaver`` is used instead. MemorySaver is never silently used in
    production.

    Owning domain services still validate sources and approve writes.
    """

    def __init__(
        self,
        gateway: Any = None,
        guardrails_service: GuardrailsService | None = None,
        checkpointer: Any = None,
        *,
        authorizer: Callable[..., Awaitable[bool]] | None = None,
    ) -> None:
        self.gateway = gateway or get_llm_gateway()
        self.guardrails_service = guardrails_service or GuardrailsService(build_default_registry())
        settings = get_settings()
        if checkpointer is not None:
            self.checkpointer = checkpointer
        elif settings.langgraph_checkpointer_test_mode:
            self.checkpointer = MemorySaver()
        else:
            # In production, the checkpointer is initialized during application
            # lifespan (app.lifespan) before any requests are served. In tests
            # or during development, setup() may not have run yet; fall back to
            # MemorySaver with a warning rather than crashing.
            cp = get_checkpointer()
            try:
                self.checkpointer = cp.saver
            except CheckpointerNotInitializedError:
                logger.warning(
                    "checkpointer_not_initialized",
                    reason="using MemorySaver fallback; call PostgresCheckpointer.setup() "
                    "during application startup for durable checkpoints",
                )
                self.checkpointer = MemorySaver()
        self.authorizer = authorizer
        self.extraction_chain = ExtractionChain(
            model=ActFlowChatModel(gateway=self.gateway, temperature=0.1)
        )
        self.graph: Any = self._build_graph()
        self._locks: dict[str, asyncio.Lock] = {}

    async def _authorize(self, workspace_id: UUID, user_id: UUID, organization_id: UUID) -> None:
        if self.authorizer is None:
            raise PermissionError("Workflow authorization is not configured.")
        async with asyncio.timeout(5.0):
            allowed = await self.authorizer(
                workspace_id=workspace_id, user_id=user_id, organization_id=organization_id
            )
        if allowed is not True:
            raise PermissionError("Workflow scope is unavailable.")

    @staticmethod
    def _config(
        thread_id: str, workspace_id: UUID, user_id: UUID, organization_id: UUID
    ) -> dict[str, Any]:
        if not isinstance(thread_id, str) or not thread_id.strip() or len(thread_id) > 128:
            raise ValueError("Invalid workflow thread identifier.")
        scope = f"{organization_id}:{workspace_id}:{user_id}:{thread_id}"
        return {
            "configurable": {
                "thread_id": "extraction:" + hashlib.sha256(scope.encode()).hexdigest()
            },
            "recursion_limit": 12,
        }

    def _lock(self, config: dict[str, Any]) -> asyncio.Lock:
        key = config["configurable"]["thread_id"]
        if key not in self._locks:
            if len(self._locks) >= 128:
                raise RuntimeError("Workflow checkpoint capacity reached.")
            self._locks[key] = asyncio.Lock()
        return self._locks[key]

    def _build_graph(self) -> Any:
        builder = StateGraph(ExtractionWorkflowState)
        for name in ("validate_input", "extract", "validate_output", "dedupe", "return"):
            builder.add_node(name, getattr(self, "_" + name))
        builder.set_entry_point("validate_input")
        builder.add_conditional_edges(
            "validate_input", self._route_after_input, {"allow": "extract", "reject": END}
        )
        builder.add_edge("extract", "validate_output")
        builder.add_conditional_edges(
            "validate_output", self._route_after_output, {"allow": "dedupe", "reject": END}
        )
        builder.add_edge("dedupe", "return")
        builder.add_edge("return", END)
        return builder.compile(checkpointer=self.checkpointer)

    @staticmethod
    def _context(state: ExtractionWorkflowState) -> GuardrailContext:
        return GuardrailContext(
            request_id=str(state.request_id),
            correlation_id=str(state.request_id),
            workflow="extraction",
            user_id=str(state.user_id),
            organization_id=str(state.organization_id),
            workspace_id=str(state.workspace_id),
        )

    async def _validate_input(self, state: ExtractionWorkflowState) -> ExtractionWorkflowState:
        result = self.guardrails_service.evaluate_input(
            context=self._context(state),
            content=state.conversation_history,
            referenced_organization_id=str(state.organization_id),
            referenced_workspace_id=str(state.workspace_id),
        )
        state.guardrail_decision = {"stage": "input", "decision": result.decision.value}
        if result.decision != EnforcementDecision.ALLOW:
            state.status = "rejected"
            state.error = "Input rejected by guardrails (including prompt-injection checks)."
        state.step = "validate_input"
        return state

    @staticmethod
    def _route_after_input(state: ExtractionWorkflowState) -> str:
        return "allow" if state.status == "pending" else "reject"

    async def _extract(self, state: ExtractionWorkflowState) -> ExtractionWorkflowState:
        await self._authorize(state.workspace_id, state.user_id, state.organization_id)
        try:
            result = await self.extraction_chain.extract(
                state.conversation_history,
                metadata={
                    "workspace_id": str(state.workspace_id),
                    "organization_id": str(state.organization_id),
                    "user_id": str(state.user_id),
                    "request_id": str(state.request_id),
                    "correlation_id": str(state.request_id),
                    "trace_id": state.request_id.hex,
                    "workflow_id": state.thread_id,
                },
            )
            state.suggestions = [item.model_dump(mode="json") for item in result.items]
        except Exception:
            state.suggestions = []
            state.status = "failed"
            state.error = "Extraction is temporarily unavailable or invalid."
        state.step = "extract"
        return state

    async def _validate_output(self, state: ExtractionWorkflowState) -> ExtractionWorkflowState:
        if state.status != "pending":
            return state
        result = self.guardrails_service.evaluate_output(
            context=self._context(state),
            output=json.dumps({"items": state.suggestions}, ensure_ascii=True, allow_nan=False),
            schema=GroundedExtractionResult,
        )
        state.guardrail_decision = {"stage": "output", "decision": result.decision.value}
        unsupported = any(
            not isinstance(item.get("evidence_quote"), str)
            or not item["evidence_quote"].strip()
            or item["evidence_quote"].strip() not in state.conversation_history
            for item in state.suggestions
        )
        if result.decision != EnforcementDecision.ALLOW or unsupported:
            state.suggestions = []
            state.status = "rejected"
            state.error = "Output lacks valid, supported extraction evidence."
        state.step = "validate_output"
        return state

    @staticmethod
    def _route_after_output(state: ExtractionWorkflowState) -> str:
        return "allow" if state.status == "pending" else "reject"

    async def _dedupe(self, state: ExtractionWorkflowState) -> ExtractionWorkflowState:
        seen: set[tuple[str, str, str]] = set()
        selected = []
        for item in state.suggestions:
            key = (item["kind"], item["title"].casefold().strip(), item["evidence_quote"].strip())
            if key not in seen:
                seen.add(key)
                selected.append(item)
        state.suggestions = selected
        state.step = "dedupe"
        return state

    async def _return(self, state: ExtractionWorkflowState) -> ExtractionWorkflowState:
        await self._authorize(state.workspace_id, state.user_id, state.organization_id)
        state.status = "completed"
        state.step = "return"
        observer.record_workflow_step(
            trace_id=state.request_id.hex,
            workflow="extraction",
            step="return",
            output_metadata={
                "suggestion_count": len(state.suggestions),
                "request_id": str(state.request_id),
                "organization_id": str(state.organization_id),
                "workspace_id": str(state.workspace_id),
                "user_id": str(state.user_id),
            },
        )
        return state

    async def _state(
        self, config: dict[str, Any], workspace_id: UUID, user_id: UUID, organization_id: UUID
    ) -> ExtractionWorkflowState | None:
        snapshot = await self.graph.aget_state(config)
        if not snapshot.values:
            return None
        state = ExtractionWorkflowState.model_validate(snapshot.values)
        if (
            state.workspace_id != workspace_id
            or state.user_id != user_id
            or state.organization_id != organization_id
        ):
            raise PermissionError("Workflow checkpoint scope is unavailable.")
        return state

    async def run(
        self,
        *,
        conversation_history: str,
        workspace_id: UUID,
        user_id: UUID,
        organization_id: UUID,
        thread_id: str | None = None,
    ) -> ExtractionWorkflowState:
        await self._authorize(workspace_id, user_id, organization_id)
        thread_id = thread_id or str(uuid4())
        config = self._config(thread_id, workspace_id, user_id, organization_id)
        initial = ExtractionWorkflowState(
            conversation_history=conversation_history,
            workspace_id=workspace_id,
            user_id=user_id,
            organization_id=organization_id,
            thread_id=thread_id,
        )
        async with asyncio.timeout(45.0):
            async with self._lock(config):
                previous = await self._state(config, workspace_id, user_id, organization_id)
                if previous is not None:
                    if previous.conversation_history != conversation_history:
                        raise ValueError("Workflow parameters changed. Use a new thread.")
                    if previous.status in {"completed", "rejected", "failed"}:
                        return previous
                config["callbacks"] = [LangfuseLangGraphHandler(observer)]
                result = await self.graph.ainvoke(None if previous else initial, config=config)
                return ExtractionWorkflowState.model_validate(result)

    async def resume(
        self,
        *,
        thread_id: str,
        workspace_id: UUID,
        user_id: UUID,
        organization_id: UUID,
        conversation_history: str | None = None,
    ) -> ExtractionWorkflowState:
        await self._authorize(workspace_id, user_id, organization_id)
        config = self._config(thread_id, workspace_id, user_id, organization_id)
        async with asyncio.timeout(45.0):
            async with self._lock(config):
                previous = await self._state(config, workspace_id, user_id, organization_id)
                if previous is None:
                    raise ValueError("Workflow checkpoint not found.")
                if (
                    conversation_history is not None
                    and previous.conversation_history != conversation_history
                ):
                    raise ValueError("Workflow parameters changed. Use a new thread.")
                if previous.status in {"completed", "rejected", "failed"}:
                    return previous
                config["callbacks"] = [LangfuseLangGraphHandler(observer)]
                return ExtractionWorkflowState.model_validate(
                    await self.graph.ainvoke(None, config=config)
                )

    def get_checkpoint(self, *, thread_id: str) -> dict[str, Any] | None:
        raise NotImplementedError("Use authorized asynchronous checkpoint access.")

    async def aget_checkpoint(
        self, *, thread_id: str, workspace_id: UUID, user_id: UUID, organization_id: UUID
    ) -> dict[str, Any] | None:
        await self._authorize(workspace_id, user_id, organization_id)
        config = self._config(thread_id, workspace_id, user_id, organization_id)
        async with asyncio.timeout(5.0):
            state = await self._state(config, workspace_id, user_id, organization_id)
        return state.model_dump(mode="json") if state is not None else None
