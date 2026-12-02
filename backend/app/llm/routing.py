from __future__ import annotations

from app.llm.types import LLMRequest


class Router:
    def select(self, request: LLMRequest, providers: list[str]) -> str:
        if request.provider and request.provider in providers:
            return request.provider
        # default first
        return providers[0] if providers else "mock"
