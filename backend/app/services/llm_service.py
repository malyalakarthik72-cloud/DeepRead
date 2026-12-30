import asyncio
from collections.abc import AsyncIterator
import re
from typing import Any

from openai import AsyncOpenAI, OpenAIError, RateLimitError

from app.config import settings

_RETRY_AFTER_RE = re.compile(r"try again in\s+([\d.]+)\s*(ms|s)", re.IGNORECASE)
MAX_RATE_LIMIT_RETRIES = 3
MAX_RETRY_WAIT_SECONDS = 35.0


def _parse_retry_delay(exc: Exception, attempt: int) -> float:
    match = _RETRY_AFTER_RE.search(str(exc))
    if match:
        value = float(match.group(1))
        unit = match.group(2).lower()
        seconds = value / 1000.0 if unit == "ms" else value
        return min(max(seconds + 0.5, 0.5), MAX_RETRY_WAIT_SECONDS)
    return min(2.0 * (2**attempt), MAX_RETRY_WAIT_SECONDS)


class LLMServiceError(RuntimeError):
    """Raised when the upstream LLM provider call fails or is misconfigured."""


class LLMService:
    """Async OpenAI-compatible LLM client (default: Groq)."""

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
        timeout: float = 60.0,
    ) -> None:
        self.api_key = settings.llm_api_key if api_key is None else api_key
        self.base_url = settings.llm_base_url if base_url is None else base_url
        self.model = settings.llm_model if model is None else model
        self.timeout = timeout
        self._client: AsyncOpenAI | None = None

    def _get_client(self) -> AsyncOpenAI:
        if not self.api_key:
            raise LLMServiceError("LLM_API_KEY is not configured.")
        if self._client is None:
            self._client = AsyncOpenAI(
                api_key=self.api_key,
                base_url=self.base_url,
                timeout=self.timeout,
            )
        return self._client

    def _build_kwargs(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float,
        max_tokens: int | None,
        stream: bool,
    ) -> dict[str, Any]:
        kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "stream": stream,
        }
        if max_tokens is not None:
            kwargs["max_tokens"] = max_tokens
        return kwargs

    async def complete(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.2,
        max_tokens: int | None = None,
    ) -> str:
        client = self._get_client()
        kwargs = self._build_kwargs(
            messages,
            temperature=temperature,
            max_tokens=max_tokens,
            stream=False,
        )
        response = None
        for attempt in range(MAX_RATE_LIMIT_RETRIES + 1):
            try:
                response = await client.chat.completions.create(**kwargs)
                break
            except RateLimitError as exc:
                if attempt >= MAX_RATE_LIMIT_RETRIES:
                    raise LLMServiceError(f"LLM completion failed: {exc}") from exc
                await asyncio.sleep(_parse_retry_delay(exc, attempt))
            except OpenAIError as exc:
                raise LLMServiceError(f"LLM completion failed: {exc}") from exc

        if response is None or not response.choices:
            return ""
        return (response.choices[0].message.content or "").strip()

    async def stream(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.2,
        max_tokens: int | None = None,
    ) -> AsyncIterator[str]:
        client = self._get_client()
        kwargs = self._build_kwargs(
            messages,
            temperature=temperature,
            max_tokens=max_tokens,
            stream=True,
        )
        response = None
        for attempt in range(MAX_RATE_LIMIT_RETRIES + 1):
            try:
                response = await client.chat.completions.create(**kwargs)
                break
            except RateLimitError as exc:
                if attempt >= MAX_RATE_LIMIT_RETRIES:
                    raise LLMServiceError(f"LLM streaming failed: {exc}") from exc
                await asyncio.sleep(_parse_retry_delay(exc, attempt))
            except OpenAIError as exc:
                raise LLMServiceError(f"LLM streaming failed: {exc}") from exc

        if response is None:
            return
        try:
            async for chunk in response:
                if not chunk.choices:
                    continue
                delta = chunk.choices[0].delta
                if delta and delta.content:
                    yield delta.content
        except OpenAIError as exc:
            raise LLMServiceError(f"LLM streaming failed: {exc}") from exc

    async def close(self) -> None:
        if self._client is not None:
            await self._client.close()
            self._client = None


llm_service = LLMService()
