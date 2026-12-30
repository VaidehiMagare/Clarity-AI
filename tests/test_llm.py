"""Automated tests for the asynchronous LLM provider and service."""

import json

import httpx
import pytest
from pydantic import ValidationError

from app.core.config import LLMSettings
from app.providers.llm import (
    GROQ_CHAT_URL,
    GroqProvider,
    LLMAuthenticationError,
    LLMRateLimitError,
    LLMResponseError,
    LLMTimeoutError,
    LLMUnavailableError,
)
from app.services.llm import (
    LLMInputError,
    generate_answer,
)


pytestmark = pytest.mark.anyio


def create_settings(**overrides):
    """Create isolated settings with dummy credentials."""

    values = {
        "groq_api_key": "test-only-dummy-key",
        "groq_model": "openai/gpt-oss-20b",
        "groq_timeout_seconds": 10,
        "groq_max_completion_tokens": 512,
    }

    values.update(overrides)

    return LLMSettings(
        _env_file=None,
        **values,
    )


def create_provider(handler):
    """Create a provider with simulated HTTP transport."""

    return GroqProvider(
        settings=create_settings(),
        transport=httpx.MockTransport(handler),
    )


def successful_response(
    content="Employees receive 20 days of leave.",
    finish_reason="stop",
):
    """Simulate a successful Groq chat completion."""

    return httpx.Response(
        200,
        json={
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": content,
                    },
                    "finish_reason": finish_reason,
                }
            ]
        },
    )


class FakeLLMProvider:
    """Simple provider for testing application-level behaviour."""

    def __init__(self, answer="Test answer"):
        self.answer = answer
        self.calls = []

    async def generate(
        self,
        system_prompt,
        user_prompt,
    ):
        self.calls.append(
            (system_prompt, user_prompt)
        )

        return self.answer


async def test_successful_generation():
    provider = create_provider(
        lambda request: successful_response()
    )

    answer = await provider.generate(
        "Use the supplied context.",
        "What is the leave policy?",
    )

    assert answer == "Employees receive 20 days of leave."


async def test_correct_endpoint():
    def handler(request):
        assert str(request.url) == GROQ_CHAT_URL
        assert request.method == "POST"

        return successful_response()

    provider = create_provider(handler)

    await provider.generate("System", "Question")


async def test_authorization_header():
    def handler(request):
        assert request.headers["Authorization"] == (
            "Bearer test-only-dummy-key"
        )

        return successful_response()

    provider = create_provider(handler)

    await provider.generate("System", "Question")


async def test_request_payload():
    def handler(request):
        payload = json.loads(request.content)

        assert payload["model"] == "openai/gpt-oss-20b"
        assert payload["temperature"] == 0.1
        assert payload["max_completion_tokens"] == 512
        assert payload["stream"] is False

        assert payload["messages"] == [
            {
                "role": "system",
                "content": "System instructions",
            },
            {
                "role": "user",
                "content": "User question",
            },
        ]

        return successful_response()

    provider = create_provider(handler)

    await provider.generate(
        "System instructions",
        "User question",
    )


@pytest.mark.parametrize("status_code", [401, 403])
async def test_authentication_failure(status_code):
    provider = create_provider(
        lambda request: httpx.Response(status_code)
    )

    with pytest.raises(LLMAuthenticationError):
        await provider.generate("System", "Question")


async def test_rate_limit_failure():
    provider = create_provider(
        lambda request: httpx.Response(429)
    )

    with pytest.raises(LLMRateLimitError):
        await provider.generate("System", "Question")


@pytest.mark.parametrize("status_code", [500, 502, 503])
async def test_provider_unavailable(status_code):
    provider = create_provider(
        lambda request: httpx.Response(status_code)
    )

    with pytest.raises(LLMUnavailableError):
        await provider.generate("System", "Question")


async def test_invalid_request():
    provider = create_provider(
        lambda request: httpx.Response(400)
    )

    with pytest.raises(LLMResponseError):
        await provider.generate("System", "Question")


async def test_timeout():
    def handler(request):
        raise httpx.ReadTimeout(
            "Simulated timeout",
            request=request,
        )

    provider = create_provider(handler)

    with pytest.raises(LLMTimeoutError):
        await provider.generate("System", "Question")


async def test_connection_failure():
    def handler(request):
        raise httpx.ConnectError(
            "Simulated connection failure",
            request=request,
        )

    provider = create_provider(handler)

    with pytest.raises(LLMUnavailableError):
        await provider.generate("System", "Question")


async def test_invalid_json():
    provider = create_provider(
        lambda request: httpx.Response(
            200,
            content=b"invalid-json",
        )
    )

    with pytest.raises(LLMResponseError):
        await provider.generate("System", "Question")


async def test_missing_choices():
    provider = create_provider(
        lambda request: httpx.Response(
            200,
            json={},
        )
    )

    with pytest.raises(LLMResponseError):
        await provider.generate("System", "Question")


async def test_empty_choices():
    provider = create_provider(
        lambda request: httpx.Response(
            200,
            json={"choices": []},
        )
    )

    with pytest.raises(LLMResponseError):
        await provider.generate("System", "Question")


@pytest.mark.parametrize("content", ["", "   ", None])
async def test_empty_provider_answer(content):
    provider = create_provider(
        lambda request: successful_response(
            content=content
        )
    )

    with pytest.raises(LLMResponseError):
        await provider.generate("System", "Question")


async def test_incomplete_generation():
    provider = create_provider(
        lambda request: successful_response(
            finish_reason="length"
        )
    )

    with pytest.raises(LLMResponseError):
        await provider.generate("System", "Question")


async def test_provider_error_details_hidden():
    provider = create_provider(
        lambda request: httpx.Response(
            401,
            json={
                "error": "confidential-provider-error"
            },
        )
    )

    with pytest.raises(LLMAuthenticationError) as exc:
        await provider.generate("System", "Question")

    assert "confidential-provider-error" not in str(exc.value)


async def test_service_success():
    provider = FakeLLMProvider(
        "A valid answer."
    )

    answer = await generate_answer(
        "System",
        "Question",
        provider=provider,
    )

    assert answer == "A valid answer."


async def test_service_normalizes_whitespace():
    provider = FakeLLMProvider(
        "   Valid response.   "
    )

    answer = await generate_answer(
        "   System   ",
        "   Question   ",
        provider=provider,
    )

    assert answer == "Valid response."

    assert provider.calls == [
        ("System", "Question")
    ]


async def test_blank_system_prompt():
    provider = FakeLLMProvider()

    with pytest.raises(LLMInputError):
        await generate_answer(
            "   ",
            "Question",
            provider=provider,
        )

    assert provider.calls == []


async def test_blank_user_prompt():
    provider = FakeLLMProvider()

    with pytest.raises(LLMInputError):
        await generate_answer(
            "System",
            "",
            provider=provider,
        )

    assert provider.calls == []


async def test_service_rejects_empty_answer():
    provider = FakeLLMProvider("   ")

    with pytest.raises(LLMResponseError):
        await generate_answer(
            "System",
            "Question",
            provider=provider,
        )


async def test_api_key_masked():
    settings = create_settings()

    assert "test-only-dummy-key" not in repr(settings)


@pytest.mark.parametrize(
    "overrides",
    [
        {"groq_api_key": ""},
        {"groq_api_key": "   "},
        {"groq_model": "   "},
        {"groq_timeout_seconds": 0},
        {"groq_max_completion_tokens": 0},
    ],
)
async def test_invalid_settings(overrides):
    with pytest.raises(ValidationError):
        create_settings(**overrides)