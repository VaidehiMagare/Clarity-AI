"""Database-backed document processing for ClarityAI."""

import logging
from uuid import UUID, uuid4

from sqlalchemy import insert, update
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
)

from app.db.rls import set_current_user_id
from app.db.session import AsyncSessionLocal

from app.models import (
    Document,
    DocumentChunk,
    DocumentStatus,
)

from app.services.ingestion import (
    PreparedDocument,
    prepare_document,
)

from app.services.storage import get_document_path


logger = logging.getLogger(__name__)


async def claim_document(
    document_id: UUID,
    user_id: UUID,
    session_factory: async_sessionmaker[AsyncSession],
) -> bool:
    """Atomically claim an owned document awaiting processing."""

    async with session_factory.begin() as db:

        # RLS identity applies only to this transaction.
        await set_current_user_id(db, user_id)

        statement = (
            update(Document)
            .where(
                Document.id == document_id,
                Document.user_id == user_id,
                Document.status == DocumentStatus.PENDING,
            )
            .values(
                status=DocumentStatus.PROCESSING,
                error_message=None,
            )
            .returning(Document.id)
        )

        result = await db.execute(statement)

        claimed_id = result.scalar_one_or_none()

        return claimed_id is not None


async def persist_document_chunks(
    document_id: UUID,
    user_id: UUID,
    prepared: PreparedDocument,
    session_factory: async_sessionmaker[AsyncSession],
) -> bool:
    """Store all embeddings and finalize the document atomically."""

    if not prepared.chunks:
        raise ValueError(
            "Cannot persist a document without chunks."
        )

    async with session_factory.begin() as db:

        # Establish ownership for this new transaction.
        await set_current_user_id(db, user_id)

        # Verify that the document is still being processed.
        # This update also locks the document until commit.
        statement = (
            update(Document)
            .where(
                Document.id == document_id,
                Document.user_id == user_id,
                Document.status == DocumentStatus.PROCESSING,
            )
            .values(
                status=DocumentStatus.PROCESSED,
                page_count=prepared.page_count,
                chunk_count=prepared.chunk_count,
                error_message=None,
            )
            .returning(Document.id)
        )

        result = await db.execute(statement)

        updated_id = result.scalar_one_or_none()

        if updated_id is None:
            # The document may have been deleted during inference.
            return False

        # Prepare records using only permitted INSERT columns.
        chunk_records = [
            {
                "id": uuid4(),
                "document_id": document_id,
                "user_id": user_id,
                "chunk_index": chunk.chunk_index,
                "page_number": chunk.page_number,
                "content": chunk.content,
                "word_count": chunk.word_count,
                "embedding": chunk.embedding,
            }
            for chunk in prepared.chunks
        ]

        # Store all chunk records in the same transaction.
        await db.execute(
            insert(DocumentChunk),
            chunk_records,
        )

        # The context manager commits both operations together.
        return True


async def mark_document_failed(
    document_id: UUID,
    user_id: UUID,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Record a controlled processing failure."""

    async with session_factory.begin() as db:

        await set_current_user_id(db, user_id)

        statement = (
            update(Document)
            .where(
                Document.id == document_id,
                Document.user_id == user_id,
                Document.status == DocumentStatus.PROCESSING,
            )
            .values(
                status=DocumentStatus.FAILED,
                error_message=(
                    "Document processing failed. "
                    "Please verify the PDF and try again."
                ),
                page_count=None,
                chunk_count=0,
            )
        )

        await db.execute(statement)


async def process_document(
    document_id: UUID,
    user_id: UUID,
    session_factory: async_sessionmaker[
        AsyncSession
    ] = AsyncSessionLocal,
) -> bool:
    """Coordinate document processing and database persistence."""

    # Stage 1. Prevent duplicate processing attempts.
    claimed = await claim_document(
        document_id=document_id,
        user_id=user_id,
        session_factory=session_factory,
    )

    if not claimed:
        return False

    try:
        # Stage 2. Resolve the UUID-based storage path.
        file_path = get_document_path(
            document_id
        )

        # Stage 3. Perform AI processing without holding a DB session.
        prepared = await prepare_document(
            file_path
        )

        # Stage 4. Persist the complete result.
        stored = await persist_document_chunks(
            document_id=document_id,
            user_id=user_id,
            prepared=prepared,
            session_factory=session_factory,
        )

        return stored

    except Exception as exc:

        # Avoid logging document contents or SQL parameters.
        logger.error(
            "Processing failed for document %s. Error type: %s",
            document_id,
            type(exc).__name__,
        )

        # Stage 5. Record failure in a separate transaction.
        await mark_document_failed(
            document_id=document_id,
            user_id=user_id,
            session_factory=session_factory,
        )

        return False