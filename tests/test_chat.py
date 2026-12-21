"""Integration tests for authenticated document question answering."""

import json
import secrets
from uuid import UUID, uuid4

import pytest
from sqlalchemy import insert, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.rls import set_current_user_id
from app.main import app
from app.models import (
    Document,
    DocumentChunk,
    DocumentStatus,
)
from app.models.document_chunk import EMBEDDING_DIMENSION
from app.providers.embeddings import get_embedding_provider
from app.providers.llm import (
    LLMError,
    LLMRateLimitError,
    LLMResponseError,
    LLMTimeoutError,
    get_llm_provider,
)
from app.services.embeddings import EmbeddingError
from app.services.rag import FALLBACK_ANSWER


pytestmark = pytest.mark.anyio


QUESTION = "How many annual leaves are available?"

OLD_POLICY = "Employees receive 20 annual leaves."

NEW_POLICY = "Employees receive 24 annual leaves."

PRIVATE_POLICY = "Private company benefit is 99 annual leaves."


def create_vector(position=0):
    """Create a deterministic test embedding."""

    vector = [0.0] * EMBEDDING_DIMENSION
    vector[position] = 1.0

    return vector


class FakeEmbeddingProvider:
    """Provide predictable query embeddings."""

    def __init__(self):
        self.queries = []
        self.fail = False
        self.position = 0

    async def embed_query(self, query):
        self.queries.append(query)

        if self.fail:
            raise EmbeddingError(
                "Internal embedding failure."
            )

        return create_vector(self.position)

    async def embed_documents(self, texts):
        raise AssertionError(
            "Chat must not generate document embeddings."
        )


class FakeLLMProvider:
    """Simulate grounded answer generation without API calls."""

    def __init__(self):
        self.calls = []
        self.error = None

        self.answer = json.dumps(
            {
                "claims": [
                    {
                        "text": NEW_POLICY,
                        "source_ids": [1],
                    }
                ]
            }
        )

    async def generate(
        self,
        system_prompt,
        user_prompt,
    ):
        self.calls.append(
            {
                "system_prompt": system_prompt,
                "user_prompt": user_prompt,
            }
        )

        if self.error is not None:
            raise self.error

        return self.answer


@pytest.fixture
def chat_providers(monkeypatch):
    """Override external AI providers during testing."""

    embedding = FakeEmbeddingProvider()
    llm = FakeLLMProvider()

    monkeypatch.setitem(
        app.dependency_overrides,
        get_embedding_provider,
        lambda: embedding,
    )

    monkeypatch.setitem(
        app.dependency_overrides,
        get_llm_provider,
        lambda: llm,
    )

    return embedding, llm


async def create_authenticated_user(client):
    """Create an isolated account and obtain a JWT."""

    email = f"chat-{uuid4().hex}@example.com"
    password = secrets.token_urlsafe(24)

    registration = await client.post(
        "/auth/register",
        json={
            "full_name": "Chat Test User",
            "email": email,
            "password": password,
        },
    )

    assert registration.status_code == 201

    user_id = UUID(registration.json()["id"])

    login = await client.post(
        "/auth/login",
        json={
            "email": email,
            "password": password,
        },
    )

    assert login.status_code == 200

    headers = {
        "Authorization": (
            f"Bearer {login.json()['access_token']}"
        )
    }

    return user_id, headers


async def create_chat_document(
    db,
    user_id,
    filename,
    content,
    vector=None,
):
    """Insert a processed document and searchable chunk."""

    await set_current_user_id(db, user_id)

    document_id = uuid4()
    chunk_id = uuid4()

    await db.execute(
        insert(Document).values(
            id=document_id,
            user_id=user_id,
            original_filename=filename,
            storage_filename=f"{document_id}.pdf",
            file_size=1024,
        )
    )

    await db.execute(
        update(Document)
        .where(Document.id == document_id)
        .values(
            status=DocumentStatus.PROCESSED,
            page_count=1,
            chunk_count=1,
        )
    )

    await db.execute(
        insert(DocumentChunk).values(
            id=chunk_id,
            document_id=document_id,
            user_id=user_id,
            chunk_index=0,
            page_number=1,
            content=content,
            word_count=len(content.split()),
            embedding=(
                vector
                if vector is not None
                else create_vector()
            ),
        )
    )

    return document_id, chunk_id


async def register_version(
    client,
    headers,
    document_id,
    update_type,
    effective_from,
    previous_document_id=None,
):
    """Register version metadata through the actual API."""

    payload = {
        "update_type": update_type,
        "effective_from": effective_from,
    }

    if previous_document_id is not None:
        payload["previous_document_id"] = str(
            previous_document_id
        )

    response = await client.post(
        f"/documents/{document_id}/version",
        headers=headers,
        json=payload,
    )

    assert response.status_code in (200, 201), response.text


@pytest.fixture
async def chat_context(
    registration_client,
    chat_providers,
):
    """Prepare an authenticated user and searchable document."""

    client, connection = registration_client
    embedding, llm = chat_providers

    user_id, headers = await create_authenticated_user(
        client
    )

    async with AsyncSession(
        bind=connection,
        expire_on_commit=False,
        join_transaction_mode="create_savepoint",
    ) as db:

        document_id, chunk_id = await create_chat_document(
            db,
            user_id,
            "employee-policy.pdf",
            NEW_POLICY,
        )

        await db.commit()

    return {
        "client": client,
        "connection": connection,
        "user_id": user_id,
        "headers": headers,
        "document_id": document_id,
        "chunk_id": chunk_id,
        "embedding": embedding,
        "llm": llm,
    }


@pytest.fixture
async def versioned_chat_context(
    registration_client,
    chat_providers,
):
    """Create an original policy and its replacement."""

    client, connection = registration_client
    embedding, llm = chat_providers

    user_id, headers = await create_authenticated_user(
        client
    )

    async with AsyncSession(
        bind=connection,
        expire_on_commit=False,
        join_transaction_mode="create_savepoint",
    ) as db:

        old_id, _ = await create_chat_document(
            db,
            user_id,
            "leave-policy-2024.pdf",
            OLD_POLICY,
        )

        # Give the newer policy a lower similarity score.
        # Version resolution must still select it for CURRENT.
        newer_vector = create_vector()
        newer_vector[0] = 0.8
        newer_vector[1] = 0.6

        new_id, _ = await create_chat_document(
            db,
            user_id,
            "leave-policy-2026.pdf",
            NEW_POLICY,
            vector=newer_vector,
        )

        await db.commit()

    await register_version(
        client,
        headers,
        old_id,
        "ORIGINAL",
        "2024-01-01",
    )

    await register_version(
        client,
        headers,
        new_id,
        "REPLACEMENT",
        "2026-01-01",
        previous_document_id=old_id,
    )

    return {
        "client": client,
        "headers": headers,
        "old_id": old_id,
        "new_id": new_id,
        "embedding": embedding,
        "llm": llm,
    }


async def ask(context, **overrides):
    """Submit an authenticated chat request."""

    payload = {"query": QUESTION}
    payload.update(overrides)

    return await context["client"].post(
        "/chat",
        headers=context["headers"],
        json=payload,
    )


async def test_successful_chat(chat_context):
    response = await ask(chat_context)

    assert response.status_code == 200

    data = response.json()

    assert data["has_answer"] is True
    assert NEW_POLICY in data["answer"]
    assert "[1]" in data["answer"]
    assert len(data["citations"]) == 1


async def test_chat_requires_authentication(
    registration_client,
    chat_providers,
):
    client, _ = registration_client
    embedding, llm = chat_providers

    response = await client.post(
        "/chat",
        json={"query": QUESTION},
    )

    assert response.status_code == 401
    assert embedding.queries == []
    assert llm.calls == []


async def test_invalid_chat_token(
    registration_client,
    chat_providers,
):
    client, _ = registration_client

    response = await client.post(
        "/chat",
        headers={"Authorization": "Bearer invalid-token"},
        json={"query": QUESTION},
    )

    assert response.status_code == 401


async def test_chat_citation_metadata(chat_context):
    response = await ask(chat_context)

    assert response.status_code == 200

    citation = response.json()["citations"][0]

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


async def test_chat_selected_document(chat_context):
    response = await ask(
        chat_context,
        document_ids=[str(chat_context["document_id"])],
    )

    assert response.status_code == 200
    assert response.json()["has_answer"] is True


async def test_duplicate_document_selection(chat_context):
    document_id = str(chat_context["document_id"])

    response = await ask(
        chat_context,
        document_ids=[document_id, document_id],
    )

    assert response.status_code == 200
    assert len(response.json()["citations"]) == 1


async def test_nonexistent_document_chat(chat_context):
    response = await ask(
        chat_context,
        document_ids=[str(uuid4())],
    )

    assert response.status_code == 200

    data = response.json()

    assert data["has_answer"] is False
    assert data["citations"] == []
    assert data["answer"] == FALLBACK_ANSWER
    assert chat_context["llm"].calls == []


async def test_chat_without_documents(
    registration_client,
    chat_providers,
):
    client, _ = registration_client
    embedding, llm = chat_providers

    _, headers = await create_authenticated_user(client)

    response = await client.post(
        "/chat",
        headers=headers,
        json={"query": QUESTION},
    )

    assert response.status_code == 200
    assert response.json()["has_answer"] is False
    assert response.json()["citations"] == []
    assert embedding.queries == []
    assert llm.calls == []


async def test_cross_user_chat_blocked(chat_context):
    client = chat_context["client"]

    _, second_headers = await create_authenticated_user(
        client
    )

    response = await client.post(
        "/chat",
        headers=second_headers,
        json={
            "query": QUESTION,
            "document_ids": [
                str(chat_context["document_id"])
            ],
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["has_answer"] is False
    assert data["citations"] == []
    assert NEW_POLICY not in response.text
    assert chat_context["llm"].calls == []


async def test_other_user_content_excluded(chat_context):
    client = chat_context["client"]

    second_user, _ = await create_authenticated_user(
        client
    )

    async with AsyncSession(
        bind=chat_context["connection"],
        expire_on_commit=False,
        join_transaction_mode="create_savepoint",
    ) as db:

        await create_chat_document(
            db,
            second_user,
            "private-policy.pdf",
            PRIVATE_POLICY,
        )

        await db.commit()

    response = await ask(chat_context)

    assert response.status_code == 200

    prompt = chat_context["llm"].calls[0]["user_prompt"]

    assert NEW_POLICY in prompt
    assert PRIVATE_POLICY not in prompt
    assert PRIVATE_POLICY not in response.text


async def test_unrelated_question_fallback(chat_context):
    # Orthogonal vectors produce zero cosine similarity.
    chat_context["embedding"].position = 1

    response = await ask(
        chat_context,
        query="How do I prepare a chocolate cake?",
    )

    assert response.status_code == 200

    data = response.json()

    assert data["has_answer"] is False
    assert data["answer"] == FALLBACK_ANSWER
    assert data["citations"] == []
    assert chat_context["llm"].calls == []


async def test_query_embedding_generated_once(chat_context):
    response = await ask(chat_context)

    assert response.status_code == 200
    assert chat_context["embedding"].queries == [QUESTION]


async def test_llm_called_once(chat_context):
    response = await ask(chat_context)

    assert response.status_code == 200
    assert len(chat_context["llm"].calls) == 1


async def test_prompt_contains_retrieved_content(chat_context):
    response = await ask(chat_context)

    assert response.status_code == 200

    prompt = chat_context["llm"].calls[0]["user_prompt"]

    assert QUESTION in prompt
    assert NEW_POLICY in prompt


async def test_chat_whitespace_normalization(chat_context):
    response = await ask(
        chat_context,
        query=f"   {QUESTION}   ",
    )

    assert response.status_code == 200
    assert chat_context["embedding"].queries == [QUESTION]


async def test_empty_llm_claims(chat_context):
    chat_context["llm"].answer = '{"claims": []}'

    response = await ask(chat_context)

    assert response.status_code == 200
    assert response.json()["has_answer"] is False
    assert response.json()["citations"] == []


async def test_invalid_llm_citation_rejected(chat_context):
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

    response = await ask(chat_context)

    assert response.status_code == 200
    assert response.json()["has_answer"] is False
    assert response.json()["citations"] == []
    assert "Unsupported answer" not in response.text


async def test_invalid_llm_json_rejected(chat_context):
    chat_context["llm"].answer = "Invalid JSON output"

    response = await ask(chat_context)

    assert response.status_code == 200
    assert response.json()["has_answer"] is False
    assert response.json()["citations"] == []


async def test_chat_embedding_failure(chat_context):
    chat_context["embedding"].fail = True

    response = await ask(chat_context)

    assert response.status_code == 503
    assert "Internal embedding failure" not in response.text
    assert chat_context["llm"].calls == []


@pytest.mark.parametrize(
    ("error_type", "expected_status"),
    [
        (LLMTimeoutError, 504),
        (LLMRateLimitError, 503),
        (LLMResponseError, 502),
        (LLMError, 503),
    ],
)
async def test_chat_provider_failure(
    chat_context,
    error_type,
    expected_status,
):
    chat_context["llm"].error = error_type(
        "Sensitive internal provider error."
    )

    response = await ask(chat_context)

    assert response.status_code == expected_status
    assert "Sensitive internal provider error" not in response.text


async def test_chat_response_not_cached(chat_context):
    response = await ask(chat_context)

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["pragma"] == "no-cache"


async def test_chat_excludes_internal_fields(chat_context):
    response = await ask(chat_context)

    assert response.status_code == 200

    data = response.json()

    assert set(data) == {
        "answer",
        "has_answer",
        "citations",
    }

    for citation in data["citations"]:
        assert "embedding" not in citation
        assert "storage_filename" not in citation
        assert "user_id" not in citation
        assert "password_hash" not in citation


async def test_current_policy_uses_replacement(
    versioned_chat_context,
):
    context = versioned_chat_context

    response = await ask(context, mode="CURRENT")

    assert response.status_code == 200

    data = response.json()
    prompt = context["llm"].calls[0]["user_prompt"]

    # The old policy has a higher similarity score.
    # It must still be excluded from the current answer.
    assert NEW_POLICY in prompt
    assert OLD_POLICY not in prompt

    assert data["has_answer"] is True
    assert NEW_POLICY in data["answer"]

    citation = data["citations"][0]

    assert citation["document_id"] == str(
        context["new_id"]
    )
    assert citation["version_number"] == 2
    assert citation["effective_from"] == "2026-01-01"


async def test_historical_policy_uses_original(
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

    response = await ask(
        context,
        mode="AS_OF",
        as_of="2024-06-01",
    )

    assert response.status_code == 200

    data = response.json()
    prompt = context["llm"].calls[0]["user_prompt"]

    assert OLD_POLICY in prompt
    assert NEW_POLICY not in prompt

    assert OLD_POLICY in data["answer"]
    assert data["citations"][0]["version_number"] == 1

    assert data["citations"][0]["document_id"] == str(
        context["old_id"]
    )


async def test_compare_policy_versions(
    versioned_chat_context,
):
    context = versioned_chat_context

    context["llm"].answer = json.dumps(
        {
            "claims": [
                {
                    "text": (
                        "Annual leave increased "
                        "from 20 days to 24 days."
                    ),
                    "source_ids": [1, 2],
                }
            ]
        }
    )

    response = await ask(
        context,
        query="What changed in the annual leave policy?",
        mode="COMPARE",
        comparison_start="2024-01-01",
        comparison_end="2026-12-31",
        document_ids=[
            str(context["old_id"]),
            str(context["new_id"]),
        ],
    )

    assert response.status_code == 200

    data = response.json()
    prompt = context["llm"].calls[0]["user_prompt"]

    assert OLD_POLICY in prompt
    assert NEW_POLICY in prompt

    assert data["has_answer"] is True
    assert len(data["citations"]) == 2

    cited_documents = {
        citation["document_id"]
        for citation in data["citations"]
    }

    assert cited_documents == {
        str(context["old_id"]),
        str(context["new_id"]),
    }


async def test_before_original_policy_date(
    versioned_chat_context,
):
    context = versioned_chat_context

    response = await ask(
        context,
        mode="AS_OF",
        as_of="2020-01-01",
    )

    assert response.status_code == 200
    assert response.json()["has_answer"] is False
    assert response.json()["citations"] == []
    assert context["llm"].calls == []


async def test_old_policy_selection_does_not_override_current(
    versioned_chat_context,
):
    context = versioned_chat_context

    response = await ask(
        context,
        mode="CURRENT",
        document_ids=[str(context["old_id"])],
    )

    assert response.status_code == 200
    assert response.json()["has_answer"] is False
    assert context["llm"].calls == []


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"query": ""},
        {"query": "     "},
        {"query": "a" * 1001},
        {"query": None},
        {"query": 123},
        {"query": QUESTION, "document_ids": []},
        {"query": QUESTION, "document_ids": ["invalid"]},
        {
            "query": QUESTION,
            "document_ids": [
                str(uuid4()) for _ in range(21)
            ],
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
            "mode": "COMPARE",
            "as_of": "2024-01-01",
        },
        {
            "query": QUESTION,
            "user_id": str(uuid4()),
        },
        {
            "query": QUESTION,
            "unexpected_field": True,
        },
    ],
)
async def test_invalid_chat_requests(
    chat_context,
    payload,
):
    response = await chat_context["client"].post(
        "/chat",
        headers=chat_context["headers"],
        json=payload,
    )

    assert response.status_code == 422
    assert chat_context["llm"].calls == []
    assert chat_context["embedding"].queries == []


async def test_chat_openapi_security():
    schema = app.openapi()

    operation = schema["paths"]["/chat"]["post"]

    assert {"HTTPBearer": []} in operation["security"]