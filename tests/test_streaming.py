"""Unit tests for ClarityAI Server-Sent Events."""

import asyncio
import json
from datetime import date
from uuid import uuid4

import pytest

from app.providers.llm import (
    LLMError,
    LLMRateLimitError,
    LLMResponseError,
    LLMTimeoutError,
)
from app.services.embeddings import EmbeddingError
from app.services.rag import (
    Citation,
    RAGAnswer,
    fallback_answer,
)
from app.services.streaming import (
    encode_event,
    error_event,
    split_answer,
    stream_answer,
)


def parse_event(event):
    """Decode a generated SSE message."""

    lines = event.strip().splitlines()

    return (
        lines[0].removeprefix("event: "),
        json.loads(lines[1].removeprefix("data: ")),
    )


def create_answer():
    """Create a validated answer with citation metadata."""

    citation = Citation(
        source_id=1,
        document_id=uuid4(),
        chunk_id=uuid4(),
        filename="employee-policy.pdf",
        page_number=1,
        chunk_index=0,
        excerpt="Employees receive 24 annual leaves.",
        version_number=3,
        effective_from=date(2026, 1, 1),
    )

    return RAGAnswer(
        answer=(
            "Employees receive 24 days of paid "
            "annual leave every year. [1]"
        ),
        citations=(citation,),
        has_answer=True,
    )


async def collect_events(generate):
    """Collect all emitted events."""

    return [
        event
        async for event in stream_answer(generate)
    ]


def test_event_format():
    event = encode_event(
        "status",
        {"stage": "processing"},
    )

    assert event.startswith("event: status\n")
    assert event.endswith("\n\n")

    name, data = parse_event(event)

    assert name == "status"
    assert data == {"stage": "processing"}


def test_unicode_preserved():
    content = "ClarityAI — नमस्कार 😊"

    event = encode_event(
        "delta",
        {"text": content},
    )

    _, data = parse_event(event)

    assert data["text"] == content


def test_newlines_preserved():
    content = "First paragraph.\n\nSecond paragraph."

    event = encode_event(
        "delta",
        {"text": content},
    )

    _, data = parse_event(event)

    assert data["text"] == content


def test_embedded_event_text_preserved():
    content = "Hello\n\nevent: done\ndata: example"

    event = encode_event(
        "delta",
        {"text": content},
    )

    assert event.count("\n\n") == 1

    _, data = parse_event(event)

    assert data["text"] == content


@pytest.mark.parametrize(
    "event_name",
    [
        "",
        "status\nerror",
        "delta\rdone",
    ],
)
def test_invalid_event_name(event_name):
    with pytest.raises(ValueError):
        encode_event(event_name, {})


def test_nonfinite_number_rejected():
    with pytest.raises(ValueError):
        encode_event(
            "delta",
            {"value": float("nan")},
        )


def test_short_answer():
    assert list(split_answer("Hello")) == ["Hello"]


def test_empty_answer():
    assert list(split_answer("")) == []


def test_exact_chunk_size():
    chunks = list(
        split_answer("abcdefgh", chunk_size=4)
    )

    assert chunks == ["abcd", "efgh"]


def test_answer_reconstruction():
    answer = (
        "Employees receive 24 annual leaves. [1]\n\n"
        "Applications are submitted through HR. [2]"
    )

    chunks = list(
        split_answer(answer, chunk_size=7)
    )

    assert "".join(chunks) == answer
    assert all(len(chunk) <= 7 for chunk in chunks)


def test_whitespace_preserved():
    answer = "First  sentence.\n\nSecond sentence. [1]"

    assert "".join(
        split_answer(answer, chunk_size=5)
    ) == answer


def test_unicode_chunk_reconstruction():
    answer = "ClarityAI — नमस्कार 😊 [1]"

    assert "".join(
        split_answer(answer, chunk_size=3)
    ) == answer


@pytest.mark.parametrize("size", [0, -1])
def test_invalid_chunk_size(size):
    with pytest.raises(ValueError):
        list(split_answer("Hello", chunk_size=size))


@pytest.mark.parametrize(
    ("exception_type", "expected_code"),
    [
        (LLMTimeoutError, "generation_timeout"),
        (LLMRateLimitError, "provider_busy"),
        (LLMResponseError, "invalid_provider_response"),
        (EmbeddingError, "embedding_failed"),
        (LLMError, "generation_unavailable"),
        (RuntimeError, "internal_error"),
    ],
)
def test_error_mapping(
    exception_type,
    expected_code,
):
    event = error_event(
        exception_type("Sensitive internal details")
    )

    name, data = parse_event(event)

    assert name == "error"
    assert data["code"] == expected_code
    assert "Sensitive internal details" not in event


@pytest.mark.anyio
async def test_successful_stream():
    answer = create_answer()

    async def generate():
        return answer

    events = await collect_events(generate)

    parsed = [parse_event(event) for event in events]

    names = [name for name, _ in parsed]

    assert names[0] == "status"
    assert names[-2] == "citations"
    assert names[-1] == "done"
    assert "delta" in names
    assert "error" not in names


@pytest.mark.anyio
async def test_stream_preserves_answer():
    answer = create_answer()

    async def generate():
        return answer

    events = await collect_events(generate)

    parsed = [parse_event(event) for event in events]

    reconstructed = "".join(
        data["text"]
        for name, data in parsed
        if name == "delta"
    )

    assert reconstructed == answer.answer


@pytest.mark.anyio
async def test_stream_citations():
    answer = create_answer()

    async def generate():
        return answer

    events = await collect_events(generate)

    name, data = parse_event(events[-2])

    assert name == "citations"

    citation = data["citations"][0]

    assert citation["source_id"] == 1
    assert citation["page_number"] == 1
    assert citation["version_number"] == 3

    assert citation["document_id"] == str(
        answer.citations[0].document_id
    )

    assert citation["effective_from"] == "2026-01-01"


@pytest.mark.anyio
async def test_stream_completion():
    async def generate():
        return create_answer()

    events = await collect_events(generate)

    name, data = parse_event(events[-1])

    assert name == "done"
    assert data["has_answer"] is True


@pytest.mark.anyio
async def test_fallback_stream():
    async def generate():
        return fallback_answer()

    events = await collect_events(generate)

    parsed = [parse_event(event) for event in events]

    answer = "".join(
        data["text"]
        for name, data in parsed
        if name == "delta"
    )

    assert answer == fallback_answer().answer

    assert parsed[-2] == (
        "citations",
        {"citations": []},
    )

    assert parsed[-1] == (
        "done",
        {"has_answer": False},
    )


@pytest.mark.anyio
async def test_stream_calls_generation_once():
    calls = []

    async def generate():
        calls.append(True)
        return create_answer()

    await collect_events(generate)

    assert len(calls) == 1


@pytest.mark.anyio
async def test_generation_failure():
    async def generate():
        raise LLMTimeoutError(
            "Sensitive timeout information."
        )

    events = await collect_events(generate)

    parsed = [parse_event(event) for event in events]

    assert len(parsed) == 2
    assert parsed[0][0] == "status"
    assert parsed[1][0] == "error"
    assert parsed[1][1]["code"] == "generation_timeout"

    assert "Sensitive timeout information" not in "".join(
        events
    )


@pytest.mark.anyio
async def test_unexpected_failure():
    async def generate():
        raise RuntimeError("Private database information.")

    events = await collect_events(generate)

    name, data = parse_event(events[-1])

    assert name == "error"
    assert data["code"] == "internal_error"

    assert "Private database information" not in "".join(
        events
    )


@pytest.mark.anyio
async def test_heartbeat():
    release = asyncio.Event()

    async def generate():
        await release.wait()
        return create_answer()

    stream = stream_answer(
        generate,
        heartbeat_seconds=0.01,
    )

    try:
        first = await anext(stream)

        assert parse_event(first)[0] == "status"

        heartbeat = await asyncio.wait_for(
            anext(stream),
            timeout=2,
        )

        assert heartbeat == ": keep-alive\n\n"

        release.set()

        remaining = [
            event async for event in stream
        ]

        assert parse_event(remaining[-1])[0] == "done"

    finally:
        release.set()
        await stream.aclose()


@pytest.mark.anyio
async def test_stream_cancellation():
    started = asyncio.Event()
    cancelled = asyncio.Event()

    async def generate():
        started.set()

        try:
            await asyncio.Event().wait()

        finally:
            cancelled.set()

    stream = stream_answer(
        generate,
        heartbeat_seconds=0.01,
    )

    await anext(stream)

    try:
        await asyncio.wait_for(
            anext(stream),
            timeout=2,
        )

        assert started.is_set()

    finally:
        await stream.aclose()

    assert cancelled.is_set()


@pytest.mark.anyio
async def test_invalid_heartbeat_interval():
    async def generate():
        return create_answer()

    stream = stream_answer(
        generate,
        heartbeat_seconds=0,
    )

    with pytest.raises(ValueError):
        await anext(stream)