from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

from app.llm.provider import LLMProvider
from app.llm.types import (
    LLMRequest,
    LLMResponse,
    ProviderUnavailableError,
    TokenUsage,
    validate_request,
)


class MockProvider(LLMProvider):
    name = "mock"

    def __init__(
        self,
        *,
        fail_times: int = 0,
        latency: float = 0.0,
    ) -> None:
        if type(fail_times) is not int or fail_times < 0:
            raise ValueError("Invalid mock failure count.")

        if (
            type(latency) not in {int, float}
            or latency < 0
        ):
            raise ValueError("Invalid mock latency.")

        self.fail_times = fail_times
        self.latency = float(latency)
        self.calls = 0

    def supports(self, capability: str) -> bool:
        return capability in {"chat", "stream", "structured"}

    async def _before_response(self) -> None:
        self.calls += 1

        if self.calls <= self.fail_times:
            raise ProviderUnavailableError("Mock provider failure.")

        if self.latency:
            await asyncio.sleep(self.latency)

    async def complete(self, request: LLMRequest) -> LLMResponse:
        validate_request(request)
        await self._before_response()

        content = "mock response"

        if request.structured_schema is not None:
            content = '{"ok": true}'

        return LLMResponse(
            content=content,
            model=request.model or "mock-model",
            provider=self.name,
            usage=TokenUsage(
                input_tokens=5,
                output_tokens=5,
                total_tokens=10,
                provider_reported=False,
            ),
            request_id=request.request_id,
        )

    async def stream(
        self,
        request: LLMRequest,
    ) -> AsyncIterator[str]:
        validate_request(request)
        await self._before_response()

        for token in ("mock", " ", "stream"):
            if self.latency:
                await asyncio.sleep(self.latency / 3)

            yield token