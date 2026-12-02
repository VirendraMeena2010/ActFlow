from __future__ import annotations

import builtins
import json
import math
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class TaskType(StrEnum):
    GENERAL = "general"
    DAILY_SUMMARY = "daily_summary"
    EMAIL_CLASSIFICATION = "email_classification"
    STRUCTURED_EXTRACTION = "structured_extraction"


@dataclass
class LLMMessage:
    role: str
    content: str


@dataclass
class LLMRequest:
    messages: list[LLMMessage]
    model: str | None = None
    provider: str | None = None
    task_type: TaskType = TaskType.GENERAL
    temperature: float = 0.2
    max_tokens: int | None = None
    stream: bool = False
    structured_schema: dict[str, Any] | None = None
    organization_id: str | None = None
    workspace_id: str | None = None
    user_id: str | None = None
    request_id: str | None = None
    trace_id: str | None = None
    timeout_seconds: float = 30.0
    correlation_id: str | None = None
    workflow_id: str | None = None
    job_id: str | None = None
    tool_id: str | None = None


@dataclass
class TokenUsage:
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    provider_reported: bool = False


@dataclass
class LLMResponse:
    content: str
    model: str
    provider: str
    usage: TokenUsage = field(default_factory=TokenUsage)
    structured: dict[str, Any] | None = None
    latency_ms: float = 0.0
    request_id: str | None = None
    fallback_used: bool = False
    retries: int = 0
    estimated_cost: float | None = None


class LLMError(Exception):
    retryable: bool = False


class ProviderUnavailableError(LLMError):
    retryable = True


class RateLimitError(LLMError):
    retryable = True


class TimeoutError(LLMError):
    retryable = True


class InvalidResponseError(LLMError):
    retryable = False


class AuthenticationError(LLMError):
    retryable = False


def public_error_message(error: BaseException) -> str:
    if isinstance(error, AuthenticationError):
        return "AI provider authentication is unavailable. Contact your administrator."

    if isinstance(error, RateLimitError):
        return "AI provider rate limit reached. Please try again later."

    if isinstance(error, (TimeoutError, builtins.TimeoutError)):
        return "AI response timed out. Please try again."

    if isinstance(error, InvalidResponseError):
        return "The AI provider returned an invalid response. Please try again."

    return "The assistant is temporarily unavailable. Please try again."


def _validate_optional_identifier(value: str | None, field_name: str) -> None:
    if value is not None and (
        not isinstance(value, str)
        or not value.strip()
        or len(value) > 256
    ):
        raise InvalidResponseError(f"Invalid AI request {field_name}.")


def validate_request(request: LLMRequest) -> None:
    if not isinstance(request, LLMRequest):
        raise InvalidResponseError("Invalid AI request.")

    if (
        not isinstance(request.messages, list)
        or not request.messages
        or len(request.messages) > 64
    ):
        raise InvalidResponseError("Invalid AI prompt message count.")

    allowed_roles = {"system", "user", "assistant", "tool"}
    characters = 0

    for message in request.messages:
        if not isinstance(message, LLMMessage):
            raise InvalidResponseError("Invalid AI prompt message.")

        if message.role not in allowed_roles:
            raise InvalidResponseError("Invalid AI prompt message role.")

        if not isinstance(message.content, str):
            raise InvalidResponseError("Invalid AI prompt message content.")

        characters += len(message.content) + len(message.role) + 64

    if not isinstance(request.task_type, TaskType):
        raise InvalidResponseError("Invalid AI task type.")

    if not isinstance(request.stream, bool):
        raise InvalidResponseError("Invalid AI streaming option.")

    if request.structured_schema is not None:
        if not isinstance(request.structured_schema, dict):
            raise InvalidResponseError("Invalid AI output schema.")

        try:
            schema_characters = len(
                json.dumps(
                    request.structured_schema,
                    ensure_ascii=True,
                    allow_nan=False,
                )
            )
        except (ValueError, TypeError, RecursionError) as exc:
            raise InvalidResponseError("Invalid AI output schema.") from exc

        if schema_characters > 16_000:
            raise InvalidResponseError("Invalid AI output schema size.")

        characters += schema_characters

    if characters > 64_000:
        raise InvalidResponseError("The AI prompt exceeds its size limit.")

    if (
        type(request.timeout_seconds) not in {int, float}
        or not math.isfinite(request.timeout_seconds)
        or not 0 < request.timeout_seconds <= 120
    ):
        raise InvalidResponseError("Invalid AI request deadline.")

    if (
        type(request.temperature) not in {int, float}
        or not math.isfinite(request.temperature)
        or not 0 <= request.temperature <= 2
    ):
        raise InvalidResponseError("Invalid AI temperature.")

    if request.max_tokens is not None and (
        type(request.max_tokens) is not int
        or not 1 <= request.max_tokens <= 16_000
    ):
        raise InvalidResponseError("Invalid AI output limit.")

    for field_name in (
        "model",
        "provider",
        "organization_id",
        "workspace_id",
        "user_id",
        "request_id",
        "trace_id",
        "correlation_id",
        "workflow_id",
        "job_id",
        "tool_id",
    ):
        _validate_optional_identifier(
            getattr(request, field_name),
            field_name,
        )