"""Server-Sent Events for validated ClarityAI answers."""

import asyncio
import json
import logging
from collections.abc import (
    AsyncIterator,
    Awaitable,
    Callable,
    Iterator,
)
from contextlib import suppress

from app.providers.llm import (
    LLMError,
    LLMRateLimitError,
    LLMResponseError,
    LLMTimeoutError,
)
from app.schemas.chat import ChatResponse
from app.services.embeddings import EmbeddingError
from app.services.rag import RAGAnswer


logger = logging.getLogger(__name__)


# Maximum characters in each answer event.
STREAM_CHUNK_SIZE = 32

# Keep long-running HTTP connections active.
HEARTBEAT_SECONDS = 10.0


def encode_event(
    event: str,
    data: dict,
) -> str:
    """Serialize a structured Server-Sent Event."""

    if not event or "\n" in event or "\r" in event:
        raise ValueError("Invalid SSE event name.")

    payload = json.dumps(
        data,
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
    )

    return f"event: {event}\ndata: {payload}\n\n"


def split_answer(
    answer: str,
    chunk_size: int = STREAM_CHUNK_SIZE,
) -> Iterator[str]:
    """Split an answer without changing its original content."""

    if chunk_size <= 0:
        raise ValueError(
            "Chunk size must be greater than zero."
        )

    for position in range(0, len(answer), chunk_size):
        yield answer[position:position + chunk_size]


def error_event(error: Exception) -> str:
    """Convert internal exceptions into safe client messages."""

    if isinstance(error, LLMTimeoutError):
        code = "generation_timeout"
        message = "Answer generation timed out."

    elif isinstance(error, LLMRateLimitError):
        code = "provider_busy"
        message = "The AI service is busy. Try again later."
        if error.retry_after:
            message = f"The AI service is busy. Retry in {error.retry_after} seconds."

    elif isinstance(error, LLMResponseError):
        code = "invalid_provider_response"
        message = "Unable to generate a valid answer."

    elif isinstance(error, EmbeddingError):
        code = "embedding_failed"
        message = "Unable to process your question."

    elif isinstance(error, LLMError):
        code = "generation_unavailable"
        message = "The AI service is temporarily unavailable."

    else:
        code = "internal_error"
        message = "Unable to complete your request."

    return encode_event(
        "error",
        {
            "code": code,
            "message": message,
        },
    )


async def stream_answer(
    generate: Callable[[], Awaitable[RAGAnswer]],
    *,
    heartbeat_seconds: float = HEARTBEAT_SECONDS,
) -> AsyncIterator[str]:
    """Stream progress, validated answer text and citations."""

    if heartbeat_seconds <= 0:
        raise ValueError(
            "Heartbeat interval must be positive."
        )

    # Notify the frontend immediately.
    yield encode_event(
        "status",
        {"stage": "processing"},
    )

    async def run_generation() -> RAGAnswer:
        return await generate()

    task = asyncio.create_task(run_generation())

    try:
        # Keep the connection active while RAG is running.
        while not task.done():

            completed, _ = await asyncio.wait(
                {task},
                timeout=heartbeat_seconds,
            )

            if not completed:
                yield ": keep-alive\n\n"

        result = await task

        # Validate the entire response before releasing answer text.
        response = ChatResponse.model_validate(result)

        # Convert UUIDs and dates into JSON-safe values.
        citations = [
            citation.model_dump(mode="json")
            for citation in response.citations
        ]

        # Preserve the exact answer, including citation markers.
        for piece in split_answer(response.answer):

            yield encode_event(
                "delta",
                {"text": piece},
            )

            # Allow other asynchronous requests to run.
            await asyncio.sleep(0)

        yield encode_event(
            "citations",
            {"citations": citations},
        )

        yield encode_event(
            "done",
            {"has_answer": response.has_answer},
        )

    except asyncio.CancelledError:
        # Propagate cancellation when the client disconnects.
        raise

    except (EmbeddingError, LLMError) as exc:
        yield error_event(exc)

    except Exception as exc:
        # Avoid logging private questions and provider responses.
        logger.error(
            "Chat streaming failed with %s",
            type(exc).__name__,
        )

        yield error_event(exc)

    finally:
        # Stop unfinished work when streaming is interrupted.
        if not task.done():
            task.cancel()

        with suppress(asyncio.CancelledError, Exception):
            await task