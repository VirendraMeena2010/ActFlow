"""LangChain integration for ActFlow.

Provides a LangChain-compatible chat model backed by ActFlow's LiteLLM gateway,
plus structured-output extraction chains. Application-specific authorization,
tenant isolation, and approval rules remain outside LangChain.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Any, cast

from langchain_core.callbacks import (
    AsyncCallbackManagerForLLMRun,
    CallbackManagerForLLMRun,
)
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import (
    AIMessage,
    AIMessageChunk,
    BaseMessage,
    HumanMessage,
    SystemMessage,
)
from langchain_core.output_parsers import PydanticOutputParser
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from langchain_core.prompts import ChatPromptTemplate

from app.ai.extraction import GroundedExtractionItem as ExtractionItem
from app.ai.extraction import GroundedExtractionResult as ExtractionResult
from app.llm.factory import get_llm_gateway
from app.llm.types import InvalidResponseError, LLMMessage, LLMRequest, TaskType, validate_request

__all__ = ["ActFlowChatModel", "ExtractionChain", "ExtractionItem", "ExtractionResult"]


class ActFlowChatModel(BaseChatModel):
    """LangChain chat model backed by ActFlow's LiteLLM gateway.

    Delegates provider abstraction, routing, fallback, retry, timeout, and
    token/cost tracking to LiteLLM. ActFlow retains authorization, workspace
    isolation, and usage persistence.
    """

    gateway: Any = None
    model: str | None = None
    temperature: float = 0.2
    max_tokens: int | None = None
    timeout_seconds: float = 30.0
    task_type: TaskType = TaskType.GENERAL
    organization_id: str | None = None
    workspace_id: str | None = None

    model_config = {"arbitrary_types_allowed": True}

    def __init__(self, **data: Any) -> None:
        super().__init__(**data)
        if self.gateway is None:
            self.gateway = get_llm_gateway()

    @property
    def _llm_type(self) -> str:
        return "actflow_litellm"

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            pass
        else:
            raise RuntimeError("Use the async chat interface inside an event loop.")
        return asyncio.run(
            self._agenerate(messages, stop, run_manager, **kwargs)  # type: ignore[arg-type]
        )

    async def _agenerate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: AsyncCallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        request = self._request(messages, **kwargs)
        response = await self.gateway.complete(request)
        if (
            not isinstance(response.content, str)
            or not response.content.strip()
            or len(response.content) > 64000
        ):
            raise InvalidResponseError("Invalid AI response content.")
        generation = ChatGeneration(message=AIMessage(content=response.content))
        return ChatResult(
            generations=[generation],
            llm_output={
                "model": response.model,
                "provider": response.provider,
                "request_id": response.request_id,
                "token_usage": {
                    "input_tokens": response.usage.input_tokens,
                    "output_tokens": response.usage.output_tokens,
                    "total_tokens": response.usage.total_tokens,
                },
            },
        )

    async def _astream(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: AsyncCallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> AsyncIterator[ChatGenerationChunk]:
        request = self._request(messages, stream=True, **kwargs)
        iterator = self.gateway.stream(request)
        try:
            async for chunk in iterator:
                yield ChatGenerationChunk(message=AIMessageChunk(content=chunk))
        finally:
            close = getattr(iterator, "aclose", None)
            if close is not None:
                async with asyncio.timeout(2.0):
                    await close()

    def _request(
        self, messages: list[BaseMessage], *, stream: bool = False, **kwargs: Any
    ) -> LLMRequest:
        llm_messages = []
        for message in messages:
            if not isinstance(message.content, str) or not isinstance(
                message, (SystemMessage, AIMessage, HumanMessage)
            ):
                raise InvalidResponseError("Only text chat messages are supported.")
            role = (
                "system"
                if isinstance(message, SystemMessage)
                else "assistant"
                if isinstance(message, AIMessage)
                else "user"
            )
            llm_messages.append(LLMMessage(role, message.content))
        request = LLMRequest(
            messages=llm_messages,
            model=self.model,
            temperature=self.temperature,
            max_tokens=self.max_tokens,
            task_type=TaskType(kwargs.get("task_type", self.task_type)),
            timeout_seconds=self.timeout_seconds,
            stream=stream,
            organization_id=kwargs.get("organization_id", self.organization_id),
            workspace_id=kwargs.get("workspace_id", self.workspace_id),
            user_id=kwargs.get("user_id"),
            request_id=kwargs.get("request_id"),
            correlation_id=kwargs.get("correlation_id"),
            trace_id=kwargs.get("trace_id"),
            workflow_id=kwargs.get("workflow_id"),
            job_id=kwargs.get("job_id"),
            tool_id=kwargs.get("tool_id"),
            structured_schema=kwargs.get("structured_schema"),
        )
        validate_request(request)
        return request


class ExtractionChain:
    """LangChain extraction chain with structured output parsing.

    Wraps ActFlowChatModel with prompt templating and Pydantic output parsing
    for deterministic structured extraction of tasks and commitments from
    conversations.
    """

    def __init__(
        self,
        model: ActFlowChatModel | None = None,
        system_prompt: str | None = None,
    ) -> None:
        self.model = model or ActFlowChatModel(temperature=0.1)
        self.parser = PydanticOutputParser(pydantic_object=ExtractionResult)
        self.system_prompt = system_prompt or _DEFAULT_EXTRACTION_SYSTEM_PROMPT
        self._prompt = ChatPromptTemplate.from_messages(
            [
                ("system", self.system_prompt),
                ("system", "{format_instructions}"),
                ("human", "{conversation_history}"),
            ]
        )

    async def extract(
        self, conversation_history: str, *, metadata: dict[str, Any] | None = None
    ) -> ExtractionResult:
        """Extract tasks and commitments from conversation history."""
        if (
            not isinstance(conversation_history, str)
            or not conversation_history.strip()
            or len(conversation_history) > 9000
        ):
            raise InvalidResponseError("Invalid extraction history size.")
        bindings = {
            **(metadata or {}),
            "task_type": TaskType.STRUCTURED_EXTRACTION,
            "structured_schema": ExtractionResult.model_json_schema(),
        }
        chain = self._prompt | self.model.bind(**bindings) | self.parser
        result = await chain.ainvoke(
            {
                "conversation_history": conversation_history,
                "format_instructions": self.parser.get_format_instructions(),
            }
        )
        return cast(ExtractionResult, result)


_DEFAULT_EXTRACTION_SYSTEM_PROMPT = (
    "You are ActFlow, an AI executive assistant. Extract actionable tasks and explicit "
    "commitments from the conversation messages below. Do NOT infer, guess, or "
    "hallucinate obligations. Only extract statements that are explicit, specific, "
    "and supported by a user message. Distinguish between: (1) a task = an action "
    "the user or a named person should do, and (2) a commitment = an explicit "
    "promise or obligation the user or a named person is taking on. Tentative "
    "language such as 'maybe', 'we could', 'I might', 'consider', or 'someday' is "
    "NOT a commitment or task and must not be extracted. Vague statements without "
    "an action, owner, or deadline must not be extracted. Every proposal requires "
    "an evidence_quote "
    "copied verbatim from a supporting user statement. Return only the JSON object."
)
