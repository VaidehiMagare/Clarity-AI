"""Integration tests for authenticated SSE document chat."""

import json
from uuid import uuid4

import pytest

from app.main import app
from app.providers.llm import (
    LLMError,
    LLMRateLimitError,
    LLMResponseError,
    LLMTimeoutError,
)
from app.services.rag import FALLBACK_ANSWER


# Support both package and standalone pytest imports.
if __package__:
    from . import test_chat as chat_support
else:
    import test_chat as chat_support


# Reuse existing chat fixtures and test data.
chat_providers = chat_support.chat_providers
chat_context = chat_support.chat_context
versioned_chat_context = chat_support.versioned_chat_context

create_authenticated_user = (
    chat_support.create_authenticated_user
)

QUESTION = chat_support.QUESTION
OLD_POLICY = chat_support.OLD_POLICY
NEW_POLICY = chat_support.NEW_POLICY


pytestmark = pytest.mark.anyio


def parse_stream(response):
    """Decode SSE events and ignore heartbeat comments."""

    events = []

    content = response.text.replace("\r\n", "\n")

    for block in content.split("\n\n"):

        if not block.strip() or block.startswith(":"):
            continue

        event_name = None
        data_lines = []

        for line in block.split("\n"):

            if line.startswith("event:"):
                event_name = line.removeprefix(
                    "event:"
                ).strip()

            elif line.startswith("data:"):
                data_lines.append(
                    line.removeprefix("data:").lstrip()
                )

        assert event_name is not None
        assert data_lines

        events.append(
            (
                event_name,
                json.loads("\n".join(data_lines)),
            )
        )

    return events


def reconstruct_answer(events):
    """Rebuild the complete answer from delta events."""

    return "".join(
        data["text"]
        for event, data in events
        if event == "delta"
    )


def get_citations(events):
    """Return the single citations event."""

    matches = [
        data["citations"]
        for event, data in events
        if event == "citations"
    ]

    assert len(matches) == 1

    return matches[0]


async def ask_stream(context, **overrides):
    """Submit an authenticated streaming request."""

    payload = {"query": QUESTION}
    payload.update(overrides)

    return await context["client"].post(
        "/chat/stream",
        headers=context["headers"],
        json=payload,
    )


async def test_successful_chat_stream(chat_context):
    response = await ask_stream(chat_context)

    assert response.status_code == 200

    events = parse_stream(response)

    assert events[0][0] == "status"
    assert events[-1][0] == "done"
    assert events[-1][1]["has_answer"] is True

    assert NEW_POLICY in reconstruct_answer(events)


async def test_stream_content_type(chat_context):
    response = await ask_stream(chat_context)

    assert response.status_code == 200

    assert response.headers["content-type"].startswith(
        "text/event-stream"
    )


async def test_stream_cache_control(chat_context):
    response = await ask_stream(chat_context)

    assert "no-store" in response.headers["cache-control"]
    assert "no-transform" in response.headers["cache-control"]
    assert response.headers["pragma"] == "no-cache"


async def test_stream_proxy_buffering_disabled(chat_context):
    response = await ask_stream(chat_context)

    assert response.headers["x-accel-buffering"] == "no"


async def test_stream_event_order(chat_context):
    response = await ask_stream(chat_context)

    events = parse_stream(response)

    names = [event for event, _ in events]

    assert names[0] == "status"
    assert names[-2] == "citations"
    assert names[-1] == "done"

    assert names[1:-2]
    assert all(
        name == "delta"
        for name in names[1:-2]
    )

    assert "error" not in names


async def test_stream_multiple_answer_chunks(chat_context):
    response = await ask_stream(chat_context)

    events = parse_stream(response)

    deltas = [
        data["text"]
        for event, data in events
        if event == "delta"
    ]

    assert len(deltas) >= 2
    assert all(deltas)


async def test_stream_answer_reconstruction(chat_context):
    response = await ask_stream(chat_context)

    events = parse_stream(response)

    answer = reconstruct_answer(events)

    assert answer == f"{NEW_POLICY} [1]"


async def test_stream_citation_metadata(chat_context):
    response = await ask_stream(chat_context)

    citations = get_citations(parse_stream(response))

    assert len(citations) == 1

    citation = citations[0]

    assert citation["source_id"] == 1

    assert citation["document_id"] == str(
        chat_context["document_id"]
    )

    assert citation["chunk_id"] == str(
        chat_context["chunk_id"]
    )

    assert citation["filename"] == "employee-policy.pdf"
    assert citation["page_number"] == 1
    assert citation["chunk_index"] == 0
    assert NEW_POLICY in citation["excerpt"]


async def test_stream_matches_regular_chat(chat_context):
    regular = await chat_context["client"].post(
        "/chat",
        headers=chat_context["headers"],
        json={"query": QUESTION},
    )

    streamed = await ask_stream(chat_context)

    assert regular.status_code == 200
    assert streamed.status_code == 200

    events = parse_stream(streamed)
    data = regular.json()

    assert reconstruct_answer(events) == data["answer"]
    assert get_citations(events) == data["citations"]

    assert events[-1][1]["has_answer"] == data["has_answer"]


async def test_stream_requires_authentication(
    registration_client,
    chat_providers,
):
    client, _ = registration_client
    embedding, llm = chat_providers

    response = await client.post(
        "/chat/stream",
        json={"query": QUESTION},
    )

    assert response.status_code == 401
    assert embedding.queries == []
    assert llm.calls == []


async def test_stream_invalid_token(
    registration_client,
    chat_providers,
):
    client, _ = registration_client

    response = await client.post(
        "/chat/stream",
        headers={
            "Authorization": "Bearer invalid-token"
        },
        json={"query": QUESTION},
    )

    assert response.status_code == 401


async def test_stream_cross_user_access_blocked(chat_context):
    client = chat_context["client"]

    _, other_headers = await create_authenticated_user(
        client
    )

    response = await client.post(
        "/chat/stream",
        headers=other_headers,
        json={
            "query": QUESTION,
            "document_ids": [
                str(chat_context["document_id"])
            ],
        },
    )

    assert response.status_code == 200

    events = parse_stream(response)

    assert reconstruct_answer(events) == FALLBACK_ANSWER
    assert get_citations(events) == []
    assert events[-1][1]["has_answer"] is False
    assert NEW_POLICY not in response.text
    assert chat_context["llm"].calls == []


async def test_stream_selected_document(chat_context):
    response = await ask_stream(
        chat_context,
        document_ids=[
            str(chat_context["document_id"])
        ],
    )

    events = parse_stream(response)

    assert events[-1][1]["has_answer"] is True
    assert NEW_POLICY in reconstruct_answer(events)


async def test_stream_nonexistent_document(chat_context):
    response = await ask_stream(
        chat_context,
        document_ids=[str(uuid4())],
    )

    events = parse_stream(response)

    assert reconstruct_answer(events) == FALLBACK_ANSWER
    assert get_citations(events) == []
    assert events[-1][1]["has_answer"] is False
    assert chat_context["llm"].calls == []


async def test_stream_unrelated_question(chat_context):
    chat_context["embedding"].position = 1

    response = await ask_stream(
        chat_context,
        query="How do I prepare chocolate cake?",
    )

    events = parse_stream(response)

    assert reconstruct_answer(events) == FALLBACK_ANSWER
    assert get_citations(events) == []
    assert events[-1][1]["has_answer"] is False
    assert chat_context["llm"].calls == []


async def test_stream_invalid_citation_rejected(chat_context):
    chat_context["llm"].answer = json.dumps(
        {
            "claims": [
                {
                    "text": "Unsupported answer.",
                    "source_ids": [999],
                }
            ]
        }
    )

    response = await ask_stream(chat_context)

    events = parse_stream(response)

    assert reconstruct_answer(events) == FALLBACK_ANSWER
    assert get_citations(events) == []
    assert "Unsupported answer" not in response.text


async def test_stream_invalid_llm_json(chat_context):
    chat_context["llm"].answer = "Invalid JSON answer"

    response = await ask_stream(chat_context)

    events = parse_stream(response)

    assert reconstruct_answer(events) == FALLBACK_ANSWER
    assert get_citations(events) == []
    assert "Invalid JSON answer" not in response.text


async def test_stream_embedding_failure(chat_context):
    chat_context["embedding"].fail = True

    response = await ask_stream(chat_context)

    assert response.status_code == 200

    events = parse_stream(response)

    assert events[-1][0] == "error"
    assert events[-1][1]["code"] == "embedding_failed"

    assert len(events) == 2
    assert chat_context["llm"].calls == []

    assert "Internal embedding failure" not in response.text


@pytest.mark.parametrize(
    ("error_type", "expected_code"),
    [
        (LLMTimeoutError, "generation_timeout"),
        (LLMRateLimitError, "provider_busy"),
        (LLMResponseError, "invalid_provider_response"),
        (LLMError, "generation_unavailable"),
    ],
)
async def test_stream_provider_failure(
    chat_context,
    error_type,
    expected_code,
):
    chat_context["llm"].error = error_type(
        "Private provider information."
    )

    response = await ask_stream(chat_context)

    assert response.status_code == 200

    events = parse_stream(response)

    names = [name for name, _ in events]

    assert names == ["status", "error"]
    assert events[-1][1]["code"] == expected_code

    assert "Private provider information" not in response.text


async def test_stream_current_policy(versioned_chat_context):
    context = versioned_chat_context

    response = await ask_stream(
        context,
        mode="CURRENT",
    )

    events = parse_stream(response)
    citations = get_citations(events)

    assert NEW_POLICY in reconstruct_answer(events)
    assert OLD_POLICY not in reconstruct_answer(events)

    assert citations[0]["version_number"] == 2

    assert citations[0]["document_id"] == str(
        context["new_id"]
    )

    prompt = context["llm"].calls[0]["user_prompt"]

    assert NEW_POLICY in prompt
    assert OLD_POLICY not in prompt


async def test_stream_historical_policy(
    versioned_chat_context,
):
    context = versioned_chat_context

    context["llm"].answer = json.dumps(
        {
            "claims": [
                {
                    "text": OLD_POLICY,
                    "source_ids": [1],
                }
            ]
        }
    )

    response = await ask_stream(
        context,
        mode="AS_OF",
        as_of="2024-06-01",
    )

    events = parse_stream(response)
    citations = get_citations(events)

    assert OLD_POLICY in reconstruct_answer(events)
    assert citations[0]["version_number"] == 1

    assert citations[0]["document_id"] == str(
        context["old_id"]
    )

    prompt = context["llm"].calls[0]["user_prompt"]

    assert OLD_POLICY in prompt
    assert NEW_POLICY not in prompt


async def test_stream_policy_comparison(
    versioned_chat_context,
):
    context = versioned_chat_context

    context["llm"].answer = json.dumps(
        {
            "claims": [
                {
                    "text": (
                        "Annual leave increased "
                        "from 20 to 24 days."
                    ),
                    "source_ids": [1, 2],
                }
            ]
        }
    )

    response = await ask_stream(
        context,
        mode="COMPARE",
        comparison_start="2024-01-01",
        comparison_end="2026-12-31",
        document_ids=[
            str(context["old_id"]),
            str(context["new_id"]),
        ],
    )

    events = parse_stream(response)

    citations = get_citations(events)

    assert events[-1][1]["has_answer"] is True

    assert len(citations) == 2

    assert {
        citation["document_id"]
        for citation in citations
    } == {
        str(context["old_id"]),
        str(context["new_id"]),
    }

    assert "20 to 24" in reconstruct_answer(events)


async def test_stream_before_original_policy(
    versioned_chat_context,
):
    context = versioned_chat_context

    response = await ask_stream(
        context,
        mode="AS_OF",
        as_of="2020-01-01",
    )

    events = parse_stream(response)

    assert reconstruct_answer(events) == FALLBACK_ANSWER
    assert get_citations(events) == []
    assert context["llm"].calls == []


async def test_stream_embedding_generated_once(chat_context):
    await ask_stream(chat_context)

    assert chat_context["embedding"].queries == [QUESTION]


async def test_stream_llm_called_once(chat_context):
    await ask_stream(chat_context)

    assert len(chat_context["llm"].calls) == 1


async def test_stream_excludes_internal_fields(chat_context):
    response = await ask_stream(chat_context)

    citations = get_citations(parse_stream(response))

    for citation in citations:
        assert "embedding" not in citation
        assert "storage_filename" not in citation
        assert "password_hash" not in citation
        assert "user_id" not in citation


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"query": ""},
        {"query": "    "},
        {"query": "a" * 1001},
        {"query": None},
        {"query": QUESTION, "document_ids": []},
        {
            "query": QUESTION,
            "document_ids": ["invalid-uuid"],
        },
        {"query": QUESTION, "mode": "INVALID"},
        {"query": QUESTION, "mode": "AS_OF"},
        {
            "query": QUESTION,
            "mode": "CURRENT",
            "as_of": "2024-01-01",
        },
        {
            "query": QUESTION,
            "mode": "COMPARE",
            "comparison_start": "2026-01-01",
            "comparison_end": "2024-01-01",
        },
        {
            "query": QUESTION,
            "user_id": str(uuid4()),
        },
    ],
)
async def test_invalid_stream_requests(
    chat_context,
    payload,
):
    response = await chat_context["client"].post(
        "/chat/stream",
        headers=chat_context["headers"],
        json=payload,
    )

    assert response.status_code == 422
    assert chat_context["llm"].calls == []
    assert chat_context["embedding"].queries == []


async def test_stream_openapi_security():
    schema = app.openapi()

    operation = schema["paths"]["/chat/stream"]["post"]

    assert {"HTTPBearer": []} in operation["security"]


async def test_stream_openapi_response_type():
    schema = app.openapi()

    operation = schema["paths"]["/chat/stream"]["post"]

    assert "text/event-stream" in (
        operation["responses"]["200"]["content"]
    )