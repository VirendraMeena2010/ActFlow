from __future__ import annotations

import asyncio
import builtins
import json
import logging
import math
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from app.llm.provider import LLMProvider
from app.llm.routing import Router
from app.llm.types import (
    InvalidResponseError,
    LLMError,
    LLMRequest,
    LLMResponse,
    ProviderUnavailableError,
    TimeoutError,
    TokenUsage,
    public_error_message,
    validate_request,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class CircuitPermit:
    epoch: int
    probe: bool = False


class CircuitBreaker:
    """Allows one half-open probe and ignores stale completions.

    ``recovery_seconds`` is the cooldown before a probe is allowed. Zero is a
    valid (degenerate) cooldown that probes on the next request; negative or
    non-finite values are configuration errors.
    """

    def __init__(
        self,
        *,
        failure_threshold: int = 5,
        recovery_seconds: float = 30.0,
    ) -> None:
        if (
            type(failure_threshold) is not int
            or failure_threshold < 1
            or not math.isfinite(recovery_seconds)
            or recovery_seconds < 0
        ):
            raise ValueError("Invalid circuit breaker configuration.")

        self.failure_threshold = failure_threshold
        self.recovery_seconds = recovery_seconds
        self.failures = 0
        self.opened_at: float | None = None
        self.half_open_in_flight = False
        self.epoch = 0
        self._lock = asyncio.Lock()

    async def acquire(self) -> CircuitPermit | None:
        async with self._lock:
            if self.opened_at is None:
                return CircuitPermit(self.epoch)

            if time.monotonic() - self.opened_at < self.recovery_seconds:
                return None

            if self.half_open_in_flight:
                return None

            self.half_open_in_flight = True
            return CircuitPermit(self.epoch, probe=True)

    async def allow(self) -> bool:
        return await self.acquire() is not None

    async def record_success(
        self,
        permit: CircuitPermit | None = None,
    ) -> None:
        async with self._lock:
            if permit is not None and permit.epoch != self.epoch:
                return

            if (
                self.opened_at is not None
                and permit is not None
                and not permit.probe
            ):
                return

            if self.opened_at is not None:
                self.epoch += 1

            self.failures = 0
            self.opened_at = None
            self.half_open_in_flight = False

    async def record_failure(
        self,
        permit: CircuitPermit | None = None,
    ) -> None:
        async with self._lock:
            if permit is not None and permit.epoch != self.epoch:
                return

            self.failures += 1

            if (
                self.failures >= self.failure_threshold
                or (permit is not None and permit.probe)
            ):
                self.opened_at = time.monotonic()
                self.epoch += 1

            self.half_open_in_flight = False

    async def release(self, permit: CircuitPermit) -> None:
        async with self._lock:
            if permit.epoch == self.epoch and permit.probe:
                self.half_open_in_flight = False


def normalized_error(error: Exception) -> LLMError:
    if isinstance(error, LLMError):
        return type(error)(public_error_message(error))

    if isinstance(error, builtins.TimeoutError):
        return TimeoutError("AI response timed out.")

    return ProviderUnavailableError(
        "AI provider is temporarily unavailable."
    )


class LLMGateway:
    def __init__(
        self,
        providers: dict[str, LLMProvider],
        *,
        router: Router | None = None,
        persist: Callable[[dict[str, Any]], Awaitable[None]] | None = None,
        max_retries: int = 2,
        timeout_seconds: float = 45.0,
        persistence_timeout_seconds: float = 2.0,
        cleanup_timeout_seconds: float = 2.0,
    ) -> None:
        if (
            not providers
            or len(providers) > 8
            or not 0 <= max_retries <= 3
        ):
            raise ValueError("Invalid AI provider/retry configuration.")

        if (
            not 0 < timeout_seconds <= 120
            or not 0 < persistence_timeout_seconds <= 5
            or not 0 < cleanup_timeout_seconds <= 5
        ):
            raise ValueError("Invalid AI execution deadline.")

        self.providers = providers
        self.router = router or Router()
        self.persist = persist
        self.max_retries = max_retries
        self.timeout_seconds = timeout_seconds
        self.persistence_timeout_seconds = persistence_timeout_seconds
        self.cleanup_timeout_seconds = cleanup_timeout_seconds

        self.usage_records: list[dict[str, Any]] = []
        self.circuit_breakers = {
            name: CircuitBreaker()
            for name in providers
        }

    def _provider_order(self, request: LLMRequest) -> list[str]:
        if request.provider is not None:
            if request.provider not in self.providers:
                raise ProviderUnavailableError(
                "Requested AI provider is not configured."
            )
            primary = request.provider
        else:
            primary = self.router.select(
            request,
            list(self.providers),
        )

        if primary not in self.providers:
            raise ProviderUnavailableError(
            "No authorized AI provider is configured."
        )

        return [
        primary,
        *(name for name in self.providers if name != primary),
    ]

    async def _record(
        self,
        request: LLMRequest,
        *,
        provider: str,
        model: str,
        status: str,
        retries: int,
        fallback: bool,
        started: float,
        usage: TokenUsage | None = None,
        cost: float | None = None,
        persist: bool = True,
    ) -> dict[str, Any]:
        usage = usage or TokenUsage()

        record = {
            "request_id": request.request_id,
            "trace_id": request.trace_id,
            "provider": provider,
            "model": model,
            "task_type": request.task_type.value,
            "organization_id": request.organization_id,
            "workspace_id": request.workspace_id,
            "input_tokens": usage.input_tokens,
            "output_tokens": usage.output_tokens,
            "total_tokens": usage.total_tokens,
            "usage_reported_by_provider": usage.provider_reported,
            "estimated_cost": cost,
            "latency_ms": (time.perf_counter() - started) * 1000,
            "status": status,
            "retry_count": retries,
            "fallback_used": fallback,
            "correlation_id": request.correlation_id,
            "workflow_id": request.workflow_id,
            "job_id": request.job_id,
            "tool_id": request.tool_id,
        }

        self.usage_records.append(record)
        del self.usage_records[:-200]

        if persist:
            await self._persist_batch([record])

        return record

    async def _persist_batch(
        self,
        records: list[dict[str, Any]],
        *,
        context: str = "usage record",
    ) -> None:
        callback = self.persist

        if callback is None or not records:
            return

        async def persist_bounded() -> None:
            try:
                async with asyncio.timeout(
                    self.persistence_timeout_seconds
                ):
                    for record in records:
                        await callback(record)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                # Persistence failures never replace the caller's error; the
                # context distinguishes lost failure/cancellation accounting
                # from lost success accounting during operations review.
                logger.error(
                    "failed to persist %s: %s",
                    context,
                    type(exc).__name__,
                )

        task = asyncio.create_task(persist_bounded())

        try:
            await asyncio.shield(task)
        except asyncio.CancelledError:
            # Give the bounded persistence task a chance to finish.
            try:
                await asyncio.shield(task)
            except asyncio.CancelledError:
                logger.warning(
                    "AI usage persistence interrupted during cancellation."
                )
            raise

    @staticmethod
    def _validate_response(
        response: LLMResponse,
        request: LLMRequest,
    ) -> None:
        if not isinstance(response, LLMResponse):
            raise InvalidResponseError("Invalid AI provider response.")

        if (
            not isinstance(response.content, str)
            or not response.content.strip()
            or len(response.content) > 64_000
        ):
            raise InvalidResponseError("Invalid AI response content.")

        if not isinstance(response.usage, TokenUsage):
            raise InvalidResponseError("Invalid AI token usage.")

        for value in (
            response.usage.input_tokens,
            response.usage.output_tokens,
            response.usage.total_tokens,
        ):
            if type(value) is not int or value < 0:
                raise InvalidResponseError("Invalid AI token usage.")

        if request.structured_schema is not None:
            try:
                import jsonschema

                parsed = json.loads(response.content)
                jsonschema.validate(
                    parsed,
                    request.structured_schema,
                )
            except Exception as exc:
                raise InvalidResponseError(
                    "AI response does not match the required schema."
                ) from exc

    async def complete(self, request: LLMRequest) -> LLMResponse:
        validate_request(request)
        order = self._provider_order(request)

        error: LLMError = ProviderUnavailableError(
            "All AI provider circuits are unavailable."
        )

        attempts = 0
        response: LLMResponse | None = None
        provider = order[0]
        started = time.perf_counter()
        status = "failed"
        records: list[dict[str, Any]] = []
        attempt_recorded = False

        try:
            async with asyncio.timeout(
                min(self.timeout_seconds, request.timeout_seconds)
            ):
                for provider in order:
                    for retry in range(self.max_retries + 1):
                        permit = await self.circuit_breakers[
                            provider
                        ].acquire()

                        if permit is None:
                            break

                        attempts += 1
                        response = None
                        attempt_recorded = False

                        try:
                            response = await self.providers[
                                provider
                            ].complete(request)

                            self._validate_response(response, request)

                        except asyncio.CancelledError:
                            await self.circuit_breakers[
                                provider
                            ].release(permit)
                            raise

                        except Exception as exc:
                            error = normalized_error(exc)

                            await self.circuit_breakers[
                                provider
                            ].record_failure(permit)

                            records.append(
                                await self._record(
                                    request,
                                    provider=provider,
                                    model=(
                                        response.model
                                        if response is not None
                                        else request.model or "unknown"
                                    ),
                                    status="failed",
                                    retries=attempts - 1,
                                    fallback=provider != order[0],
                                    started=started,
                                    usage=(
                                        response.usage
                                        if response is not None
                                        else None
                                    ),
                                    cost=(
                                        response.estimated_cost
                                        if response is not None
                                        else None
                                    ),
                                    persist=False,
                                )
                            )
                            attempt_recorded = True

                            if (
                                not error.retryable
                                or retry >= self.max_retries
                            ):
                                break

                            await asyncio.sleep(
                                min(0.05 * (2**retry), 0.2)
                            )
                            continue

                        await self.circuit_breakers[
                            provider
                        ].record_success(permit)

                        response.provider = provider
                        response.request_id = request.request_id
                        response.retries = attempts - 1
                        response.fallback_used = provider != order[0]

                        status = "success"
                        break

                    if status == "success":
                        break

        except asyncio.CancelledError:
            records.append(
                await self._record(
                    request,
                    provider=provider,
                    model=request.model or "unknown",
                    status="cancelled",
                    retries=max(0, attempts - 1),
                    fallback=provider != order[0],
                    started=started,
                    persist=False,
                )
            )

            await self._persist_batch(records, context="cancelled usage record")
            raise

        except builtins.TimeoutError:
            error = TimeoutError("AI response deadline exceeded.")

            # An attempt aborted mid-flight has no record yet. An attempt that
            # already recorded its failure must not be counted twice merely
            # because the deadline expired during its backoff.
            if not attempt_recorded:
                records.append(
                    await self._record(
                        request,
                        provider=provider,
                        model=request.model or "unknown",
                        status="failed",
                        retries=max(0, attempts - 1),
                        fallback=provider != order[0],
                        started=started,
                        persist=False,
                    )
                )

        if status != "success" or response is None:
            await self._persist_batch(records, context="failed usage record")
            raise error

        records.append(
            await self._record(
                request,
                provider=provider,
                model=response.model,
                status="success",
                retries=response.retries,
                fallback=response.fallback_used,
                started=started,
                usage=response.usage,
                cost=response.estimated_cost,
                persist=False,
            )
        )

        await self._persist_batch(records)
        return response

    async def stream(
        self,
        request: LLMRequest,
    ) -> AsyncIterator[str]:
        validate_request(request)
        order = self._provider_order(request)

        started = time.perf_counter()
        provider = order[0]
        attempts = 0
        emitted = False
        content = ""
        status = "failed"
        iterator: AsyncIterator[str] | None = None

        error: LLMError = ProviderUnavailableError(
            "All AI provider circuits are unavailable."
        )

        try:
            async with asyncio.timeout(
                min(self.timeout_seconds, request.timeout_seconds)
            ):
                for provider in order:
                    for retry in range(self.max_retries + 1):
                        permit = await self.circuit_breakers[
                            provider
                        ].acquire()

                        if permit is None:
                            break

                        attempts += 1
                        iterator = None

                        try:
                            iterator = self.providers[provider].stream(request)

                            async for chunk in iterator:
                                if not isinstance(chunk, str):
                                    raise InvalidResponseError(
                                        "Invalid AI stream content."
                                    )

                                if len(content) + len(chunk) > 64_000:
                                    raise InvalidResponseError(
                                        "AI stream exceeds its size limit."
                                    )

                                if chunk:
                                    emitted = True
                                    content += chunk
                                    yield chunk

                            if not content:
                                raise InvalidResponseError(
                                    "Empty AI stream."
                                )

                            await self.circuit_breakers[
                                provider
                            ].record_success(permit)

                            status = "success"
                            return

                        except (asyncio.CancelledError, GeneratorExit):
                            await self.circuit_breakers[
                                provider
                            ].release(permit)
                            status = "cancelled"
                            raise

                        except Exception as exc:
                            error = normalized_error(exc)

                            await self.circuit_breakers[
                                provider
                            ].record_failure(permit)

                            # Once output has been sent to the caller,
                            # switching providers would corrupt the stream.
                            if emitted:
                                raise error

                            if (
                                not error.retryable
                                or retry >= self.max_retries
                            ):
                                break

                        finally:
                            if iterator is not None:
                                close = getattr(iterator, "aclose", None)

                                if close is not None:
                                    try:
                                        async with asyncio.timeout(
                                            self.cleanup_timeout_seconds
                                        ):
                                            await close()
                                    except asyncio.CancelledError:
                                        raise
                                    except Exception as exc:
                                        logger.warning(
                                            "AI stream cleanup failed: %s",
                                            type(exc).__name__,
                                        )

                                iterator = None

                    if emitted:
                        break

                raise error

        except builtins.TimeoutError as exc:
            status = "failed"
            raise TimeoutError(
                "AI stream deadline exceeded."
            ) from exc

        finally:
            estimated_input = (
                sum(len(message.content) for message in request.messages)
                // 4
            )
            estimated_output = len(content) // 4

            await self._record(
                request,
                provider=provider,
                model=request.model or "unknown",
                status=status,
                retries=max(0, attempts - 1),
                fallback=provider != order[0],
                started=started,
                usage=TokenUsage(
                    input_tokens=estimated_input,
                    output_tokens=estimated_output,
                    total_tokens=estimated_input + estimated_output,
                    provider_reported=False,
                ),
            )