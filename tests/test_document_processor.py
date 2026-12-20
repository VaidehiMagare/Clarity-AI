"""Integration tests for document processing and persistence."""

import secrets

from unittest.mock import AsyncMock, patch
from uuid import UUID, uuid4

import pytest

from sqlalchemy import (
    delete,
    func,
    insert,
    select,
)

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
)

from app.db.rls import set_current_user_id

from app.models import (
    Document,
    DocumentChunk,
    DocumentStatus,
)

from app.services.document_processor import (
    claim_document,
    process_document,
)

from app.services.ingestion import (
    PreparedChunk,
    PreparedDocument,
)


pytestmark = pytest.mark.anyio


def create_prepared_document(
    duplicate_indexes: bool = False,
) -> PreparedDocument:
    """Generate synthetic chunks without real AI inference."""

    chunks = []

    for index in range(3):

        embedding = [0.0] * 384

        embedding[index] = 1.0

        chunks.append(
            PreparedChunk(
                chunk_index=(
                    0 if duplicate_indexes else index
                ),
                page_number=index + 1,
                content=f"Example document section {index}",
                word_count=4,
                embedding=embedding,
            )
        )

    return PreparedDocument(
        page_count=3,
        chunks=tuple(chunks),
    )


async def register_user(client) -> UUID:
    """Register a temporary test user."""

    response = await client.post(
        "/auth/register",
        json={
            "full_name": "Processor Test User",
            "email": f"processor-{uuid4().hex}@example.com",
            "password": secrets.token_urlsafe(24),
        },
    )

    assert response.status_code == 201

    return UUID(response.json()["id"])


@pytest.fixture
async def processor_context(registration_client):
    """Use isolated transactions for document processor tests."""

    client, connection = registration_client

    user_id = await register_user(client)

    document_id = uuid4()

    # Keep all service transactions inside the test transaction.
    factory = async_sessionmaker(
        bind=connection,
        class_=AsyncSession,
        expire_on_commit=False,
        join_transaction_mode="create_savepoint",
    )

    async with factory.begin() as db:

        await set_current_user_id(
            db,
            user_id,
        )

        await db.execute(
            insert(Document).values(
                id=document_id,
                user_id=user_id,
                original_filename="processor-test.pdf",
                storage_filename=f"{document_id}.pdf",
                file_size=2048,
            )
        )

    return factory, user_id, document_id


async def get_document_state(
    factory,
    user_id,
    document_id,
):
    """Read document metadata using its owner's identity."""

    async with factory.begin() as db:

        await set_current_user_id(
            db,
            user_id,
        )

        return await db.scalar(
            select(Document).where(
                Document.id == document_id
            )
        )


async def count_document_chunks(
    factory,
    user_id,
    document_id,
):
    """Count stored chunks belonging to a document."""

    async with factory.begin() as db:

        await set_current_user_id(
            db,
            user_id,
        )

        return await db.scalar(
            select(func.count())
            .select_from(DocumentChunk)
            .where(
                DocumentChunk.document_id == document_id
            )
        )


async def test_claim_pending_document(processor_context):
    factory, user_id, document_id = processor_context

    claimed = await claim_document(
        document_id,
        user_id,
        factory,
    )

    assert claimed is True

    document = await get_document_state(
        factory,
        user_id,
        document_id,
    )

    assert document.status == DocumentStatus.PROCESSING


async def test_duplicate_claim_rejected(processor_context):
    factory, user_id, document_id = processor_context

    first = await claim_document(
        document_id,
        user_id,
        factory,
    )

    second = await claim_document(
        document_id,
        user_id,
        factory,
    )

    assert first is True

    assert second is False


async def test_successful_document_processing(
    processor_context,
):
    factory, user_id, document_id = processor_context

    prepared = create_prepared_document()

    with patch(
        "app.services.document_processor.prepare_document",
        new=AsyncMock(return_value=prepared),
    ):
        success = await process_document(
            document_id,
            user_id,
            factory,
        )

    assert success is True

    document = await get_document_state(
        factory,
        user_id,
        document_id,
    )

    assert document.status == DocumentStatus.PROCESSED

    assert document.page_count == 3

    assert document.chunk_count == 3

    assert document.error_message is None

    count = await count_document_chunks(
        factory,
        user_id,
        document_id,
    )

    assert count == 3


async def test_actual_vector_storage(processor_context):
    factory, user_id, document_id = processor_context

    prepared = create_prepared_document()

    with patch(
        "app.services.document_processor.prepare_document",
        new=AsyncMock(return_value=prepared),
    ):
        success = await process_document(
            document_id,
            user_id,
            factory,
        )

    assert success is True

    async with factory.begin() as db:

        await set_current_user_id(db, user_id)

        statement = (
            select(
                DocumentChunk.chunk_index,
                DocumentChunk.page_number,
                func.vector_dims(
                    DocumentChunk.embedding
                ),
            )
            .where(
                DocumentChunk.document_id == document_id
            )
            .order_by(DocumentChunk.chunk_index)
        )

        result = await db.execute(statement)

        rows = [
            tuple(row)
            for row in result.all()
        ]

    assert rows == [
        (0, 1, 384),
        (1, 2, 384),
        (2, 3, 384),
    ]


async def test_processing_failure_status(processor_context):
    factory, user_id, document_id = processor_context

    with patch(
        "app.services.document_processor.prepare_document",
        new=AsyncMock(
            side_effect=ValueError(
                "Simulated extraction failure."
            )
        ),
    ):
        success = await process_document(
            document_id,
            user_id,
            factory,
        )

    assert success is False

    document = await get_document_state(
        factory,
        user_id,
        document_id,
    )

    assert document.status == DocumentStatus.FAILED

    assert document.chunk_count == 0

    assert document.error_message is not None

    assert "Simulated" not in document.error_message

    count = await count_document_chunks(
        factory,
        user_id,
        document_id,
    )

    assert count == 0


async def test_database_failure_rolls_back_all_chunks(
    processor_context,
):
    factory, user_id, document_id = processor_context

    # Repeated indexes intentionally violate the unique constraint.
    prepared = create_prepared_document(
        duplicate_indexes=True
    )

    with patch(
        "app.services.document_processor.prepare_document",
        new=AsyncMock(return_value=prepared),
    ):
        success = await process_document(
            document_id,
            user_id,
            factory,
        )

    assert success is False

    document = await get_document_state(
        factory,
        user_id,
        document_id,
    )

    assert document.status == DocumentStatus.FAILED

    count = await count_document_chunks(
        factory,
        user_id,
        document_id,
    )

    assert count == 0


async def test_processed_document_not_processed_twice(
    processor_context,
):
    factory, user_id, document_id = processor_context

    prepared = create_prepared_document()

    mocked_preparation = AsyncMock(
        return_value=prepared
    )

    with patch(
        "app.services.document_processor.prepare_document",
        new=mocked_preparation,
    ):
        first = await process_document(
            document_id,
            user_id,
            factory,
        )

        second = await process_document(
            document_id,
            user_id,
            factory,
        )

    assert first is True

    assert second is False

    assert mocked_preparation.await_count == 1

    count = await count_document_chunks(
        factory,
        user_id,
        document_id,
    )

    assert count == 3


async def test_other_user_cannot_process_document(
    processor_context,
    registration_client,
):
    factory, user_id, document_id = processor_context

    client, connection = registration_client

    other_user = await register_user(client)

    mocked_preparation = AsyncMock()

    with patch(
        "app.services.document_processor.prepare_document",
        new=mocked_preparation,
    ):
        result = await process_document(
            document_id,
            other_user,
            factory,
        )

    assert result is False

    mocked_preparation.assert_not_awaited()

    document = await get_document_state(
        factory,
        user_id,
        document_id,
    )

    assert document.status == DocumentStatus.PENDING


async def test_missing_document_skipped(processor_context):
    factory, user_id, document_id = processor_context

    mocked_preparation = AsyncMock()

    with patch(
        "app.services.document_processor.prepare_document",
        new=mocked_preparation,
    ):
        result = await process_document(
            uuid4(),
            user_id,
            factory,
        )

    assert result is False

    mocked_preparation.assert_not_awaited()


async def test_document_deleted_during_processing(
    processor_context,
):
    factory, user_id, document_id = processor_context

    async def simulate_deletion(file_path):

        # Simulate deletion while AI inference is running.
        async with factory.begin() as db:

            await set_current_user_id(db, user_id)

            await db.execute(
                delete(Document).where(
                    Document.id == document_id
                )
            )

        return create_prepared_document()

    with patch(
        "app.services.document_processor.prepare_document",
        new=AsyncMock(side_effect=simulate_deletion),
    ):
        result = await process_document(
            document_id,
            user_id,
            factory,
        )

    assert result is False

    document = await get_document_state(
        factory,
        user_id,
        document_id,
    )

    assert document is None

    count = await count_document_chunks(
        factory,
        user_id,
        document_id,
    )

    assert count == 0