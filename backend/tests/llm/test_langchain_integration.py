"""Unit tests for LangChain integration.

Tests use mocked LiteLLM gateway to verify LangChain model and chain behavior
without requiring provider credentials.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.llm.langchain_integration import (
    ActFlowChatModel,
    ExtractionChain,
    ExtractionItem,
    ExtractionResult,
)
from app.llm.types import LLMRequest


def _run(coro):
    return asyncio.run(coro)


class _FakeGateway:
    def __init__(self, content: str = "mock response") -> None:
        self.content = content
        self.calls = 0
        self.requests = []

    async def complete(self, request: LLMRequest) -> SimpleNamespace:
        self.calls += 1
        self.requests.append(request)
        return SimpleNamespace(
            content=self.content,
            model="gpt-4o-mini",
            provider="gpt-4o-mini",
            usage=SimpleNamespace(
                input_tokens=5,
                output_tokens=5,
                total_tokens=10,
                provider_reported=True,
            ),
            latency_ms=10.0,
            request_id=str(uuid4()),
            fallback_used=False,
            retries=0,
        )

    async def stream(self, request: LLMRequest):
        yield "mock"
        yield " stream"


class TestActFlowChatModel:
    def test_llm_type(self) -> None:
        model = ActFlowChatModel(gateway=_FakeGateway())
        assert model._llm_type == "actflow_litellm"

    def test_agenerate(self) -> None:
        model = ActFlowChatModel(gateway=_FakeGateway(content="Hello from LangChain"))
        from langchain_core.messages import HumanMessage

        result = _run(model._agenerate([HumanMessage(content="Hi")]))
        assert result.generations[0].message.content == "Hello from LangChain"

    def test_astream(self) -> None:
        model = ActFlowChatModel(gateway=_FakeGateway())
        from langchain_core.messages import HumanMessage

        chunks = []

        async def _consume() -> None:
            async for chunk in model._astream([HumanMessage(content="Hi")]):
                chunks.append(chunk.message.content)

        asyncio.run(_consume())
        assert chunks == ["mock", " stream"]


class TestExtractionChain:
    def test_extraction_item_defaults(self) -> None:
        item = ExtractionItem(
            kind="task", title="Review proposal", evidence_quote="Review proposal"
        )
        assert item.kind == "task"
        assert item.title == "Review proposal"
        assert item.priority == "medium"
        assert item.description is None

    def test_extraction_result(self) -> None:
        result = ExtractionResult(
            items=[
                ExtractionItem(
                    kind="commitment",
                    title="Deliver proposal",
                    evidence_quote="I will deliver proposal",
                )
            ]
        )
        assert len(result.items) == 1
        assert result.items[0].kind == "commitment"

    def test_extract(self) -> None:
        gateway = _FakeGateway(
            content=(
                '{"items": [{"kind": "task", "title": "Review Q3 proposal", '
                '"priority": "high", "evidence_quote": '
                '"Please review the Q3 proposal by Friday."}]}'
            )
        )
        chain = ExtractionChain(model=ActFlowChatModel(gateway=gateway, temperature=0.1))
        result = _run(chain.extract("Please review the Q3 proposal by Friday."))
        assert len(result.items) == 1
        assert result.items[0].kind == "task"
        assert result.items[0].title == "Review Q3 proposal"
        assert result.items[0].priority == "high"
        assert gateway.calls == 1
        assert gateway.requests[0].task_type.value == "structured_extraction"
        assert gateway.requests[0].structured_schema is not None

    def test_scope_and_correlation_metadata_propagate(self):
        gateway = _FakeGateway(content='{"items": []}')
        chain = ExtractionChain(model=ActFlowChatModel(gateway=gateway))
        metadata = {
            key: str(uuid4())
            for key in (
                "organization_id",
                "workspace_id",
                "user_id",
                "request_id",
                "correlation_id",
                "workflow_id",
                "job_id",
                "tool_id",
            )
        }
        _run(chain.extract("There are no explicit commitments.", metadata=metadata))
        request = gateway.requests[0]
        assert all(getattr(request, key) == value for key, value in metadata.items())
        assert request.model is None

    def test_malformed_kind_and_missing_evidence_are_not_permissive_strings(self):
        from pydantic import ValidationError

        with pytest.raises(ValidationError):
            ExtractionItem(kind="send_email", title="Send", evidence_quote="Send")
        with pytest.raises(ValidationError):
            ExtractionItem(kind="task", title="Task")
