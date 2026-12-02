"""Controlled LiteLLM provider integration tests.

These tests verify the LiteLLM gateway integration path using mocked provider
responses. They validate:

- Successful completion
- Structured output (JSON mode)
- Timeout handling
- Rate limiting
- Provider errors
- Fallback behavior
- Token and cost reporting

These are deterministic adapter-contract tests, not live provider verification.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.llm.litellm_gateway import LiteLLMGateway, _extract_cost, _extract_usage
from app.llm.types import LLMMessage, LLMRequest, TaskType


def _run(coro):
    return asyncio.run(coro)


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
        self.usage = _FakeUsage(10, 5, 15)
        self._hidden_params = {"response_cost": 0.002}


async def _mock_acompletion_success(**kwargs: object) -> _FakeResponse:
    return _FakeResponse(content="Successful completion")


async def _mock_acompletion_structured(**kwargs: object) -> _FakeResponse:
    return _FakeResponse(content='{"kind": "task", "title": "Review proposal"}')


async def _mock_acompletion_timeout(**kwargs: object) -> _FakeResponse:
    import litellm

    raise litellm.exceptions.Timeout("Request timed out", model="gpt-4o", llm_provider="openai")


async def _mock_acompletion_rate_limit(**kwargs: object) -> _FakeResponse:
    import litellm

    raise litellm.exceptions.RateLimitError(
        "Rate limit exceeded", model="gpt-4o", llm_provider="openai"
    )


async def _mock_acompletion_provider_error(**kwargs: object) -> _FakeResponse:
    import litellm

    raise litellm.exceptions.ServiceUnavailableError("Provider unavailable", model="gpt-4o")


class TestLiteLLMProviderIntegration:
    """Controlled integration tests for LiteLLM provider path."""

    def test_successful_completion(self, monkeypatch: pytest.MonkeyPatch) -> None:
        import app.llm.litellm_gateway as lg

        monkeypatch.setattr(lg.litellm, "acompletion", _mock_acompletion_success)

        gateway = LiteLLMGateway()
        request = LLMRequest(
            messages=[LLMMessage(role="user", content="Hello")],
            task_type=TaskType.GENERAL,
        )
        response = _run(gateway.complete(request))

        assert response.content == "Successful completion"
        assert response.usage.total_tokens == 15
        assert response.provider == "openai"

    def test_structured_output(self, monkeypatch: pytest.MonkeyPatch) -> None:
        import app.llm.litellm_gateway as lg

        monkeypatch.setattr(lg.litellm, "acompletion", _mock_acompletion_structured)

        gateway = LiteLLMGateway()
        request = LLMRequest(
            messages=[LLMMessage(role="user", content="Extract task")],
            task_type=TaskType.STRUCTURED_EXTRACTION,
            structured_schema={"type": "object", "properties": {}},
        )
        response = _run(gateway.complete(request))

        assert '"kind": "task"' in response.content

    def test_timeout_handling(self, monkeypatch: pytest.MonkeyPatch) -> None:
        import app.llm.litellm_gateway as lg

        monkeypatch.setattr(lg.litellm, "acompletion", _mock_acompletion_timeout)

        gateway = LiteLLMGateway()
        request = LLMRequest(
            messages=[LLMMessage(role="user", content="Hello")],
            task_type=TaskType.GENERAL,
        )
        from app.llm.types import TimeoutError as LLMTimeoutError

        with pytest.raises(LLMTimeoutError):
            _run(gateway.complete(request))

    def test_rate_limiting(self, monkeypatch: pytest.MonkeyPatch) -> None:
        import app.llm.litellm_gateway as lg

        monkeypatch.setattr(lg.litellm, "acompletion", _mock_acompletion_rate_limit)

        gateway = LiteLLMGateway()
        request = LLMRequest(
            messages=[LLMMessage(role="user", content="Hello")],
            task_type=TaskType.GENERAL,
        )
        from app.llm.types import RateLimitError

        with pytest.raises(RateLimitError):
            _run(gateway.complete(request))

    def test_provider_error(self, monkeypatch: pytest.MonkeyPatch) -> None:
        import app.llm.litellm_gateway as lg

        monkeypatch.setattr(lg.litellm, "acompletion", _mock_acompletion_provider_error)

        gateway = LiteLLMGateway()
        request = LLMRequest(
            messages=[LLMMessage(role="user", content="Hello")],
            task_type=TaskType.GENERAL,
        )
        from app.llm.types import ProviderUnavailableError

        with pytest.raises(ProviderUnavailableError):
            _run(gateway.complete(request))

    def test_token_and_cost_reporting(self) -> None:
        """Verify token usage and cost extraction from LiteLLM response."""
        response = _FakeResponse(content="test")
        usage = _extract_usage(response)
        assert usage.input_tokens == 10
        assert usage.output_tokens == 5
        assert usage.total_tokens == 15
        assert usage.provider_reported is True

        cost = _extract_cost(response)
        assert cost == 0.002

    def test_cost_extraction_no_hidden_params(self) -> None:
        """Cost extraction falls back gracefully when hidden params are absent."""
        response = SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="test"))],
            model="gpt-4o-mini",
            usage=_FakeUsage(10, 5, 15),
        )
        # No _hidden_params attribute
        cost = _extract_cost(response)
        # cost_per_token may return None or a value depending on litellm version
        assert cost is None or isinstance(cost, float)

    def test_fallback_behavior_recorded(self) -> None:
        """Exercise actual fallback/retry accounting from SDK response headers."""
        gateway = LiteLLMGateway()
        request = LLMRequest(
            messages=[LLMMessage(role="user", content="Hello")],
            task_type=TaskType.GENERAL,
        )
        raw = _FakeResponse("Fallback answer", model="openai/fallback-model")
        raw._hidden_params["additional_headers"] = {
            "x-litellm-attempted-fallbacks": "1",
            "x-litellm-attempted-retries": "2",
        }
        gateway.router = SimpleNamespace(acompletion=AsyncMock(return_value=raw))
        response = _run(gateway.complete(request))
        assert response.fallback_used is True and response.retries == 2
        assert gateway.usage_records[-1]["model"] == "openai/fallback-model"


class TestLiteLLMReadinessContract:
    def test_unconfigured_provider_fails_closed_without_transport_or_router(self, monkeypatch):
        import app.llm.litellm_gateway as lg
        from app.llm.types import AuthenticationError

        transport = AsyncMock()
        factory = AsyncMock()
        monkeypatch.setattr(lg.litellm, "acompletion", transport)
        gateway = LiteLLMGateway(configured=False, router_factory=factory)
        with pytest.raises(AuthenticationError):
            _run(gateway.complete(LLMRequest(messages=[LLMMessage("user", "Hello")])))
        transport.assert_not_awaited()
        factory.assert_not_called()
        assert gateway.usage_records[-1]["status"] == "failed"

    def test_invalid_response_preserves_usage_and_actual_model(self):
        from app.llm.types import InvalidResponseError

        raw = _FakeResponse('{"count": "wrong"}', model="openai/fallback-model")
        raw._hidden_params["additional_headers"] = {
            "x-litellm-attempted-retries": "2",
            "x-litellm-attempted-fallbacks": "1",
        }
        gateway = LiteLLMGateway(router=SimpleNamespace(acompletion=AsyncMock(return_value=raw)))
        request = LLMRequest(
            messages=[LLMMessage("user", "Count")],
            structured_schema={
                "type": "object",
                "properties": {"count": {"type": "integer"}},
                "required": ["count"],
            },
        )
        with pytest.raises(InvalidResponseError):
            _run(gateway.complete(request))
        record = gateway.usage_records[-1]
        assert record["total_tokens"] == 15 and record["usage_reported_by_provider"] is True
        assert record["model"] == "openai/fallback-model" and record["retry_count"] == 2
        assert record["status"] == "failed" and record["fallback_used"] is True

    def test_completion_persistence_is_bounded_separately(self):
        async def run():
            cleaned = asyncio.Event()

            async def persist(record):
                try:
                    await asyncio.sleep(10)
                finally:
                    cleaned.set()

            gateway = LiteLLMGateway(
                router=SimpleNamespace(acompletion=AsyncMock(return_value=_FakeResponse("Done"))),
                persist=persist,
                persistence_timeout_seconds=0.01,
            )
            response = await gateway.complete(
                LLMRequest(messages=[LLMMessage("user", "Hello")], timeout_seconds=0.001)
            )
            assert response.content == "Done" and cleaned.is_set()

        _run(run())
