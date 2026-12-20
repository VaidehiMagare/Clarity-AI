"""Integration tests for authenticated semantic search."""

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
from app.services.embeddings import EmbeddingError


pytestmark = pytest.mark.anyio


def create_vector(position=0):
    """Generate a predictable embedding for testing."""

    vector = [0.0] * EMBEDDING_DIMENSION
    vector[position] = 1.0

    return vector


class FakeEmbeddingProvider:
    """Generate deterministic search embeddings."""

    def __init__(self):
        self.queries = []
        self.fail = False

    async def embed_query(self, query):
        self.queries.append(query)

        if self.fail:
            raise EmbeddingError(
                "Simulated embedding failure."
            )

        return create_vector(0)

    async def embed_documents(self, texts):
        raise AssertionError(
            "Search must only generate query embeddings."
        )


@pytest.fixture
def search_provider(monkeypatch):
    """Replace the actual embedding provider during API tests."""

    provider = FakeEmbeddingProvider()

    monkeypatch.setitem(
        app.dependency_overrides,
        get_embedding_provider,
        lambda: provider,
    )

    return provider


async def create_authenticated_user(client):
    """Register and authenticate an isolated test account."""

    email = f"search-{uuid4().hex}@example.com"
    password = secrets.token_urlsafe(24)

    registration = await client.post(
        "/auth/register",
        json={
            "full_name": "Search Test User",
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


async def create_document_with_chunk(
    db,
    user_id,
    filename,
    content,
    vector,
    document_status=DocumentStatus.PROCESSED,
):
    """Create searchable document data inside a test transaction."""

    await set_current_user_id(
        db,
        user_id,
    )

    document_id = uuid4()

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
            status=document_status,
            page_count=1,
            chunk_count=1,
        )
    )

    await db.execute(
        insert(DocumentChunk).values(
            id=uuid4(),
            document_id=document_id,
            user_id=user_id,
            chunk_index=0,
            page_number=1,
            content=content,
            word_count=len(content.split()),
            embedding=vector,
        )
    )

    return document_id


@pytest.fixture
async def search_context(
    registration_client,
    search_provider,
):
    """Prepare two users and isolated searchable documents."""

    client, connection = registration_client

    user_a, headers_a = await create_authenticated_user(
        client
    )

    user_b, headers_b = await create_authenticated_user(
        client
    )

    async with AsyncSession(
        bind=connection,
        expire_on_commit=False,
        join_transaction_mode="create_savepoint",
    ) as db:

        leave = await create_document_with_chunk(
            db,
            user_a,
            "leave-policy.pdf",
            "Employees receive twenty days of annual leave.",
            create_vector(0),
        )

        salary = await create_document_with_chunk(
            db,
            user_a,
            "salary-policy.pdf",
            "Salary is credited every month.",
            create_vector(1),
        )

        private = await create_document_with_chunk(
            db,
            user_b,
            "private-policy.pdf",
            "Confidential information belonging to another user.",
            create_vector(0),
        )

        pending = await create_document_with_chunk(
            db,
            user_a,
            "pending-policy.pdf",
            "This document is still being processed.",
            create_vector(0),
            document_status=DocumentStatus.PENDING,
        )

        # Release the savepoint into the isolated test transaction.
        await db.commit()

    return {
        "client": client,
        "headers_a": headers_a,
        "headers_b": headers_b,
        "user_a": user_a,
        "user_b": user_b,
        "leave": str(leave),
        "salary": str(salary),
        "private": str(private),
        "pending": str(pending),
        "provider": search_provider,
    }


async def perform_search(context, **kwargs):
    """Submit a search request using the first user's credentials."""

    payload = {
        "query": "What is the leave policy?",
        **kwargs,
    }

    return await context["client"].post(
        "/search",
        headers=context["headers_a"],
        json=payload,
    )


async def test_successful_search(search_context):
    response = await perform_search(search_context)

    assert response.status_code == 200

    data = response.json()

    assert data["total_results"] == 2
    assert len(data["results"]) == 2


async def test_search_requires_authentication(
    registration_client,
    search_provider,
):
    client, _ = registration_client

    response = await client.post(
        "/search",
        json={"query": "Company policy"},
    )

    assert response.status_code == 401
    assert search_provider.queries == []


async def test_invalid_search_token(
    registration_client,
    search_provider,
):
    client, _ = registration_client

    response = await client.post(
        "/search",
        headers={
            "Authorization": "Bearer invalid-token"
        },
        json={"query": "Company policy"},
    )

    assert response.status_code == 401
    assert search_provider.queries == []


async def test_search_ranking(search_context):
    response = await perform_search(search_context)

    results = response.json()["results"]

    assert results[0]["filename"] == "leave-policy.pdf"
    assert results[1]["filename"] == "salary-policy.pdf"

    assert results[0]["similarity"] > results[1]["similarity"]


async def test_search_similarity_scores(search_context):
    response = await perform_search(search_context)

    results = response.json()["results"]

    assert results[0]["similarity"] == pytest.approx(
        1.0, abs=1e-6
    )

    assert results[1]["similarity"] == pytest.approx(
        0.0, abs=1e-6
    )


async def test_search_citation_metadata(search_context):
    response = await perform_search(search_context)

    result = response.json()["results"][0]

    assert result["document_id"] == search_context["leave"]
    assert result["filename"] == "leave-policy.pdf"
    assert result["page_number"] == 1
    assert result["chunk_index"] == 0
    assert "annual leave" in result["content"]
    assert UUID(result["chunk_id"])


async def test_search_limit(search_context):
    response = await perform_search(
        search_context,
        limit=1,
    )

    assert response.status_code == 200
    assert response.json()["total_results"] == 1


async def test_single_pdf_search(search_context):
    response = await perform_search(
        search_context,
        document_ids=[search_context["salary"]],
    )

    data = response.json()

    assert data["total_results"] == 1
    assert data["results"][0]["filename"] == "salary-policy.pdf"


async def test_multiple_pdf_search(search_context):
    ctx = search_context

    response = await perform_search(
        ctx,
        document_ids=[
            ctx["leave"],
            ctx["salary"],
        ],
    )

    results = response.json()["results"]

    assert {r["document_id"] for r in results} == {
        ctx["leave"],
        ctx["salary"],
    }


async def test_duplicate_document_selection(search_context):
    ctx = search_context

    response = await perform_search(
        ctx,
        document_ids=[
            ctx["leave"],
            ctx["leave"],
        ],
    )

    assert response.status_code == 200
    assert response.json()["total_results"] == 1


async def test_cross_user_search_blocked(search_context):
    response = await perform_search(
        search_context,
        document_ids=[search_context["private"]],
    )

    assert response.status_code == 200
    assert response.json()["total_results"] == 0
    assert response.json()["results"] == []


async def test_mixed_document_ownership(search_context):
    ctx = search_context

    response = await perform_search(
        ctx,
        document_ids=[
            ctx["leave"],
            ctx["private"],
        ],
    )

    results = response.json()["results"]

    assert len(results) == 1
    assert results[0]["document_id"] == ctx["leave"]


async def test_second_user_search(search_context):
    ctx = search_context

    response = await ctx["client"].post(
        "/search",
        headers=ctx["headers_b"],
        json={"query": "Private policy"},
    )

    results = response.json()["results"]

    assert len(results) == 1
    assert results[0]["document_id"] == ctx["private"]


async def test_pending_document_excluded(search_context):
    response = await perform_search(
        search_context,
        document_ids=[search_context["pending"]],
    )

    assert response.status_code == 200
    assert response.json()["results"] == []


async def test_nonexistent_document(search_context):
    response = await perform_search(
        search_context,
        document_ids=[str(uuid4())],
    )

    assert response.status_code == 200
    assert response.json()["results"] == []


async def test_query_whitespace_normalization(search_context):
    response = await perform_search(
        search_context,
        query="   What is the leave policy?   ",
    )

    assert response.status_code == 200

    assert response.json()["query"] == (
        "What is the leave policy?"
    )


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"query": ""},
        {"query": "   "},
        {"query": "a" * 1001},
        {"query": "Policy", "limit": 0},
        {"query": "Policy", "limit": -1},
        {"query": "Policy", "limit": 21},
        {"query": "Policy", "limit": True},
        {"query": "Policy", "limit": "5"},
        {"query": "Policy", "document_ids": []},
        {"query": "Policy", "document_ids": ["invalid"]},
        {
            "query": "Policy",
            "document_ids": [
                str(uuid4()) for _ in range(21)
            ],
        },
        {"query": "Policy", "user_id": str(uuid4())},
    ],
)
async def test_invalid_search_requests(
    registration_client,
    search_provider,
    payload,
):
    client, _ = registration_client

    _, headers = await create_authenticated_user(client)

    response = await client.post(
        "/search",
        headers=headers,
        json=payload,
    )

    assert response.status_code == 422
    assert search_provider.queries == []


async def test_search_response_excludes_internal_fields(
    search_context,
):
    response = await perform_search(search_context)

    for result in response.json()["results"]:
        assert "embedding" not in result
        assert "storage_filename" not in result
        assert "user_id" not in result
        assert "password_hash" not in result


async def test_search_response_not_cached(search_context):
    response = await perform_search(search_context)

    assert response.headers["cache-control"] == "no-store"


async def test_query_embedding_generated_once(search_context):
    await perform_search(search_context)

    assert search_context["provider"].queries == [
        "What is the leave policy?"
    ]


async def test_embedding_failure(search_context):
    search_context["provider"].fail = True

    response = await perform_search(search_context)

    assert response.status_code == 503

    assert response.json()["detail"] == (
        "Unable to generate the search embedding."
    )

    assert "Simulated embedding failure" not in response.text


async def test_user_without_documents(
    registration_client,
    search_provider,
):
    client, _ = registration_client

    _, headers = await create_authenticated_user(client)

    response = await client.post(
        "/search",
        headers=headers,
        json={"query": "Company policy"},
    )

    assert response.status_code == 200

    assert response.json() == {
        "query": "Company policy",
        "total_results": 0,
        "results": [],
    }