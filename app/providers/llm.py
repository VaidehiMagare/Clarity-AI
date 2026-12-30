"""Asynchronous language model provider for ClarityAI."""

import asyncio
import math
import time
from functools import lru_cache
from typing import Protocol

import httpx

from app.core.config import LLMSettings


GROQ_CHAT_URL = (
    "https://api.groq.com/openai/v1/chat/completions"
)


class LLMError(Exception):
    """Base exception for language model failures."""


class LLMAuthenticationError(LLMError):
    """Raised when provider authentication fails."""


class LLMRateLimitError(LLMError):
    """Raised when the provider rate limit is reached."""

    retry_after: int | None = None


class LLMTimeoutError(LLMError):
    """Raised when an inference request times out."""


class LLMResponseError(LLMError):
    """Raised when the provider returns an invalid response."""


class LLMUnavailableError(LLMError):
    """Raised when the language model service is unavailable."""


class LLMProvider(Protocol):
    """Common interface for language model providers."""

    async def generate(
        self,
        system_prompt: str,
        user_prompt: str,
    ) -> str:
        """Generate a text response."""

        ...


class GroqProvider:
    """Generate responses through Groq's chat completions API."""

    def __init__(
        self,
        settings: LLMSettings | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:

        self.settings = settings or LLMSettings()

        # Allows HTTP requests to be simulated during testing.
        self._transport = transport
        self._resume_at = 0.0

    async def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        response_schema: dict | None = None,
    ) -> str:
        """Submit a prompt and return the generated answer."""

        remaining = self._resume_at - time.monotonic()
        if remaining > 0:
            busy = LLMRateLimitError("Language model rate limit reached.")
            busy.retry_after = math.ceil(remaining)
            raise busy

        headers = {
            "Authorization": (
                "Bearer "
                + self.settings.groq_api_key.get_secret_value()
            ),
            "Content-Type": "application/json",
        }

        payload = {
            "model": self.settings.groq_model,
            "temperature": 0.1,
            "messages": [
                {
                    "role": "system",
                    "content": system_prompt,
                },
                {
                    "role": "user",
                    "content": user_prompt,
                },
            ],
            "max_completion_tokens": (
                self.settings.groq_max_completion_tokens
            ),
            "stream": False,
        }

        if response_schema is not None and self.settings.groq_model in {
            "openai/gpt-oss-20b", "openai/gpt-oss-120b",
        }:
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": "clarity_response",
                    "strict": True,
                    "schema": response_schema,
                },
            }

        try:
            # Limit the overall duration of the inference request.
            async with asyncio.timeout(
                self.settings.groq_timeout_seconds
            ):
                async with httpx.AsyncClient(
                    timeout=self.settings.groq_timeout_seconds,
                    transport=self._transport,
                    follow_redirects=False,
                ) as client:

                    response = await client.post(
                        GROQ_CHAT_URL,
                        headers=headers,
                        json=payload,
                    )

        except (httpx.TimeoutException, TimeoutError):
            raise LLMTimeoutError(
                "The language model request timed out."
            ) from None

        except httpx.RequestError:
            raise LLMUnavailableError(
                "Unable to connect to the language model."
            ) from None

        # Handle provider errors without exposing raw responses.
        if response.status_code in (401, 403):
            raise LLMAuthenticationError(
                "Language model authentication failed."
            )

        if response.status_code == 429:
            busy = LLMRateLimitError("Language model rate limit reached.")
            try:
                delay = float(response.headers.get("Retry-After", "0"))
            except ValueError:
                delay = 0
            if math.isfinite(delay) and 0 < delay <= 86400:
                busy.retry_after = math.ceil(delay)
                self._resume_at = max(self._resume_at, time.monotonic() + delay)
            raise busy

        if response.status_code >= 500:
            raise LLMUnavailableError(
                "The language model service is unavailable."
            )

        if response.status_code != 200:
            raise LLMResponseError(
                "The language model rejected the request."
            )

        # Validate the provider's response structure.
        try:
            data = response.json()

            choice = data["choices"][0]

            content = choice["message"]["content"]

            finish_reason = choice.get("finish_reason")

        except (
            ValueError,
            KeyError,
            IndexError,
            TypeError,
            AttributeError,
        ):
            raise LLMResponseError(
                "Invalid language model response."
            ) from None

        # Reject incomplete or interrupted generations.
        if finish_reason != "stop":
            raise LLMResponseError(
                "The language model returned an incomplete answer."
            )

        if not isinstance(content, str) or not content.strip():
            raise LLMResponseError(
                "The language model returned an empty answer."
            )

        return content.strip()


@lru_cache(maxsize=1)
def get_llm_provider() -> LLMProvider:
    """Create and reuse the configured language model provider."""

    return GroqProvider()