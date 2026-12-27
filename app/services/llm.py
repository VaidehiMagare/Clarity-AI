"""Application-level language model generation service."""

from app.providers.llm import (
    GroqProvider,
    LLMProvider,
    LLMResponseError,
    get_llm_provider,
)


class LLMInputError(ValueError):
    """Raised when language model input is invalid."""


async def generate_answer(
    system_prompt: str,
    user_prompt: str,
    provider: LLMProvider | None = None,
    *,
    response_schema: dict | None = None,
) -> str:
    """Generate and validate a language model answer."""

    # Reject missing system instructions.
    if (
        not isinstance(system_prompt, str)
        or not system_prompt.strip()
    ):
        raise LLMInputError(
            "System prompt cannot be empty."
        )

    # Reject missing user content.
    if (
        not isinstance(user_prompt, str)
        or not user_prompt.strip()
    ):
        raise LLMInputError(
            "User prompt cannot be empty."
        )

    active_provider = (
        provider
        if provider is not None
        else get_llm_provider()
    )

    # Delegate model-specific communication to the provider.
    options = {}
    if response_schema is not None and isinstance(active_provider, GroqProvider):
        options["response_schema"] = response_schema
    answer = await active_provider.generate(
        system_prompt=system_prompt.strip(),
        user_prompt=user_prompt.strip(),
        **options,
    )

    # Validate responses from every supported provider.
    if not isinstance(answer, str) or not answer.strip():
        raise LLMResponseError(
            "The language model returned an invalid answer."
        )

    return answer.strip()