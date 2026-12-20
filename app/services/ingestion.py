"""Document processing pipeline for the ClarityAI RAG system."""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from tokenizers import Tokenizer

from app.core.config import (
    ChunkingSettings,
    EmbeddingSettings,
)

from app.providers.embeddings import EmbeddingProvider

from app.services.chunking import (
    TextChunk,
    chunk_document,
)

from app.services.embeddings import (
    generate_document_embeddings,
)

from app.services.pdf_extractor import (
    ExtractedDocument,
    extract_pdf_text_async,
)


# Maximum sequence length supported by our selected BGE model.
MAX_EMBEDDING_TOKENS = 512


class IngestionError(ValueError):
    """Raised when a document cannot be prepared for storage."""


@dataclass(frozen=True)
class PreparedChunk:
    """A document chunk paired with its validated embedding."""

    chunk_index: int
    page_number: int
    content: str
    word_count: int
    embedding: list[float]


@dataclass(frozen=True)
class PreparedDocument:
    """Complete processing result ready for database insertion."""

    page_count: int
    chunks: tuple[PreparedChunk, ...]

    @property
    def chunk_count(self) -> int:
        """Return the total number of generated chunks."""

        return len(self.chunks)


@lru_cache(maxsize=1)
def get_tokenizer() -> Tokenizer:
    """Load and reuse the cached BGE tokenizer."""

    settings = EmbeddingSettings()

    cache_directory = settings.embedding_cache_directory

    # Search only the selected embedding model's cache.
    model_directory = (
        cache_directory
        / "models--Qdrant--bge-small-en-v1.5-onnx-Q"
    )

    tokenizer_files = list(
        model_directory.glob(
            "snapshots/*/tokenizer.json"
        )
    )

    if not tokenizer_files:
        raise IngestionError(
            "The embedding tokenizer is unavailable."
        )

    # Resolve the active snapshot if multiple revisions exist.
    if len(tokenizer_files) > 1:
        reference = model_directory / "refs" / "main"

        if not reference.is_file():
            raise IngestionError(
                "Unable to identify the active tokenizer revision."
            )

        revision = reference.read_text(
            encoding="utf-8"
        ).strip()

        tokenizer_files = [
            path
            for path in tokenizer_files
            if path.parent.name == revision
        ]

        if len(tokenizer_files) != 1:
            raise IngestionError(
                "The active tokenizer revision is unavailable."
            )

    tokenizer = Tokenizer.from_file(
        str(tokenizer_files[0])
    )

    # Count the complete input before any truncation occurs.
    tokenizer.no_truncation()
    tokenizer.no_padding()

    return tokenizer


def count_tokens(text: str) -> int:
    """Count model tokens, including special tokens."""

    tokenizer = get_tokenizer()

    return len(
        tokenizer.encode(
            text,
            add_special_tokens=True,
        ).ids
    )


def create_token_safe_chunks(
    document: ExtractedDocument,
    token_counter: Callable[[str], int] = count_tokens,
    config: ChunkingSettings | None = None,
) -> tuple[TextChunk, ...]:
    """Generate chunks that fit the embedding model's input limit."""

    active_settings = config or ChunkingSettings()

    chunk_size = active_settings.chunk_size_words

    overlap = active_settings.chunk_overlap_words

    while True:

        current_config = ChunkingSettings(
            chunk_size_words=chunk_size,
            chunk_overlap_words=overlap,
        )

        chunks = chunk_document(
            document,
            current_config,
        )

        if not chunks:
            raise IngestionError(
                "The document contains no usable text chunks."
            )

        # Check every chunk before generating embeddings.
        within_limit = all(
            token_counter(chunk.text)
            <= MAX_EMBEDDING_TOKENS
            for chunk in chunks
        )

        if within_limit:
            return chunks

        # Stop if a single word still exceeds the token limit.
        if chunk_size == 1:
            raise IngestionError(
                "A text segment exceeds the embedding token limit."
            )

        # Retry with smaller windows and proportional overlap.
        chunk_size = max(
            1,
            chunk_size // 2,
        )

        overlap = min(
            overlap,
            chunk_size // 5,
        )


async def prepare_document(
    file_path: Path,
    provider: EmbeddingProvider | None = None,
    token_counter: Callable[[str], int] = count_tokens,
    config: ChunkingSettings | None = None,
) -> PreparedDocument:
    """Extract, chunk and embed a stored PDF."""

    # Stage 1. Extract text and preserve PDF page numbers.
    document = await extract_pdf_text_async(
        file_path
    )

    # Stage 2. Generate chunks and validate token limits.
    chunks = await asyncio.to_thread(
        create_token_safe_chunks,
        document,
        token_counter,
        config,
    )

    # Stage 3. Collect the text in its original chunk order.
    texts = [
        chunk.text
        for chunk in chunks
    ]

    # Stage 4. Generate and validate the embedding vectors.
    embeddings = await generate_document_embeddings(
        texts,
        provider=provider,
    )

    # Stage 5. Associate each vector with its original chunk.
    prepared_chunks = tuple(
        PreparedChunk(
            chunk_index=chunk.chunk_index,
            page_number=chunk.page_number,
            content=chunk.text,
            word_count=chunk.word_count,
            embedding=embedding,
        )
        for chunk, embedding in zip(
            chunks,
            embeddings,
            strict=True,
        )
    )

    return PreparedDocument(
        page_count=document.page_count,
        chunks=prepared_chunks,
    )