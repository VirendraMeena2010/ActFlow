"""LiteLLM-backed LLM gateway adapter.

This module replaces ActFlow's custom provider abstraction, routing, fallback,
retry, timeout, and rate-limit handling with LiteLLM, while preserving the
existing ``LLMRequest`` / ``LLMResponse`` contract used by callers
(extraction, conversations, etc.).

Application-specific concerns - authorization, workspace/tenant isolation,
usage persistence, and product policies - remain in ActFlow's own layers and
are deliberately NOT delegated to LiteLLM.
"""

from __future__ import annotations

import asyncio
import importlib
import json
import logging
import math
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any

from app.llm.types import (
    AuthenticationError,
    InvalidResponseError,
    LLMError,
    LLMRequest,
    LLMResponse,
    ProviderUnavailableError,
    RateLimitError,
    TokenUsage,
    public_error_message,
    validate_request,
)
from app.llm.types import (
    TimeoutError as LLMTimeoutError,
)
from app.observability.langfuse import observer

logger = logging.getLogger(__name__)


class _LazySDK:
    def __getattr__(self, name: str) -> Any:
        return getattr(importlib.import_module("litellm"), name)


litellm = _LazySDK()

# Map ActFlow task types to LiteLLM metadata tags for observability.
_TASK_TYPE_METADATA = {
    "general": "actflow_general",
    "daily_summary": "actflow_daily_summary",
    "email_classification": "actflow_email_classification",
    "structured_extraction": "actflow_structured_extraction",
}


def _model_for_litellm(model: str | None, default: str) -> str:
    """Resolve a model name for LiteLLM.

    If the caller already specified a provider prefix (e.g. ``openai/``),
    pass it through unchanged. Otherwise prefix with ``openai/`` so LiteLLM
    routes to the OpenAI-compatible endpoint. ActFlow's existing config uses
    OpenAI-compatible models by default.
    """
    if not model:
        model = default
    if "/" in model:
        return model
    return f"openai/{model}"


def _map_litellm_error(exc: Exception) -> LLMError:
    """Map LiteLLM exceptions to ActFlow's LLMError types."""
    if isinstance(exc, LLMError):
        return type(exc)(public_error_message(exc))
    if isinstance(exc, TimeoutError):
        return LLMTimeoutError("AI response timed out. Please try again.")
    types = litellm.exceptions
    if isinstance(exc, types.AuthenticationError):
        return AuthenticationError("AI provider authentication failed. Contact your administrator.")
    if isinstance(exc, types.RateLimitError):
        return RateLimitError("AI provider rate limit reached. Please try again later.")
    if isinstance(exc, types.Timeout):
        return LLMTimeoutError("AI response timed out. Please try again.")
    if isinstance(exc, (types.ServiceUnavailableError, types.APIConnectionError)):
        return ProviderUnavailableError("AI provider is temporarily unavailable. Please try again.")
    if isinstance(exc, types.BadRequestError):
        return InvalidResponseError("The AI provider could not process this request.")
    return ProviderUnavailableError("AI provider is temporarily unavailable. Please try again.")


def _extract_usage(response: Any) -> TokenUsage:
    """Extract token usage from a LiteLLM response.

    LiteLLM populates ``response.usage`` with prompt/completion/total tokens
    and ``response._hidden_params`` with cost information when available.
    """
    reported_usage = getattr(response, "usage", None)
    usage = reported_usage or {}
    is_dict = isinstance(usage, dict)
    input_tokens = (
        getattr(usage, "prompt_tokens", usage.get("prompt_tokens", 0) if is_dict else 0) or 0
    )
    output_tokens = (
        getattr(
            usage,
            "completion_tokens",
            usage.get("completion_tokens", 0) if is_dict else 0,
        )
        or 0
    )
    total_tokens = (
        getattr(usage, "total_tokens", usage.get("total_tokens", 0) if is_dict else 0) or 0
    )
    if any(
        type(value) is not int or value < 0 for value in (input_tokens, output_tokens, total_tokens)
    ):
        return TokenUsage(provider_reported=False)
    if total_tokens == 0:
        total_tokens = input_tokens + output_tokens
    return TokenUsage(
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        total_tokens=total_tokens,
        provider_reported=reported_usage is not None,
    )


def _extract_cost(response: Any) -> float | None:
    """Best-effort cost extraction from LiteLLM response metadata."""
    hidden = getattr(response, "_hidden_params", None) or {}
    if not isinstance(hidden, dict):
        return None
    cost = hidden.get("response_cost")
    if cost is not None:
        try:
            value = float(cost)
            return value if math.isfinite(value) and value >= 0 else None
        except (TypeError, ValueError):
            return None
    # Unknown pricing stays unknown; accounting must not trigger catalog I/O.
    return None


class LiteLLMGateway:
    """LiteLLM-backed gateway preserving ActFlow's LLMGateway contract.

    Responsibilities delegated to LiteLLM:
      - Provider abstraction (OpenAI, Azure, Anthropic, etc. via model name)
      - Model routing and fallback (litellm.fallbacks)
      - Retry and timeout handling (litellm retry/timeout params)
      - Rate-limit handling (LiteLLM retries on 429)
      - Token usage and cost tracking (response.usage / cost_per_token)
      - Provider error normalization (mapped to ActFlow LLMError types)

    Responsibilities retained by ActFlow:
      - Authorization and workspace/tenant isolation (checked by callers)
      - Usage persistence to the database (via ``persist`` callback)
      - Product-specific policy decisions
    """

    def __init__(
        self,
        *,
        default_model: str = "gpt-4o-mini",
        persist: Callable[[dict[str, Any]], Awaitable[None]] | None = None,
        timeout_seconds: float = 30.0,
        max_retries: int = 2,
        enable_fallback: bool = True,
        router: Any | None = None,
        task_models: dict[str, str] | None = None,
        max_concurrent_requests: int = 8,
        configured: bool = True,
        router_factory: Callable[[], Any] | None = None,
        persistence_timeout_seconds: float = 2.0,
        cleanup_timeout_seconds: float = 2.0,
    ) -> None:
        self.default_model = default_model
        self.persist = persist
        if (
            type(max_retries) is not int
            or not 0 <= max_retries <= 3
            or type(max_concurrent_requests) is not int
            or not 1 <= max_concurrent_requests <= 64
        ):
            raise ValueError("Invalid AI retry/concurrency configuration")
        if any(
            type(value) not in {float, int} or not math.isfinite(value) or not 0 < value <= 120
            for value in (timeout_seconds, persistence_timeout_seconds, cleanup_timeout_seconds)
        ):
            raise ValueError("Invalid AI deadline configuration")
        self.timeout_seconds = min(timeout_seconds, 45.0)
        self.persistence_timeout_seconds = min(persistence_timeout_seconds, 5.0)
        self.cleanup_timeout_seconds = min(cleanup_timeout_seconds, 5.0)
        self.max_retries = max_retries
        self.enable_fallback = enable_fallback
        self.router = router
        self.router_factory = router_factory
        self.task_models = task_models or {}
        self.configured = configured
        self._semaphore = asyncio.Semaphore(max_concurrent_requests)
        self.usage_records: list[dict[str, Any]] = []

    def _router(self) -> Any:
        if self.router is None and self.router_factory is not None:
            self.router = self.router_factory()
            self.router_factory = None
        return self.router

    def supports(self, capability: str) -> bool:
        return capability in {"chat", "structured", "stream"}

    async def complete(self, request: LLMRequest) -> LLMResponse:
        validate_request(request)
        if request.request_id is None:
            request.request_id = str(uuid.uuid4())

        model = _model_for_litellm(
            request.model or self.task_models.get(request.task_type.value), self.default_model
        )
        messages = [{"role": m.role, "content": m.content} for m in request.messages]

        kwargs: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": request.temperature,
            "timeout": request.timeout_seconds or self.timeout_seconds,
            "max_retries": self.max_retries,
            "metadata": {
                "actflow_request_id": request.request_id,
                "actflow_task_type": request.task_type.value,
                "actflow_organization_id": request.organization_id or "",
                "actflow_workspace_id": request.workspace_id or "",
            },
        }
        kwargs["max_tokens"] = request.max_tokens if request.max_tokens is not None else 4096

        # LiteLLM structured output: pass response_format for JSON mode.
        if request.structured_schema:
            kwargs["response_format"] = {"type": "json_object"}

        start = time.perf_counter()
        trace_id = request.trace_id or observer.create_trace_id()
        response: Any = None

        try:
            if not self.configured:
                raise AuthenticationError(
                    "AI provider is not configured. Contact your administrator."
                )
            if request.stream:
                raise InvalidResponseError("Use the streaming operation for streaming requests.")
            async with asyncio.timeout(min(request.timeout_seconds, self.timeout_seconds)):
                async with self._semaphore:
                    router = self._router()
                    if router is not None:
                        kwargs.pop("max_retries")  # Router owns the sole retry budget.
                        kwargs["disable_fallbacks"] = not self.enable_fallback
                        response = await router.acompletion(**kwargs)
                    else:
                        response = await litellm.acompletion(**kwargs)
            resp = self._build_response(
                request=request, response=response, model=model, start=start
            )
        except asyncio.CancelledError:
            await self._record_usage(
                request=request,
                provider=model,
                status="cancelled",
                latency_ms=(time.perf_counter() - start) * 1000,
            )
            raise
        except Exception as exc:  # noqa: BLE001 - normalize all LiteLLM errors
            mapped = _map_litellm_error(exc)
            # Record failure usage.
            await self._record_usage(
                request=request,
                provider=model,
                status="failed",
                error=type(exc).__name__,
                response=self._usage_response(request, response, model, start),
                latency_ms=(time.perf_counter() - start) * 1000,
            )
            observer.record_llm_generation(
                trace_id=trace_id,
                request_id=request.request_id,
                model=model,
                input_tokens=_extract_usage(response).input_tokens,
                output_tokens=_extract_usage(response).output_tokens,
                total_tokens=_extract_usage(response).total_tokens,
                latency_ms=(time.perf_counter() - start) * 1000,
                provider=model,
                status="failed",
                input_data=messages,
            )
            raise mapped from exc

        # Record successful usage.
        await self._record_usage(
            request=request,
            provider=resp.provider,
            status="success",
            response=resp,
        )
        observer.record_llm_generation(
            trace_id=trace_id,
            request_id=resp.request_id or "",
            model=resp.model,
            input_tokens=resp.usage.input_tokens,
            output_tokens=resp.usage.output_tokens,
            total_tokens=resp.usage.total_tokens,
            latency_ms=resp.latency_ms,
            provider=resp.provider,
            cost=_extract_cost(response),
            fallback_used=resp.fallback_used,
            retries=resp.retries,
            status="success",
            input_data=messages,
            output_data=resp.content,
        )
        return resp

    async def stream(self, request: LLMRequest) -> AsyncIterator[str]:
        validate_request(request)
        if request.structured_schema is not None:
            raise InvalidResponseError("Structured streaming is not supported.")
        request.request_id = request.request_id or str(uuid.uuid4())
        kwargs: dict[str, Any] = {
            "model": _model_for_litellm(
                request.model or self.task_models.get(request.task_type.value), self.default_model
            ),
            "messages": [{"role": m.role, "content": m.content} for m in request.messages],
            "temperature": request.temperature,
            "timeout": request.timeout_seconds or self.timeout_seconds,
            "max_retries": self.max_retries,
            "stream": True,
            "stream_options": {"include_usage": True},
            "metadata": {
                "actflow_request_id": request.request_id,
                "actflow_organization_id": request.organization_id or "",
                "actflow_workspace_id": request.workspace_id or "",
            },
        }
        kwargs["max_tokens"] = request.max_tokens if request.max_tokens is not None else 4096
        start = time.perf_counter()
        stream: Any = None
        last_usage: Any = None
        status = "failed"
        error: str | None = None
        characters = 0
        output_chunks: list[str] = []
        actual_model = kwargs["model"]
        last_chunk: Any = None
        try:
            if not self.configured:
                raise AuthenticationError(
                    "AI provider is not configured. Contact your administrator."
                )
            async with asyncio.timeout(min(request.timeout_seconds, self.timeout_seconds)):
                async with self._semaphore:
                    router = self._router()
                    if router is not None:
                        kwargs.pop("max_retries")
                        # Never restart a partially emitted answer on another deployment.
                        kwargs["disable_fallbacks"] = True
                        stream = await router.acompletion(**kwargs)
                    else:
                        stream = await litellm.acompletion(**kwargs)
                    async for chunk in stream:
                        last_chunk = chunk
                        reported_model = getattr(chunk, "model", None)
                        if isinstance(reported_model, str) and reported_model:
                            actual_model = reported_model
                        if getattr(chunk, "usage", None) is not None:
                            last_usage = chunk
                        choices = getattr(chunk, "choices", None)
                        delta = getattr(choices[0], "delta", None) if choices else None
                        content = getattr(delta, "content", None)
                        if content:
                            if not isinstance(content, str) or characters + len(content) > 64000:
                                raise InvalidResponseError("Invalid AI stream content.")
                            characters += len(content)
                            output_chunks.append(content)
                            yield content
            if characters == 0:
                raise InvalidResponseError("Empty AI stream.")
            status = "success"
        except (asyncio.CancelledError, GeneratorExit):
            status = "cancelled"
            raise
        except Exception as exc:  # noqa: BLE001
            error = type(exc).__name__
            raise _map_litellm_error(exc) from exc
        finally:
            if stream is not None and callable(getattr(stream, "aclose", None)):
                try:
                    async with asyncio.timeout(self.cleanup_timeout_seconds):
                        await stream.aclose()
                except Exception:
                    logger.warning("llm_stream_cleanup_failed")
            usage = _extract_usage(last_usage) if last_usage is not None else TokenUsage()
            response = LLMResponse(
                content="",
                model=actual_model,
                provider=actual_model.split("/", 1)[0],
                usage=usage,
                request_id=request.request_id,
                latency_ms=(time.perf_counter() - start) * 1000,
                estimated_cost=_extract_cost(last_usage) if last_usage is not None else None,
                retries=_attempt_counter(last_chunk, "x-litellm-attempted-retries"),
                fallback_used=_attempt_counter(last_chunk, "x-litellm-attempted-fallbacks") > 0,
            )
            await self._record_usage(
                request=request,
                provider=response.provider,
                status=status,
                response=response,
                error=error,
            )
            observer.record_llm_generation(
                trace_id=request.trace_id or observer.create_trace_id(),
                request_id=request.request_id,
                model=response.model,
                provider=response.provider,
                input_tokens=usage.input_tokens,
                output_tokens=usage.output_tokens,
                total_tokens=usage.total_tokens,
                latency_ms=response.latency_ms,
                cost=response.estimated_cost,
                status=status,
                input_data=kwargs["messages"],
                output_data="".join(output_chunks),
            )

    def _build_response(
        self,
        *,
        request: LLMRequest,
        response: Any,
        model: str,
        start: float,
    ) -> LLMResponse:
        content = ""
        try:
            content = response.choices[0].message.content or ""
        except (AttributeError, IndexError, TypeError):
            content = ""

        if not isinstance(content, str) or not content.strip() or len(content) > 64000:
            raise InvalidResponseError("The AI provider returned an empty or invalid answer.")
        structured = None
        if request.structured_schema is not None:
            from jsonschema import Draft202012Validator

            try:
                structured = json.loads(content)
                Draft202012Validator(request.structured_schema).validate(structured)
                if not isinstance(structured, dict):
                    raise ValueError("Structured output must be an object")
            except Exception as exc:
                raise InvalidResponseError(
                    "The AI provider returned invalid structured output."
                ) from exc
        usage = _extract_usage(response)
        latency_ms = (time.perf_counter() - start) * 1000
        hidden = getattr(response, "_hidden_params", None) or {}
        if not isinstance(hidden, dict):
            hidden = {}
        actual_model = getattr(response, "model", None) or model
        provider = hidden.get("custom_llm_provider") or model.split("/", 1)[0]

        return LLMResponse(
            content=content,
            model=actual_model,
            provider=provider,
            structured=structured,
            usage=usage,
            latency_ms=latency_ms,
            request_id=request.request_id,
            fallback_used=_attempt_counter(response, "x-litellm-attempted-fallbacks") > 0,
            retries=_attempt_counter(response, "x-litellm-attempted-retries"),
            estimated_cost=_extract_cost(response),
        )

    @staticmethod
    def _usage_response(request: LLMRequest, raw: Any, model: str, start: float) -> LLMResponse:
        actual_model = getattr(raw, "model", None)
        if not isinstance(actual_model, str) or not actual_model:
            actual_model = model
        return LLMResponse(
            content="",
            model=actual_model,
            provider=actual_model.split("/", 1)[0],
            usage=_extract_usage(raw),
            request_id=request.request_id,
            latency_ms=(time.perf_counter() - start) * 1000,
            estimated_cost=_extract_cost(raw),
            retries=_attempt_counter(raw, "x-litellm-attempted-retries"),
            fallback_used=_attempt_counter(raw, "x-litellm-attempted-fallbacks") > 0,
        )

    async def _record_usage(
        self,
        *,
        request: LLMRequest,
        provider: str,
        status: str,
        response: LLMResponse | None = None,
        error: str | None = None,
        latency_ms: float = 0.0,
    ) -> None:
        if response is not None:
            record = {
                "request_id": response.request_id,
                "provider": response.provider,
                "model": response.model,
                "task_type": request.task_type.value,
                "organization_id": request.organization_id,
                "workspace_id": request.workspace_id,
                "input_tokens": response.usage.input_tokens,
                "output_tokens": response.usage.output_tokens,
                "total_tokens": response.usage.total_tokens,
                "latency_ms": response.latency_ms,
                "status": status,
                "retry_count": response.retries,
                "fallback_used": response.fallback_used,
                "usage_reported_by_provider": response.usage.provider_reported,
                "estimated_cost": response.estimated_cost,
            }
        else:
            record = {
                "request_id": request.request_id,
                "provider": provider.split("/", 1)[0],
                "model": request.model or self.default_model,
                "task_type": request.task_type.value,
                "organization_id": request.organization_id,
                "workspace_id": request.workspace_id,
                "input_tokens": 0,
                "output_tokens": 0,
                "total_tokens": 0,
                "latency_ms": latency_ms,
                "status": status,
                "retry_count": 0,
                "fallback_used": False,
                "error": error,
                "usage_reported_by_provider": False,
            }
        self.usage_records.append(record)
        record.update(
            correlation_id=request.correlation_id,
            workflow_id=request.workflow_id,
            job_id=request.job_id,
            tool_id=request.tool_id,
        )
        del self.usage_records[:-200]
        if self.persist:
            try:
                async with asyncio.timeout(self.persistence_timeout_seconds):
                    await self.persist(record)
            except Exception as exc:
                logger.warning("llm_usage_persistence_failed: %s", type(exc).__name__)


def _attempt_counter(response: Any, header: str) -> int:
    hidden = getattr(response, "_hidden_params", None) or {}
    if not isinstance(hidden, dict):
        return 0
    headers = hidden.get("additional_headers", {})
    if not isinstance(headers, dict):
        return 0
    value = headers.get(header, 0)
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return 0
    return parsed if type(value) is not bool and 0 <= parsed <= 32 else 0
