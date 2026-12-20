"""Application-level embedding generation and validation."""

import math
from collections.abc import Sequence

from app.models.document_chunk import EMBEDDING_DIMENSION

from app.providers.embeddings import (
    EmbeddingProvider,
    get_embedding_provider,
)


class EmbeddingError(ValueError):
    """Raised when embedding input or output is invalid."""


def validate_embedding(
    vector: Sequence[float],
) -> None:
    """Verify compatibility with pgvector cosine search."""

    if len(vector) != EMBEDDING_DIMENSION:
        raise EmbeddingError(
            f"Expected {EMBEDDING_DIMENSION} dimensions, "
            f"received {len(vector)}."
        )

    # Reject NaN and infinity.
    if not all(math.isfinite(value) for value in vector):
        raise EmbeddingError(
            "Embedding contains non-finite values."
        )

    # Cosine similarity requires a nonzero vector.
    if not any(value != 0 for value in vector):
        raise EmbeddingError(
            "Embedding cannot be a zero vector."
        )


async def generate_document_embeddings(
    texts: Sequence[str],
    provider: EmbeddingProvider | None = None,
) -> list[list[float]]:
    """Generate one validated embedding per document chunk."""

    if isinstance(texts, str):
        raise EmbeddingError(
            "Expected a sequence of document texts."
        )

    if not texts:
        return []

    if any(
        not isinstance(text, str) or not text.strip()
        for text in texts
    ):
        raise EmbeddingError(
            "Document chunks cannot contain empty text."
        )

    active_provider = (
        provider
        if provider is not None
        else get_embedding_provider()
    )

    vectors = await active_provider.embed_documents(
        texts
    )

    # Ensure a one-to-one correspondence with input chunks.
    if len(vectors) != len(texts):
        raise EmbeddingError(
            "Embedding count does not match chunk count."
        )

    for vector in vectors:
        validate_embedding(vector)

    return vectors


async def generate_query_embedding(
    query: str,
    provider: EmbeddingProvider | None = None,
) -> list[float]:
    """Generate a validated embedding for semantic search."""

    if not isinstance(query, str) or not query.strip():
        raise EmbeddingError(
            "Search query cannot be empty."
        )

    active_provider = (
        provider
        if provider is not None
        else get_embedding_provider()
    )

    vector = await active_provider.embed_query(
        query.strip()
    )

    validate_embedding(vector)

    return vector