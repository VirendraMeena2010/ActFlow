from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any, cast

import httpx

from app.llm.provider import LLMProvider
from app.llm.types import (
    AuthenticationError,
    InvalidResponseError,
    LLMRequest,
    LLMResponse,
    ProviderUnavailableError,
    RateLimitError,
    TimeoutError,
    TokenUsage,
    validate_request,
)


class OpenAICompatibleProvider(LLMProvider):
    name = "openai"

    def __init__(
        self,
        api_key: str,
        base_url: str = "https://api.aicredits.in/v1",
        model: str = "gpt-4o-mini",
        *,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        if not isinstance(api_key, str) or not api_key.strip():
            raise ValueError("An AI provider API key is required.")

        if not isinstance(base_url, str) or not base_url.strip():
            raise ValueError("An AI provider base URL is required.")

        if not isinstance(model, str) or not model.strip():
            raise ValueError("An AI provider model is required.")

        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.default_model = model
        self.client = client or httpx.AsyncClient(
            timeout=30.0,
            trust_env=False,
        )
        self._owns_client = client is None

    def supports(self, capability: str) -> bool:
        return capability in {"chat", "stream", "structured"}

    async def aclose(self) -> None:
        if self._owns_client:
            await self.client.aclose()

    def _payload(self, request: LLMRequest) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": request.model or self.default_model,
            "messages": [
                {
                    "role": message.role,
                    "content": message.content,
                }
                for message in request.messages
            ],
            "temperature": request.temperature,
            "max_tokens": (
                request.max_tokens
                if request.max_tokens is not None
                else 4096
            ),
        }

        if request.structured_schema is not None:
            payload["response_format"] = {"type": "json_object"}

        return payload

    @staticmethod
    def _raise_for_status(status_code: int) -> None:
        if status_code == 401 or status_code == 403:
            raise AuthenticationError(
                "AI provider authentication failed."
            )

        if status_code == 429:
            raise RateLimitError(
                "AI provider rate limit reached."
            )

        if status_code >= 500:
            raise ProviderUnavailableError(
                "AI provider server error."
            )

        if status_code >= 400:
            raise InvalidResponseError(
                "AI provider rejected the request."
            )

    @staticmethod
    def _parse_usage(data: Any) -> TokenUsage:
        if not isinstance(data, dict):
            return TokenUsage()

        prompt = data.get("prompt_tokens")
        completion = data.get("completion_tokens")
        total = data.get("total_tokens")

        values = (prompt, completion, total)

        if any(
            type(value) is not int or value < 0
            for value in values
        ):
            return TokenUsage()

        return TokenUsage(
            input_tokens=cast(int, prompt),
            output_tokens=cast(int, completion),
            total_tokens=cast(int, total),
            provider_reported=True,
        )

    async def complete(self, request: LLMRequest) -> LLMResponse:
        validate_request(request)

        payload = self._payload(request)

        try:
            response = await self.client.post(
                f"{self.base_url}/chat/completions",
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
                timeout=request.timeout_seconds,
            )
        except httpx.TimeoutException as exc:
            raise TimeoutError(
                "AI provider request timed out."
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderUnavailableError(
                "AI provider is temporarily unavailable."
            ) from exc

        self._raise_for_status(response.status_code)

        try:
            data = response.json()
            choices = data["choices"]
            choice = choices[0]
            message = choice["message"]
            content = message["content"]
        except (
            ValueError,
            TypeError,
            KeyError,
            IndexError,
        ) as exc:
            raise InvalidResponseError(
                "Invalid AI provider response."
            ) from exc

        if (
            not isinstance(content, str)
            or not content.strip()
            or len(content) > 64_000
        ):
            raise InvalidResponseError(
                "Invalid AI provider answer."
            )

        usage = self._parse_usage(data.get("usage"))

        response_model = data.get("model")
        if not isinstance(response_model, str) or not response_model:
            response_model = payload["model"]

        return LLMResponse(
            content=content,
            model=response_model,
            provider=self.name,
            usage=usage,
            request_id=request.request_id,
        )

    async def stream(
        self,
        request: LLMRequest,
    ) -> AsyncIterator[str]:
        validate_request(request)

        payload = self._payload(request)
        payload["stream"] = True

        try:
            async with self.client.stream(
                "POST",
                f"{self.base_url}/chat/completions",
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                    "Accept": "text/event-stream",
                },
                json=payload,
                timeout=request.timeout_seconds,
            ) as response:
                self._raise_for_status(response.status_code)

                async for line in response.aiter_lines():
                    if not line or not line.startswith("data:"):
                        continue

                    data_text = line[5:].strip()

                    if data_text == "[DONE]":
                        break

                    try:
                        data = json.loads(data_text)
                    except json.JSONDecodeError as exc:
                        raise InvalidResponseError(
                            "Invalid AI stream event."
                        ) from exc

                    if not isinstance(data, dict):
                        raise InvalidResponseError(
                            "Invalid AI stream event."
                        )

                    choices = data.get("choices")

                    if not isinstance(choices, list) or not choices:
                        # Some providers send usage-only events.
                        continue

                    choice = choices[0]

                    if not isinstance(choice, dict):
                        raise InvalidResponseError(
                            "Invalid AI stream choice."
                        )

                    delta = choice.get("delta", {})

                    if not isinstance(delta, dict):
                        raise InvalidResponseError(
                            "Invalid AI stream delta."
                        )

                    content = delta.get("content")

                    if content is None:
                        continue

                    if not isinstance(content, str):
                        raise InvalidResponseError(
                            "Invalid AI stream content."
                        )

                    if content:
                        yield content

        except httpx.TimeoutException as exc:
            raise TimeoutError(
                "AI provider stream timed out."
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderUnavailableError(
                "AI provider stream is unavailable."
            ) from exc