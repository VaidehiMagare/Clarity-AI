"""Page-aware text chunking for the ClarityAI RAG pipeline."""

import asyncio
import re
from dataclasses import dataclass

from app.core.config import ChunkingSettings
from app.services.pdf_extractor import ExtractedDocument


settings = ChunkingSettings()


@dataclass(frozen=True)
class TextChunk:
    """A searchable section of an extracted PDF page."""

    chunk_index: int
    page_number: int
    text: str
    word_count: int


def split_page_text(
    text: str,
    chunk_size: int,
    overlap: int,
) -> list[str]:
    """Split one page into overlapping word-based chunks."""

    if chunk_size <= 0:
        raise ValueError(
            "Chunk size must be greater than zero."
        )

    if overlap < 0:
        raise ValueError(
            "Overlap cannot be negative."
        )

    if overlap >= chunk_size:
        raise ValueError(
            "Overlap must be smaller than chunk size."
        )

    # Locate words while preserving the original text formatting.
    words = list(re.finditer(r"\S+", text))

    if not words:
        return []

    chunks: list[str] = []

    start = 0

    while start < len(words):

        # Avoid exceeding the number of available words.
        end = min(
            start + chunk_size,
            len(words),
        )

        # Recover the original content between word boundaries.
        start_character = words[start].start()

        end_character = words[end - 1].end()

        chunk_text = text[
            start_character:end_character
        ]

        chunks.append(chunk_text)

        # Avoid generating a redundant final chunk.
        if end == len(words):
            break

        # Repeat the final words in the next chunk.
        start = end - overlap

    return chunks


def chunk_document(
    document: ExtractedDocument,
    config: ChunkingSettings | None = None,
) -> tuple[TextChunk, ...]:
    """Generate ordered chunks while preserving page numbers."""

    active_settings = config or settings

    chunks: list[TextChunk] = []

    # Process each PDF page independently.
    for page in document.pages:

        page_chunks = split_page_text(
            text=page.text,
            chunk_size=active_settings.chunk_size_words,
            overlap=active_settings.chunk_overlap_words,
        )

        for chunk_text in page_chunks:
            chunks.append(
                TextChunk(
                    # Keep indexes continuous across all pages.
                    chunk_index=len(chunks),

                    page_number=page.page_number,

                    text=chunk_text,

                    word_count=len(chunk_text.split()),
                )
            )

    return tuple(chunks)


async def chunk_document_async(
    document: ExtractedDocument,
    config: ChunkingSettings | None = None,
) -> tuple[TextChunk, ...]:
    """Perform document chunking outside the async event loop."""

    return await asyncio.to_thread(
        chunk_document,
        document,
        config,
    )