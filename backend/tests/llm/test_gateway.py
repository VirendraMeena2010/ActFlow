import asyncio
import logging

import pytest

from app.llm import CircuitBreaker, LLMGateway, MockProvider
from app.llm.types import (
    InvalidResponseError,
    LLMMessage,
    LLMRequest,
    LLMResponse,
    ProviderUnavailableError,
    TimeoutError,
    TokenUsage,
)


def test_circuit_breaker_concurrent_half_open_probe():
    async def run():
        cb = CircuitBreaker(failure_threshold=1, recovery_seconds=0.0)
        await cb.record_failure()
        results = await asyncio.gather(cb.allow(), cb.allow())
        assert sum(1 for r in results if r) == 1

    asyncio.run(run())


def test_failed_persistence_preserves_error_and_logs(caplog):
    async def run():
        async def persist_fail(record):
            raise RuntimeError("db down")

        gw = LLMGateway({"mock": MockProvider(fail_times=10)}, persist=persist_fail)
        req = LLMRequest(messages=[LLMMessage("user", "hi")])
        with pytest.raises(Exception):
            await gw.complete(req)

    with caplog.at_level(logging.ERROR):
        asyncio.run(run())
    assert "failed to persist failed usage record" in caplog.text


def test_complete_basic():
    async def run():
        gw = LLMGateway({"mock": MockProvider()})
        req = LLMRequest(messages=[LLMMessage("user", "hi")])
        return await gw.complete(req)

    resp = asyncio.run(run())
    assert resp.content == "mock response"
    assert resp.provider == "mock"
    assert resp.usage.total_tokens == 10


def test_retry_and_fallback():
    async def run():
        failing = MockProvider(fail_times=10)
        healthy = MockProvider()
        gw = LLMGateway({"a": failing, "b": healthy})
        req = LLMRequest(messages=[LLMMessage("user", "hi")], provider="a")
        return await gw.complete(req)

    resp = asyncio.run(run())
    assert resp.provider == "b"
    assert resp.fallback_used is True


def test_structured_output():
    async def run():
        gw = LLMGateway({"mock": MockProvider()})
        req = LLMRequest(messages=[LLMMessage("user", "hi")], structured_schema={"type": "object"})
        return await gw.complete(req)

    resp = asyncio.run(run())
    assert resp.content == '{"ok": true}'


def test_circuit_epoch_ignores_stale_success_and_releases_cancelled_probe():
    async def run():
        cb = CircuitBreaker(failure_threshold=1, recovery_seconds=0)
        first, stale = await cb.acquire(), await cb.acquire()
        await cb.record_failure(first)
        await cb.record_success(stale)
        assert cb.opened_at is not None
        probe = await cb.acquire()
        await cb.record_failure(probe)
        await cb.record_success(probe)
        assert cb.opened_at is not None
        replacement = await cb.acquire()
        await cb.release(replacement)
        assert (
            sum(item is not None for item in await asyncio.gather(cb.acquire(), cb.acquire())) == 1
        )

    asyncio.run(run())


def test_cancelled_gateway_half_open_probe_does_not_stick():
    async def run():
        provider = MockProvider(latency=10)
        gateway = LLMGateway({"mock": provider})
        breaker = CircuitBreaker(failure_threshold=1, recovery_seconds=0)
        gateway.circuit_breakers["mock"] = breaker
        await breaker.record_failure()
        task = asyncio.create_task(
            gateway.complete(LLMRequest(messages=[LLMMessage("user", "Hello")]))
        )
        await asyncio.sleep(0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert await breaker.acquire() is not None
        assert gateway.usage_records[-1]["status"] == "cancelled"

    asyncio.run(run())


def test_retry_deadline_counts_only_actual_attempts():
    async def run():
        provider = MockProvider(fail_times=10)
        gateway = LLMGateway({"mock": provider})
        with pytest.raises(TimeoutError):
            await gateway.complete(
                LLMRequest(messages=[LLMMessage("user", "Hello")], timeout_seconds=0.01)
            )
        assert provider.calls == 1
        assert len(gateway.usage_records) == 1
        assert gateway.usage_records[0]["retry_count"] == 0

    asyncio.run(run())


def test_persistence_has_separate_bounded_budget():
    async def run():
        cleaned = asyncio.Event()

        async def persist(record):
            try:
                await asyncio.sleep(10)
            finally:
                cleaned.set()

        gateway = LLMGateway(
            {"mock": MockProvider()}, persist=persist, persistence_timeout_seconds=0.01
        )
        result = await gateway.complete(
            LLMRequest(messages=[LLMMessage("user", "Hello")], timeout_seconds=0.001)
        )
        assert result.content == "mock response" and cleaned.is_set()

    asyncio.run(run())


def test_invalid_structured_answer_keeps_reported_usage():
    class InvalidProvider(MockProvider):
        async def complete(self, request):
            return LLMResponse(
                content='{"count": "wrong"}',
                model="actual-model",
                provider="mock",
                usage=TokenUsage(7, 3, 10, True),
            )

    async def run():
        gateway = LLMGateway({"mock": InvalidProvider()}, max_retries=0)
        request = LLMRequest(
            messages=[LLMMessage("user", "Hello")],
            structured_schema={
                "type": "object",
                "properties": {"count": {"type": "integer"}},
                "required": ["count"],
            },
        )
        with pytest.raises(InvalidResponseError):
            await gateway.complete(request)
        record = gateway.usage_records[-1]
        assert record["status"] == "failed" and record["model"] == "actual-model"
        assert record["total_tokens"] == 10 and record["usage_reported_by_provider"] is True

    asyncio.run(run())


def test_partial_stream_never_falls_back_and_is_closed():
    class PartialProvider(MockProvider):
        closed = False

        async def stream(self, request):
            try:
                yield "Started"
                raise ProviderUnavailableError("synthetic private diagnostic")
            finally:
                self.closed = True

    class FallbackProvider(MockProvider):
        stream_calls = 0

        async def stream(self, request):
            self.stream_calls += 1
            yield "Fallback"

    async def run():
        first, fallback = PartialProvider(), FallbackProvider()
        gateway = LLMGateway({"first": first, "fallback": fallback})
        iterator = gateway.stream(LLMRequest(messages=[LLMMessage("user", "Hello")]))
        assert await anext(iterator) == "Started"
        with pytest.raises(ProviderUnavailableError) as error:
            await anext(iterator)
        assert "synthetic private diagnostic" not in str(error.value)
        assert first.closed and fallback.stream_calls == 0
        assert gateway.usage_records[-1]["status"] == "failed"

    asyncio.run(run())
