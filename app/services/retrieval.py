"""Semantic document retrieval using PostgreSQL and pgvector."""

from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.rls import set_current_user_id
from app.models import (
    Document,
    DocumentChunk,
    DocumentStatus,
)
from app.providers.embeddings import EmbeddingProvider
from app.services.embeddings import generate_query_embedding


# Restrict the number of chunks returned by one search.
MAX_RETRIEVAL_LIMIT = 20


@dataclass(frozen=True, slots=True)
class RetrievedChunk:
    """A matching document passage with citation information."""

    chunk_id: UUID
    document_id: UUID
    filename: str
    page_number: int
    chunk_index: int
    content: str
    similarity: float


async def retrieve_chunks(
    db: AsyncSession,
    user_id: UUID,
    query: str,
    document_ids: Sequence[UUID] | None = None,
    limit: int = 5,
    provider: EmbeddingProvider | None = None,
    exact_label: str | None = None,
) -> list[RetrievedChunk]:
    """Find relevant passages belonging to an authenticated user."""

    # Reject empty search questions.
    if not isinstance(query, str) or not query.strip():
        raise ValueError(
            "Search query cannot be empty."
        )

    # Prevent excessively large retrieval requests.
    if type(limit) is not int or not 1 <= limit <= MAX_RETRIEVAL_LIMIT:
        raise ValueError(
            f"Retrieval limit must be between 1 "
            f"and {MAX_RETRIEVAL_LIMIT}."
        )

    # None means all accessible documents.
    # An empty selection must never search all documents.
    if document_ids is not None:
        if not document_ids:
            raise ValueError(
                "Select at least one document."
            )

        if any(
            not isinstance(document_id, UUID)
            for document_id in document_ids
        ):
            raise ValueError(
                "Every document ID must be a UUID."
            )

        # Remove repeated document IDs.
        document_ids = tuple(
            dict.fromkeys(document_ids)
        )

    # Convert the user's question into a query embedding.
    query_embedding = await generate_query_embedding(
        query.strip(),
        provider=provider,
    )

    # Apply the authenticated identity to this transaction.
    await set_current_user_id(
        db,
        user_id,
    )

    # pgvector calculates cosine distance.
    distance = DocumentChunk.embedding.cosine_distance(
        query_embedding
    )

    # Convert cosine distance into cosine similarity.
    similarity = (1.0 - distance).label(
        "similarity"
    )

    # Retrieve only the fields required for answers and citations.
    statement = (
        select(
            DocumentChunk.id.label("chunk_id"),
            DocumentChunk.document_id,
            Document.original_filename.label("filename"),
            DocumentChunk.page_number,
            DocumentChunk.chunk_index,
            DocumentChunk.content,
            similarity,
        )
        .select_from(DocumentChunk)
        .join(
            Document,
            and_(
                Document.id == DocumentChunk.document_id,
                Document.user_id == DocumentChunk.user_id,
            ),
        )
        .where(
            DocumentChunk.user_id == user_id,
            Document.user_id == user_id,
            Document.status == DocumentStatus.PROCESSED,
        )
    )

    # Restrict retrieval to selected PDFs when requested.
    if document_ids is not None:
        statement = statement.where(
            DocumentChunk.document_id.in_(document_ids)
        )

    # Only chat requests opt in. The public semantic search retains its ranking.
    if exact_label and exact_label.isascii() and exact_label.isalpha():
        statement = statement.order_by(
            DocumentChunk.content.op("~*")(rf"\m{exact_label}\M").desc()
        )

    # Lower distance means greater semantic similarity.
    # Additional ordering makes equal-score results predictable.
    statement = (
        statement
        .order_by(
            distance.asc(),
            DocumentChunk.document_id.asc(),
            DocumentChunk.chunk_index.asc(),
        )
        .limit(limit)
    )

    result = await db.execute(statement)

    return [
        RetrievedChunk(
            chunk_id=row.chunk_id,
            document_id=row.document_id,
            filename=row.filename,
            page_number=row.page_number,
            chunk_index=row.chunk_index,
            content=row.content,
            similarity=float(row.similarity),
        )
        for row in result
    ]