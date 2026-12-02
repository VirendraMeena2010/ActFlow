"""Privacy-conscious Langfuse observability for ActFlow.

Uses the current Langfuse observation API. LLM calls are recorded as
``generation`` observations; workflow and guardrail records are ``span``
observations. Telemetry failures must never fail an application request.

Content capture is disabled by default. When enabled explicitly, callers may
send prompt/response data to Langfuse. Do not enable it for sensitive ActFlow
workspaces without an appropriate data-handling decision.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import math
import re
import uuid
from collections.abc import Callable, Generator
from contextlib import contextmanager
from typing import Any

try:
    from langchain_core.callbacks import BaseCallbackHandler
except ImportError:  # Keep the application importable without LangChain.
    class BaseCallbackHandler:  # type: ignore[no-redef]
        """Fallback base class for optional LangChain integration."""


logger = logging.getLogger(__name__)

_COUNT_FIELDS = {
    "input_tokens",
    "output_tokens",
    "total_tokens",
    "latency_ms",
    "duration_ms",
    "cost",
    "retries",
    "policy_version",
    "item_count",
    "failed_source_count",
    "suggestion_count",
    "prompt_count",
}
_IDENTIFIER_FIELDS = {
    "request_id",
    "correlation_id",
    "organization_id",
    "workspace_id",
    "user_id",
    "conversation_id",
    "workflow_id",
    "job_id",
    "tool_id",
}
_LABEL_FIELDS = {
    "model",
    "provider",
    "task_type",
    "workflow",
    "step",
    "stage",
    "policy_id",
    "decision",
    "violation_category",
    "status",
    "error_type",
}
_BOOL_FIELDS = {"fallback_used", "usage_reported_by_provider", "completed"}
_SAFE_LABEL = re.compile(r"[a-zA-Z0-9_.:/-]{1,128}\Z")


def normalize_trace_id(value: str | None = None) -> str:
    """Return a valid 32-character hexadecimal trace identifier."""
    if value is None:
        return uuid.uuid4().hex
    try:
        return uuid.UUID(str(value)).hex
    except (ValueError, TypeError, AttributeError):
        return hashlib.sha256(str(value).encode("utf-8")).hexdigest()[:32]


def safe_metadata(metadata: dict[str, Any] | None) -> dict[str, Any]:
    """Allowlist telemetry metadata; reject arbitrary payloads and secrets."""
    safe: dict[str, Any] = {}
    for key, value in (metadata or {}).items():
        if key in _COUNT_FIELDS:
            if (
                type(value) in (int, float)
                and math.isfinite(value)
                and value >= 0
            ):
                safe[key] = value
        elif key in _IDENTIFIER_FIELDS and isinstance(value, str) and value:
            safe[key] = normalize_trace_id(value)
        elif (
            key in _LABEL_FIELDS
            and isinstance(value, str)
            and _SAFE_LABEL.fullmatch(value)
        ):
            safe[key] = value
        elif key in _BOOL_FIELDS and type(value) is bool:
            safe[key] = value
    return safe


def _safe_error_name(error: BaseException) -> str:
    """Return only the exception class, never its message or payload."""
    return type(error).__name__


class LangfuseObserver:
    """Thin, fail-open wrapper around the Langfuse Python SDK."""

    def __init__(
        self,
        *,
        client_factory: Callable[[], Any] | None = None,
        capture_content: bool = False,
    ) -> None:
        self._client: Any | None = None
        self._client_factory = client_factory
        self._enabled = client_factory is not None
        self._capture_content = bool(capture_content)

    def configure(self, client_factory: Callable[[], Any] | None) -> None:
        """Configure an injected client factory (useful for tests)."""
        old_client = self._client
        self._client = None
        self._client_factory = client_factory
        self._enabled = client_factory is not None
        if old_client is not None:
            self._safe_client_call(old_client, "shutdown")

    def configure_from_settings(
        self,
        *,
        public_key: str | None,
        secret_key: str | None,
        host: str,
        enabled: bool = False,
        capture_content: bool = False,
    ) -> None:
        """Configure lazy SDK construction without reading environment files."""
        self._client = None
        self._client_factory = None
        self._capture_content = bool(capture_content)
        self._enabled = bool(enabled and public_key and secret_key)

        if not self._enabled:
            logger.info("langfuse_disabled")
            return

        def create_client() -> Any:
            from langfuse import Langfuse

            return Langfuse(
                public_key=public_key,
                secret_key=secret_key,
                host=host,
            )

        self._client_factory = create_client
        logger.info("langfuse_configured")

    @property
    def enabled(self) -> bool:
        return self._enabled

    @property
    def capture_content(self) -> bool:
        return self._capture_content

    def create_trace_id(self) -> str:
        return normalize_trace_id()

    def _get_client(self) -> Any | None:
        if not self._enabled:
            return None
        if self._client is not None:
            return self._client
        if self._client_factory is None:
            return None
        try:
            self._client = self._client_factory()
        except Exception as exc:  # telemetry must not break application flow
            self._enabled = False
            logger.warning(
                "langfuse_client_unavailable error_type=%s",
                _safe_error_name(exc),
            )
            return None
        return self._client

    @staticmethod
    def _safe_client_call(client: Any, method_name: str) -> None:
        method = getattr(client, method_name, None)
        if not callable(method):
            return
        try:
            method()
        except Exception as exc:
            logger.warning(
                "langfuse_%s_failed error_type=%s",
                method_name,
                _safe_error_name(exc),
            )

    @contextmanager
    def trace_llm_call(
        self,
        *,
        trace_id: str,
        request_id: str,
        model: str,
        task_type: str,
        organization_id: str | None = None,
        workspace_id: str | None = None,
    ) -> Generator[Any, None, None]:
        """Create a parent span for one LLM operation."""
        client = self._get_client()
        if client is None:
            yield _NoopObservation()
            return

        metadata = safe_metadata(
            {
                "model": model,
                "task_type": task_type,
                "request_id": request_id,
                "organization_id": organization_id,
                "workspace_id": workspace_id,
            }
        )
        try:
            observation = client.start_observation(
                trace_context={"trace_id": normalize_trace_id(trace_id)},
                name="llm.call",
                as_type="span",
                metadata=metadata,
            )
        except Exception as exc:
            logger.warning(
                "langfuse_trace_span_failed error_type=%s",
                _safe_error_name(exc),
            )
            yield _NoopObservation()
            return

        try:
            yield _SafeObservation(observation)
        finally:
            try:
                observation.end()
            except Exception as exc:
                logger.warning(
                    "langfuse_observation_end_failed error_type=%s",
                    _safe_error_name(exc),
                )

    def record_llm_generation(
        self,
        *,
        trace_id: str,
        request_id: str,
        model: str,
        input_tokens: int,
        output_tokens: int,
        total_tokens: int,
        latency_ms: float,
        provider: str,
        cost: float | None = None,
        fallback_used: bool = False,
        retries: int = 0,
        status: str = "success",
        correlation_id: str | None = None,
        workflow_id: str | None = None,
        job_id: str | None = None,
        tool_id: str | None = None,
        input_data: Any | None = None,
        output_data: Any | None = None,
        error_type: str | None = None,
    ) -> None:
        """Record one real Langfuse generation, including token usage.

        Prompt/response payloads are included only when ``capture_content=True``.
        The caller should pass already-redacted, bounded data when content
        capture is enabled.
        """
        client = self._get_client()
        if client is None:
            return

        metadata = safe_metadata(
            {
                "request_id": request_id,
                "correlation_id": correlation_id,
                "workflow_id": workflow_id,
                "job_id": job_id,
                "tool_id": tool_id,
                "provider": provider,
                "model": model,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "total_tokens": total_tokens,
                "latency_ms": latency_ms,
                "cost": cost,
                "fallback_used": fallback_used,
                "retries": retries,
                "status": status,
                "error_type": error_type,
            }
        )

        generation = None
        try:
            generation = client.start_observation(
                trace_context={"trace_id": normalize_trace_id(trace_id)},
                name="llm.generation",
                as_type="generation",
                model=model,
                usage_details={
                    "input_tokens": max(0, int(input_tokens)),
                    "output_tokens": max(0, int(output_tokens)),
                    "total_tokens": max(0, int(total_tokens)),
                },
                cost_details=(
                    {"total": float(cost)}
                    if cost is not None
                    and type(cost) in (int, float)
                    and math.isfinite(cost)
                    and cost >= 0
                    else None
                ),
                metadata=metadata,
                input=(
                    input_data
                    if self._capture_content and input_data is not None
                    else None
                ),
                output=(
                    output_data
                    if self._capture_content and output_data is not None
                    else None
                ),
                level="ERROR" if status == "error" else "DEFAULT",
                status_message=error_type if status == "error" else None,
            )
        except Exception as exc:
            logger.warning(
                "langfuse_generation_create_failed error_type=%s",
                _safe_error_name(exc),
            )
            return
        finally:
            if generation is not None:
                try:
                    generation.end()
                except Exception as exc:
                    logger.warning(
                        "langfuse_generation_end_failed error_type=%s",
                        _safe_error_name(exc),
                    )

    def record_guardrail_decision(
        self,
        *,
        trace_id: str,
        workflow: str,
        stage: str,
        policy_id: str,
        policy_version: int,
        decision: str,
        violation_category: str | None = None,
        duration_ms: float | None = None,
    ) -> None:
        self._record_span(
            trace_id=trace_id,
            name="guardrail.decision",
            metadata={
                "workflow": workflow,
                "stage": stage,
                "policy_id": policy_id,
                "policy_version": policy_version,
                "decision": decision,
                "violation_category": violation_category,
                "duration_ms": duration_ms,
            },
        )

    def record_workflow_step(
        self,
        *,
        trace_id: str,
        workflow: str,
        step: str,
        input_metadata: dict[str, Any] | None = None,
        output_metadata: dict[str, Any] | None = None,
        duration_ms: float | None = None,
        status: str | None = None,
    ) -> None:
        metadata = {
            **safe_metadata(input_metadata),
            **safe_metadata(output_metadata),
            "workflow": workflow,
            "step": step,
            "duration_ms": duration_ms,
            "status": status,
        }
        self._record_span(
            trace_id=trace_id,
            name="workflow.step",
            metadata=metadata,
        )

    def _record_span(
        self,
        *,
        trace_id: str,
        name: str,
        metadata: dict[str, Any],
    ) -> None:
        client = self._get_client()
        if client is None:
            return
        observation = None
        try:
            observation = client.start_observation(
                trace_context={"trace_id": normalize_trace_id(trace_id)},
                name=name,
                as_type="span",
                metadata=safe_metadata(metadata),
            )
        except Exception as exc:
            logger.warning(
                "langfuse_span_create_failed name=%s error_type=%s",
                name,
                _safe_error_name(exc),
            )
            return
        finally:
            if observation is not None:
                try:
                    observation.end()
                except Exception as exc:
                    logger.warning(
                        "langfuse_span_end_failed error_type=%s",
                        _safe_error_name(exc),
                    )

    def flush(self) -> None:
        client = self._get_client()
        if client is not None:
            self._safe_client_call(client, "flush")

    async def shutdown(self, *, timeout_seconds: float = 2.0) -> None:
        client = self._client
        self._client = None
        self._enabled = False
        if client is None:
            return
        try:
            async with asyncio.timeout(max(0.1, timeout_seconds)):
                await asyncio.to_thread(self._safe_client_call, client, "shutdown")
        except Exception as exc:
            logger.warning(
                "langfuse_shutdown_failed error_type=%s",
                _safe_error_name(exc),
            )


class _SafeObservation:
    """Expose only allowlisted metadata updates on an SDK observation."""

    def __init__(self, observation: Any) -> None:
        self._observation = observation

    def update(self, **kwargs: Any) -> None:
        metadata = safe_metadata(kwargs.get("metadata"))
        try:
            if metadata:
                self._observation.update(metadata=metadata)
        except Exception as exc:
            logger.warning(
                "langfuse_observation_update_failed error_type=%s",
                _safe_error_name(exc),
            )

    def end(self, **_: Any) -> None:
        try:
            self._observation.end()
        except Exception as exc:
            logger.warning(
                "langfuse_observation_end_failed error_type=%s",
                _safe_error_name(exc),
            )


class _NoopObservation:
    """No-op object returned when telemetry is disabled or unavailable."""

    def update(self, **_: Any) -> None:
        return

    def end(self, **_: Any) -> None:
        return


class LangfuseLangGraphHandler(BaseCallbackHandler):
    """Metadata-only LangChain/LangGraph callback handler.

    Callback methods are synchronous to match BaseCallbackHandler's contract.
    Input/output objects and exception messages are deliberately not captured.
    """

    name = "actflow_langfuse_handler"

    def __init__(self, observer: LangfuseObserver) -> None:
        super().__init__()
        self._observer = observer

    def _record(
        self,
        *,
        run_id: Any,
        step: str,
        workflow: str = "langgraph",
        metadata: dict[str, Any] | None = None,
        status: str | None = None,
    ) -> None:
        if not self._observer.enabled:
            return
        self._observer.record_workflow_step(
            trace_id=str(run_id) if run_id else self._observer.create_trace_id(),
            workflow=workflow,
            step=step,
            input_metadata=metadata,
            status=status,
        )

    def on_chain_start(
        self, serialized: dict[str, Any], inputs: dict[str, Any], **kwargs: Any
    ) -> None:
        tags = kwargs.get("tags") or []
        workflow = "langgraph"
        if isinstance(tags, (list, tuple)):
            safe_tags = [tag for tag in tags if isinstance(tag, str)]
            if safe_tags:
                workflow = safe_tags[0][:128]
        self._record(
            run_id=kwargs.get("run_id"),
            step="chain_start",
            workflow=workflow,
            metadata={"name": kwargs.get("name", "chain")},
        )

    def on_chain_end(self, outputs: dict[str, Any], **kwargs: Any) -> None:
        self._record(
            run_id=kwargs.get("run_id"),
            step="chain_end",
            status="success",
            metadata={"completed": True},
        )

    def on_chain_error(self, error: BaseException, **kwargs: Any) -> None:
        self._record(
            run_id=kwargs.get("run_id"),
            step="chain_error",
            status="error",
            metadata={"error_type": _safe_error_name(error)},
        )

    def on_llm_start(
        self, serialized: dict[str, Any], prompts: list[str], **kwargs: Any
    ) -> None:
        self._record(
            run_id=kwargs.get("run_id"),
            step="llm_start",
            metadata={
                "prompt_count": len(prompts) if isinstance(prompts, list) else 0
            },
        )

    def on_llm_end(self, response: Any, **kwargs: Any) -> None:
        self._record(
            run_id=kwargs.get("run_id"),
            step="llm_end",
            status="success",
            metadata={"completed": True},
        )

    def on_llm_error(self, error: BaseException, **kwargs: Any) -> None:
        self._record(
            run_id=kwargs.get("run_id"),
            step="llm_error",
            status="error",
            metadata={"error_type": _safe_error_name(error)},
        )

    def on_tool_start(
        self, serialized: dict[str, Any], input_str: str, **kwargs: Any
    ) -> None:
        self._record(
            run_id=kwargs.get("run_id"),
            step="tool_start",
            metadata={"tool_id": kwargs.get("name", "tool")},
        )

    def on_tool_end(self, output: str, **kwargs: Any) -> None:
        self._record(
            run_id=kwargs.get("run_id"),
            step="tool_end",
            status="success",
            metadata={"completed": True},
        )

    def on_tool_error(self, error: BaseException, **kwargs: Any) -> None:
        self._record(
            run_id=kwargs.get("run_id"),
            step="tool_error",
            status="error",
            metadata={"error_type": _safe_error_name(error)},
        )

    def on_agent_action(self, action: Any, **kwargs: Any) -> None:
        self._record(
            run_id=kwargs.get("run_id"),
            step="agent_action",
            metadata={"tool_id": getattr(action, "tool", "unknown")},
        )

    def on_agent_finish(self, finish: Any, **kwargs: Any) -> None:
        self._record(
            run_id=kwargs.get("run_id"),
            step="agent_finish",
            status="success",
            metadata={"completed": True},
        )


# Module-level observer; configure it during application startup.
observer = LangfuseObserver()