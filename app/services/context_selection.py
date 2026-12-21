"""Relevance filtering and context selection for RAG."""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from app.core.config import RAGSettings
from app.services.retrieval import RetrievedChunk


@dataclass(frozen=True, slots=True)
class PassageSource:
    """Original location of a retrieved passage."""

    chunk_id: UUID
    document_id: UUID
    filename: str
    page_number: int
    chunk_index: int


@dataclass(frozen=True, slots=True)
class ContextPassage:
    """Unique passage and its original source references."""

    content: str
    similarity: float
    sources: tuple[PassageSource, ...]


@dataclass(frozen=True, slots=True)
class SelectedContext:
    """Selected context available for answer generation."""

    passages: tuple[ContextPassage, ...]
    highest_similarity: float | None

    @property
    def has_context(self) -> bool:
        """Indicate whether context passed the retrieval gate."""

        return bool(self.passages)

    @property
    def passage_count(self) -> int:
        """Return the number of unique selected passages."""

        return len(self.passages)


def normalize_passage(content: str) -> str:
    """Normalize whitespace without changing meaningful values."""

    return " ".join(content.split())


def select_context(
    chunks: Sequence[RetrievedChunk],
    settings: RAGSettings | None = None,
) -> SelectedContext:
    """Select relevant, non-duplicated passages for RAG."""

    config = settings if settings is not None else RAGSettings()

    # Exclude invalid scores and empty passages.
    valid_chunks = [
        chunk
        for chunk in chunks
        if chunk.content.strip()
        and math.isfinite(chunk.similarity)
    ]

    if not valid_chunks:
        return SelectedContext(
            passages=(),
            highest_similarity=None,
        )

    # Rank passages from highest to lowest similarity.
    ranked_chunks = sorted(
        valid_chunks,
        key=lambda chunk: chunk.similarity,
        reverse=True,
    )[:config.rag_retrieval_limit]

    highest_similarity = ranked_chunks[0].similarity

    # Avoid generation when even the best match is too weak.
    if highest_similarity < config.rag_min_similarity:
        return SelectedContext(
            passages=(),
            highest_similarity=highest_similarity,
        )

    # Group identical passages while retaining all source locations.
    grouped_chunks: dict[str, list[RetrievedChunk]] = {}

    for chunk in ranked_chunks:
        normalized = normalize_passage(
            chunk.content
        )

        grouped_chunks.setdefault(
            normalized,
            [],
        ).append(chunk)

    selected_passages = []

    for group in grouped_chunks.values():

        if len(selected_passages) >= config.rag_max_context_chunks:
            break

        # The first occurrence is the highest-ranked copy.
        best_chunk = group[0]

        sources = []
        seen_chunk_ids = set()

        for chunk in group:

            if chunk.chunk_id in seen_chunk_ids:
                continue

            seen_chunk_ids.add(chunk.chunk_id)

            sources.append(
                PassageSource(
                    chunk_id=chunk.chunk_id,
                    document_id=chunk.document_id,
                    filename=chunk.filename,
                    page_number=chunk.page_number,
                    chunk_index=chunk.chunk_index,
                )
            )

        selected_passages.append(
            ContextPassage(
                content=best_chunk.content.strip(),
                similarity=best_chunk.similarity,
                sources=tuple(sources),
            )
        )

    return SelectedContext(
        passages=tuple(selected_passages),
        highest_similarity=highest_similarity,
    )