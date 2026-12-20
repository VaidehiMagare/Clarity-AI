"""Integration tests for semantic document retrieval."""

import secrets
from uuid import UUID, uuid4

import pytest
from sqlalchemy import insert, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.rls import set_current_user_id
from app.models import Document, DocumentChunk, DocumentStatus
from app.models.document_chunk import EMBEDDING_DIMENSION
from app.services.retrieval import (
    RetrievedChunk,
    retrieve_chunks,
)


pytestmark = pytest.mark.anyio


def create_vector(
    position: int = 0,
) -> list[float]:
    """Create a predictable unit vector."""

    vector = [0.0] * EMBEDDING_DIMENSION
    vector[position] = 1.0

    return vector


class FakeEmbeddingProvider:
    """Provide deterministic query embeddings during tests."""

    def __init__(self):
        self.queries = []

    async def embed_query(
        self,
        query: str,
    ) -> list[float]:
        self.queries.append(query)

        return create_vector(0)

    async def embed_documents(self, texts):
        raise AssertionError(
            "Retrieval should only embed the query."
        )


async def register_user(client) -> UUID:
    """Register a temporary test account."""

    response = await client.post(
        "/auth/register",
        json={
            "full_name": "Retrieval Test User",
            "email": f"retrieval-{uuid4().hex}@example.com",
            "password": secrets.token_urlsafe(24),
        },
    )

    assert response.status_code == 201

    return UUID(response.json()["id"])


async def create_search_document(
    db,
    user_id,
    filename,
    content,
    vector,
    document_status=DocumentStatus.PROCESSED,
):
    """Create temporary document metadata and a searchable chunk."""

    await set_current_user_id(db, user_id)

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

    # Respect the application's separate INSERT and UPDATE grants.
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
async def retrieval_context(registration_client):
    """Create isolated search data for two users."""

    client, connection = registration_client

    user_a = await register_user(client)
    user_b = await register_user(client)

    async with AsyncSession(
        bind=connection,
        expire_on_commit=False,
        join_transaction_mode="create_savepoint",
    ) as db:

        role = await db.scalar(
            text("SELECT current_user")
        )

        assert role == "ragapp"

        leave_document = await create_search_document(
            db,
            user_a,
            "leave-policy.pdf",
            "Employees receive twenty days of annual leave.",
            create_vector(0),
        )

        salary_document = await create_search_document(
            db,
            user_a,
            "salary-policy.pdf",
            "Salary is credited every month.",
            create_vector(1),
        )

        other_document = await create_search_document(
            db,
            user_b,
            "private-policy.pdf",
            "Another user's private document.",
            create_vector(0),
        )

        yield {
            "db": db,
            "user_a": user_a,
            "user_b": user_b,
            "leave": leave_document,
            "salary": salary_document,
            "other": other_document,
            "provider": FakeEmbeddingProvider(),
        }


async def search(context, **kwargs):
    """Run retrieval using the default test identity."""

    return await retrieve_chunks(
        db=context["db"],
        user_id=context["user_a"],
        query="What is the leave policy?",
        provider=context["provider"],
        **kwargs,
    )


async def test_successful_retrieval(retrieval_context):
    results = await search(retrieval_context)

    assert len(results) == 2


async def test_result_type(retrieval_context):
    results = await search(retrieval_context)

    assert all(
        isinstance(result, RetrievedChunk)
        for result in results
    )


async def test_similarity_ranking(retrieval_context):
    results = await search(retrieval_context)

    assert results[0].document_id == retrieval_context["leave"]
    assert results[1].document_id == retrieval_context["salary"]


async def test_identical_vector_score(retrieval_context):
    results = await search(retrieval_context)

    assert results[0].similarity == pytest.approx(
        1.0, abs=1e-6
    )


async def test_orthogonal_vector_score(retrieval_context):
    results = await search(retrieval_context)

    assert results[1].similarity == pytest.approx(
        0.0, abs=1e-6
    )


async def test_citation_metadata(retrieval_context):
    results = await search(retrieval_context)

    result = results[0]

    assert result.filename == "leave-policy.pdf"
    assert result.page_number == 1
    assert result.chunk_index == 0
    assert isinstance(result.chunk_id, UUID)
    assert "annual leave" in result.content


async def test_retrieval_limit(retrieval_context):
    results = await search(
        retrieval_context,
        limit=1,
    )

    assert len(results) == 1
    assert results[0].document_id == retrieval_context["leave"]


async def test_single_document_selection(retrieval_context):
    results = await search(
        retrieval_context,
        document_ids=[retrieval_context["salary"]],
    )

    assert len(results) == 1
    assert results[0].filename == "salary-policy.pdf"


async def test_multiple_document_selection(retrieval_context):
    ctx = retrieval_context

    await create_search_document(
        ctx["db"],
        ctx["user_a"],
        "unselected.pdf",
        "This passage must be excluded.",
        create_vector(0),
    )

    results = await search(
        ctx,
        document_ids=[ctx["leave"], ctx["salary"]],
    )

    assert {r.document_id for r in results} == {
        ctx["leave"],
        ctx["salary"],
    }


async def test_duplicate_document_ids(retrieval_context):
    ctx = retrieval_context

    results = await search(
        ctx,
        document_ids=[ctx["leave"], ctx["leave"]],
    )

    assert len(results) == 1


async def test_user_isolation(retrieval_context):
    ctx = retrieval_context

    results = await search(ctx)

    assert all(
        result.document_id != ctx["other"]
        for result in results
    )


async def test_cross_user_document_selection(retrieval_context):
    results = await search(
        retrieval_context,
        document_ids=[retrieval_context["other"]],
    )

    assert results == []


async def test_mixed_owner_selection(retrieval_context):
    ctx = retrieval_context

    results = await search(
        ctx,
        document_ids=[ctx["leave"], ctx["other"]],
    )

    assert len(results) == 1
    assert results[0].document_id == ctx["leave"]


async def test_second_user_retrieval(retrieval_context):
    ctx = retrieval_context

    results = await retrieve_chunks(
        db=ctx["db"],
        user_id=ctx["user_b"],
        query="Private policy",
        provider=ctx["provider"],
    )

    assert len(results) == 1
    assert results[0].document_id == ctx["other"]


async def test_missing_document(retrieval_context):
    results = await search(
        retrieval_context,
        document_ids=[uuid4()],
    )

    assert results == []


@pytest.mark.parametrize(
    "document_status",
    [
        DocumentStatus.PENDING,
        DocumentStatus.PROCESSING,
        DocumentStatus.FAILED,
    ],
)
async def test_unprocessed_documents_excluded(
    retrieval_context,
    document_status,
):
    ctx = retrieval_context

    document_id = await create_search_document(
        ctx["db"],
        ctx["user_a"],
        "incomplete.pdf",
        "This chunk must remain hidden.",
        create_vector(0),
        document_status=document_status,
    )

    results = await search(
        ctx,
        document_ids=[document_id],
    )

    assert results == []


async def test_empty_document_selection(retrieval_context):
    with pytest.raises(ValueError):
        await search(
            retrieval_context,
            document_ids=[],
        )


async def test_invalid_document_id(retrieval_context):
    with pytest.raises(ValueError):
        await search(
            retrieval_context,
            document_ids=["invalid-id"],
        )


@pytest.mark.parametrize("limit", [0, -1, 21, True])
async def test_invalid_retrieval_limit(
    retrieval_context,
    limit,
):
    with pytest.raises(ValueError):
        await search(
            retrieval_context,
            limit=limit,
        )


@pytest.mark.parametrize("query", ["", "   "])
async def test_blank_query(retrieval_context, query):
    ctx = retrieval_context

    with pytest.raises(ValueError):
        await retrieve_chunks(
            db=ctx["db"],
            user_id=ctx["user_a"],
            query=query,
            provider=ctx["provider"],
        )

    assert ctx["provider"].queries == []


async def test_query_embedded_once(retrieval_context):
    ctx = retrieval_context

    await search(ctx)

    assert ctx["provider"].queries == [
        "What is the leave policy?"
    ]