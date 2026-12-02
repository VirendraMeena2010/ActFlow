"""LLM gateway factory.

Builds the production gateway backed by LiteLLM while preserving ActFlow's
existing ``get_llm_gateway()`` contract. The legacy custom ``LLMGateway`` and
provider classes remain importable for tests and incremental migration, but the
application now routes LLM calls through LiteLLM.
"""

from __future__ import annotations

from typing import Any

from app.core.config import get_settings
from app.llm.gateway import LLMGateway  # noqa: F401  (legacy, kept for tests)
from app.llm.litellm_gateway import LiteLLMGateway, _model_for_litellm, litellm
from app.llm.mock_provider import MockProvider  # noqa: F401  (legacy, kept for tests)
from app.llm.openai_provider import OpenAICompatibleProvider  # noqa: F401  (legacy, kept for tests)
from app.llm.provider import LLMProvider  # noqa: F401  (legacy, kept for tests)
from app.llm.types import TaskType


async def _persist_gateway_usage(record: dict[str, Any]) -> None:
    from app.db.session import session_factory
    from app.llm.persistence import persist_usage

    async with session_factory() as session:
        await persist_usage(session, record)


def build_gateway(*, persist_usage: bool = True) -> LiteLLMGateway:
    """Build a LiteLLM-backed LLM gateway.

    Provider credentials are read from settings. LiteLLM handles provider
    abstraction, routing, fallback, retry, timeout, rate limiting, and token
    / cost tracking natively. ActFlow retains authorization, workspace
    isolation, and usage persistence.
    """
    settings = get_settings()
    task_models = settings.llm_task_models
    if set(task_models) - {task.value for task in TaskType}:
        raise ValueError("Unknown LLM task routing profile.")
    primary = _model_for_litellm(settings.llm_openai_model, settings.llm_openai_model)
    fallbacks = list(
        dict.fromkeys(
            _model_for_litellm(model, settings.llm_openai_model)
            for model in settings.llm_fallback_models
        )
    )
    models = list(
        dict.fromkeys(
            [
                primary,
                *fallbacks,
                *(
                    _model_for_litellm(model, settings.llm_openai_model)
                    for model in task_models.values()
                ),
            ]
        )
    )
    if any(not model.startswith("openai/") for model in models):
        raise ValueError("The configured endpoint uses OpenAI-compatible model deployments.")
    if len(models) > 8:
        raise ValueError("Too many configured AI deployments.")
    router_kwargs = dict(
        model_list=[
            {
                "model_name": model,
                "litellm_params": {
                    "model": model,
                    "api_key": settings.llm_openai_api_key,
                    "api_base": settings.llm_openai_base_url or None,
                    "max_retries": 0,
                },
            }
            for model in models
        ],
        num_retries=settings.llm_max_retries,
        retry_policy={
            "AuthenticationErrorRetries": 0,
            "BadRequestErrorRetries": 0,
            "ContentPolicyViolationErrorRetries": 0,
            "TimeoutErrorRetries": settings.llm_max_retries,
            "RateLimitErrorRetries": settings.llm_max_retries,
            "InternalServerErrorRetries": settings.llm_max_retries,
        },
        fallbacks=[{model: [item for item in fallbacks if item != model]} for model in models],
        max_fallbacks=len(fallbacks),
        timeout=settings.llm_timeout_seconds,
        default_max_parallel_requests=settings.llm_max_concurrent_requests,
        allowed_fails=3,
        cooldown_time=30,
        cache_responses=False,
        enable_health_check_routing=False,
    )

    def create_router() -> Any:
        return litellm.Router(**router_kwargs)

    return LiteLLMGateway(
        default_model=settings.llm_openai_model,
        timeout_seconds=settings.llm_timeout_seconds,
        max_retries=settings.llm_max_retries,
        enable_fallback=bool(fallbacks),
        router_factory=create_router,
        task_models=task_models,
        max_concurrent_requests=settings.llm_max_concurrent_requests,
        configured=bool(settings.llm_openai_api_key),
        persist=_persist_gateway_usage if persist_usage else None,
    )


_gateway: LiteLLMGateway | None = None


def get_llm_gateway() -> LiteLLMGateway:
    global _gateway
    if _gateway is None:
        _gateway = build_gateway()
    return _gateway


def reset_llm_gateway() -> None:
    global _gateway
    _gateway = None
