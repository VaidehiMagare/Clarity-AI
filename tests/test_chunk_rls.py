"""PostgreSQL integration tests for vector storage and chunk RLS."""

import secrets
from uuid import UUID, uuid4

import pytest

from sqlalchemy import delete, func, insert, select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.rls import set_current_user_id
from app.models import Document, DocumentChunk
from app.models.document_chunk import EMBEDDING_DIMENSION


pytestmark = pytest.mark.anyio


def create_test_embedding(
    position: int = 0,
) -> list[float]:
    """Generate a predictable vector without calling an AI model."""

    embedding = [0.0] * EMBEDDING_DIMENSION

    embedding[position] = 1.0

    return embedding


async def register_test_user(client) -> UUID:
    """Create a temporary user through the registration API."""

    response = await client.post(
        "/auth/register",
        json={
            "full_name": "Chunk Test User",
            "email": f"chunk-{uuid4().hex}@example.com",
            "password": secrets.token_urlsafe(24),
        },
    )

    assert response.status_code == 201

    return UUID(response.json()["id"])


async def create_document(
    db: AsyncSession,
    user_id: UUID,
) -> UUID:
    """Create temporary document metadata for an authenticated user."""

    await set_current_user_id(db, user_id)

    document_id = uuid4()

    statement = insert(Document).values(
        id=document_id,
        user_id=user_id,
        original_filename="test-document.pdf",
        storage_filename=f"{document_id}.pdf",
        file_size=1024,
    )

    await db.execute(statement)

    return document_id


async def create_chunk(
    db: AsyncSession,
    document_id: UUID,
    user_id: UUID,
    chunk_index: int = 0,
    embedding: list[float] | None = None,
) -> UUID:
    """Insert a test chunk using the current transaction identity."""

    chunk_id = uuid4()

    if embedding is None:
        embedding = create_test_embedding()

    statement = insert(DocumentChunk).values(
        id=chunk_id,
        document_id=document_id,
        user_id=user_id,
        chunk_index=chunk_index,
        page_number=1,
        content="Example company leave policy.",
        word_count=4,
        embedding=embedding,
    )

    await db.execute(statement)

    return chunk_id


@pytest.fixture
async def chunk_context(registration_client):
    """Provide two temporary users and their isolated DB session."""

    client, connection = registration_client

    user_a = await register_test_user(client)

    user_b = await register_test_user(client)

    async with AsyncSession(
        bind=connection,
        expire_on_commit=False,
        join_transaction_mode="create_savepoint",
    ) as db:

        # Ensure tests run with the restricted application role.
        role = await db.scalar(
            text("SELECT current_user")
        )

        assert role == "ragapp"

        document_a = await create_document(
            db,
            user_a,
        )

        document_b = await create_document(
            db,
            user_b,
        )

        yield db, user_a, user_b, document_a, document_b


async def test_vector_insertion_and_retrieval(chunk_context):
    db, user_a, user_b, document_a, document_b = chunk_context

    await set_current_user_id(db, user_a)

    chunk_id = await create_chunk(
        db,
        document_a,
        user_a,
    )

    statement = select(
        DocumentChunk.content,
        DocumentChunk.page_number,
        func.vector_dims(DocumentChunk.embedding),
    ).where(
        DocumentChunk.id == chunk_id
    )

    result = await db.execute(statement)

    content, page_number, dimensions = result.one()

    assert content == "Example company leave policy."

    assert page_number == 1

    assert dimensions == 384


async def test_identical_vector_similarity(chunk_context):
    db, user_a, user_b, document_a, document_b = chunk_context

    await set_current_user_id(db, user_a)

    embedding = create_test_embedding()

    chunk_id = await create_chunk(
        db,
        document_a,
        user_a,
        embedding=embedding,
    )

    # Cosine similarity equals one minus cosine distance.
    similarity = (
        1 - DocumentChunk.embedding.cosine_distance(
            embedding
        )
    )

    statement = select(similarity).where(
        DocumentChunk.id == chunk_id
    )

    result = await db.scalar(statement)

    assert result == pytest.approx(1.0)


async def test_orthogonal_vector_similarity(chunk_context):
    db, user_a, user_b, document_a, document_b = chunk_context

    await set_current_user_id(db, user_a)

    first_vector = create_test_embedding(0)

    second_vector = create_test_embedding(1)

    chunk_id = await create_chunk(
        db,
        document_a,
        user_a,
        embedding=first_vector,
    )

    similarity = (
        1 - DocumentChunk.embedding.cosine_distance(
            second_vector
        )
    )

    statement = select(similarity).where(
        DocumentChunk.id == chunk_id
    )

    result = await db.scalar(statement)

    assert result == pytest.approx(0.0)


async def test_two_users_see_only_own_chunks(chunk_context):
    db, user_a, user_b, document_a, document_b = chunk_context

    await set_current_user_id(db, user_a)

    chunk_a = await create_chunk(
        db,
        document_a,
        user_a,
    )

    await set_current_user_id(db, user_b)

    chunk_b = await create_chunk(
        db,
        document_b,
        user_b,
    )

    # Deliberately omit an ownership filter to test RLS itself.
    statement = select(DocumentChunk.id)

    await set_current_user_id(db, user_a)

    result_a = await db.scalars(statement)

    assert result_a.all() == [chunk_a]

    await set_current_user_id(db, user_b)

    result_b = await db.scalars(statement)

    assert result_b.all() == [chunk_b]


async def test_vector_search_respects_rls(chunk_context):
    db, user_a, user_b, document_a, document_b = chunk_context

    query_vector = create_test_embedding(0)

    # User A owns a less similar chunk.
    await set_current_user_id(db, user_a)

    chunk_a = await create_chunk(
        db,
        document_a,
        user_a,
        embedding=create_test_embedding(1),
    )

    # User B owns an exact vector match.
    await set_current_user_id(db, user_b)

    chunk_b = await create_chunk(
        db,
        document_b,
        user_b,
        embedding=query_vector,
    )

    # Search as User A without an explicit ownership filter.
    await set_current_user_id(db, user_a)

    statement = (
        select(DocumentChunk.id)
        .order_by(
            DocumentChunk.embedding.cosine_distance(
                query_vector
            )
        )
        .limit(5)
    )

    result = await db.scalars(statement)

    visible_chunks = result.all()

    assert visible_chunks == [chunk_a]

    assert chunk_b not in visible_chunks


async def test_cross_user_chunk_insert_rejected(chunk_context):
    db, user_a, user_b, document_a, document_b = chunk_context

    await set_current_user_id(db, user_a)

    # User A attempts to insert a chunk belonging to User B.
    with pytest.raises(DBAPIError) as error:
        async with db.begin_nested():
            await create_chunk(
                db,
                document_b,
                user_b,
            )

    # PostgreSQL insufficient privilege / RLS violation.
    assert error.value.orig.sqlstate == "42501"


async def test_parent_document_owner_mismatch(chunk_context):
    db, user_a, user_b, document_a, document_b = chunk_context

    await set_current_user_id(db, user_a)

    # The chunk owner is A, but the parent document belongs to B.
    with pytest.raises(DBAPIError) as error:
        async with db.begin_nested():
            await create_chunk(
                db,
                document_b,
                user_a,
            )

    # PostgreSQL foreign key violation.
    assert error.value.orig.sqlstate == "23503"


async def test_cross_user_chunk_delete_blocked(chunk_context):
    db, user_a, user_b, document_a, document_b = chunk_context

    await set_current_user_id(db, user_a)

    chunk_id = await create_chunk(
        db,
        document_a,
        user_a,
    )

    await set_current_user_id(db, user_b)

    statement = (
        delete(DocumentChunk)
        .where(DocumentChunk.id == chunk_id)
        .returning(DocumentChunk.id)
    )

    result = await db.execute(statement)

    assert result.scalar_one_or_none() is None

    # Confirm that the owner's chunk still exists.
    await set_current_user_id(db, user_a)

    existing = await db.scalar(
        select(DocumentChunk.id).where(
            DocumentChunk.id == chunk_id
        )
    )

    assert existing == chunk_id


async def test_chunk_update_permission_denied(chunk_context):
    db, user_a, user_b, document_a, document_b = chunk_context

    await set_current_user_id(db, user_a)

    chunk_id = await create_chunk(
        db,
        document_a,
        user_a,
    )

    statement = (
        update(DocumentChunk)
        .where(DocumentChunk.id == chunk_id)
        .values(content="Modified content")
    )

    with pytest.raises(DBAPIError) as error:
        async with db.begin_nested():
            await db.execute(statement)

    assert error.value.orig.sqlstate == "42501"


async def test_duplicate_chunk_index_rejected(chunk_context):
    db, user_a, user_b, document_a, document_b = chunk_context

    await set_current_user_id(db, user_a)

    await create_chunk(
        db,
        document_a,
        user_a,
        chunk_index=0,
    )

    with pytest.raises(DBAPIError) as error:
        async with db.begin_nested():
            await create_chunk(
                db,
                document_a,
                user_a,
                chunk_index=0,
            )

    # PostgreSQL unique constraint violation.
    assert error.value.orig.sqlstate == "23505"


async def test_document_deletion_cascades_to_chunks(
    chunk_context,
):
    db, user_a, user_b, document_a, document_b = chunk_context

    await set_current_user_id(db, user_a)

    for index in range(3):
        await create_chunk(
            db,
            document_a,
            user_a,
            chunk_index=index,
        )

    count_statement = (
        select(func.count())
        .select_from(DocumentChunk)
        .where(DocumentChunk.document_id == document_a)
    )

    before = await db.scalar(count_statement)

    assert before == 3

    # Delete only the parent document.
    await db.execute(
        delete(Document).where(
            Document.id == document_a
        )
    )

    after = await db.scalar(count_statement)

    assert after == 0


async def test_missing_identity_hides_chunks(chunk_context):
    db, user_a, user_b, document_a, document_b = chunk_context

    await set_current_user_id(db, user_a)

    await create_chunk(
        db,
        document_a,
        user_a,
    )

    # Simulate a transaction without an authenticated identity.
    await db.execute(
        text(
            """
            SELECT set_config(
                'app.current_user_id',
                '',
                true
            )
            """
        )
    )

    statement = select(DocumentChunk.id)

    result = await db.scalars(statement)

    assert result.all() == []