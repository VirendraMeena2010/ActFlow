"""Unit tests for the LiteLLM gateway adapter.

Tests use mocked litellm to verify the gateway contract without requiring
provider credentials or network access.
"""

from __future__ import annotations

import asyncio

import pytest

from app.llm.litellm_gateway import LiteLLMGateway, _model_for_litellm
from app.llm.types import LLMMessage, LLMRequest, TaskType


class _FakeUsage:
    def __init__(self, prompt: int, completion: int, total: int) -> None:
        self.prompt_tokens = prompt
        self.completion_tokens = completion
        self.total_tokens = total


class _FakeMessage:
    def __init__(self, content: str) -> None:
        self.content = content


class _FakeChoice:
    def __init__(self, content: str) -> None:
        self.message = _FakeMessage(content)


class _FakeResponse:
    def __init__(self, content: str, model: str = "openai/gpt-4o-mini") -> None:
        self.choices = [_FakeChoice(content)]
        self.model = model
        self.usage = _FakeUsage(5, 5, 10)
        self._hidden_params = {"response_cost": 0.001}


async def _mock_acompletion(**kwargs: object) -> _FakeResponse:
    return _FakeResponse(content="mock litellm response")


def _run(coro):
    return asyncio.run(coro)


class TestLiteLLMGateway:
    def setup_method(self) -> None:
        self.gateway = LiteLLMGateway(default_model="gpt-4o-mini")

    def test_supports_capabilities(self) -> None:
        assert self.gateway.supports("chat") is True
        assert self.gateway.supports("structured") is True
        assert self.gateway.supports("stream") is True
        assert self.gateway.supports("unknown") is False

    def test_complete_returns_llm_response(self, monkeypatch: pytest.MonkeyPatch) -> None:
        import app.llm.litellm_gateway as lg

        monkeypatch.setattr(lg.litellm, "acompletion", _mock_acompletion)
        recorded: dict[str, object] = {}
        monkeypatch.setattr(
            lg.observer,
            "record_llm_generation",
            lambda **kwargs: recorded.update(kwargs),
        )

        request = LLMRequest(
            messages=[LLMMessage(role="user", content="Hello")],
            task_type=TaskType.GENERAL,
        )
        response = _run(self.gateway.complete(request))

        assert response.content == "mock litellm response"
        assert response.provider == "openai"
        assert response.usage.total_tokens == 10
        assert response.request_id == request.request_id
        assert recorded["input_data"] == [{"role": "user", "content": "Hello"}]
        assert recorded["output_data"] == "mock litellm response"

    def test_stream_records_prompt_and_complete_output(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from types import SimpleNamespace

        import app.llm.litellm_gateway as lg

        async def _mock_stream(**kwargs: object):
            async def chunks():
                yield SimpleNamespace(
                    model="openai/gpt-4o-mini",
                    usage=None,
                    choices=[SimpleNamespace(delta=SimpleNamespace(content="hello "))],
                )
                yield SimpleNamespace(
                    model="openai/gpt-4o-mini",
                    usage=_FakeUsage(5, 2, 7),
                    choices=[SimpleNamespace(delta=SimpleNamespace(content="world"))],
                )

            return chunks()

        monkeypatch.setattr(lg.litellm, "acompletion", _mock_stream)
        recorded: dict[str, object] = {}
        monkeypatch.setattr(
            lg.observer,
            "record_llm_generation",
            lambda **kwargs: recorded.update(kwargs),
        )
        request = LLMRequest(
            messages=[LLMMessage(role="user", content="Say hello")],
            task_type=TaskType.GENERAL,
        )

        async def collect() -> str:
            return "".join([chunk async for chunk in self.gateway.stream(request)])

        assert _run(collect()) == "hello world"
        assert recorded["input_data"] == [{"role": "user", "content": "Say hello"}]
        assert recorded["output_data"] == "hello world"

    def test_complete_maps_provider_errors(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from litellm.exceptions import RateLimitError as LiteLLMRateLimitError

        import app.llm.litellm_gateway as lg

        async def _fail(**kwargs: object) -> _FakeResponse:
            raise LiteLLMRateLimitError("rate limited", model="gpt-4o", llm_provider="openai")

        monkeypatch.setattr(lg.litellm, "acompletion", _fail)

        request = LLMRequest(
            messages=[LLMMessage(role="user", content="Hello")],
            task_type=TaskType.GENERAL,
        )
        from app.llm.types import RateLimitError

        with pytest.raises(RateLimitError):
            _run(self.gateway.complete(request))

    def test_model_with_provider_prefix_passthrough(self) -> None:
        assert _model_for_litellm("anthropic/claude-3", "gpt-4o-mini") == "anthropic/claude-3"
        assert _model_for_litellm(None, "gpt-4o-mini") == "openai/gpt-4o-mini"
        assert _model_for_litellm("", "gpt-4o-mini") == "openai/gpt-4o-mini"

    def test_usage_records(self) -> None:
        assert self.gateway.usage_records == []
