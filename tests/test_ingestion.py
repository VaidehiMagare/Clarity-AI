"""Tests for the ClarityAI document ingestion pipeline."""

from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from app.core.config import ChunkingSettings

from app.services.embeddings import EmbeddingError

from app.services.ingestion import (
    IngestionError,
    PreparedChunk,
    PreparedDocument,
    create_token_safe_chunks,
    prepare_document,
)

from app.services.pdf_extractor import (
    ExtractedDocument,
    ExtractedPage,
    PDFExtractionError,
)


def generate_words(count: int) -> str:
    """Generate predictable text for chunking tests."""

    return " ".join(
        f"word{index}"
        for index in range(count)
    )


def create_document(*texts: str) -> ExtractedDocument:
    """Create temporary page-wise document data."""

    return ExtractedDocument(
        page_count=len(texts),
        pages=tuple(
            ExtractedPage(
                page_number=index,
                text=text,
            )
            for index, text in enumerate(
                texts,
                start=1,
            )
        ),
    )


def fake_token_counter(text: str) -> int:
    """Simulate two model tokens per word."""

    return len(text.split()) * 2


class FakeEmbeddingProvider:
    """Predictable embedding implementation for ingestion tests."""

    def __init__(self):
        self.calls = 0

    async def embed_documents(self, texts):
        self.calls += 1

        vectors = []

        for index, _ in enumerate(texts):
            vector = [0.0] * 384

            vector[index % 384] = 1.0

            vectors.append(vector)

        return vectors

    async def embed_query(self, query):
        return [1.0] * 384


def test_normal_chunk_size_preserved():
    document = create_document(
        generate_words(300)
    )

    config = ChunkingSettings(
        chunk_size_words=150,
        chunk_overlap_words=30,
    )

    chunks = create_token_safe_chunks(
        document,
        fake_token_counter,
        config,
    )

    assert len(chunks) == 3

    assert chunks[0].word_count == 150


def test_oversized_chunks_are_reduced():
    document = create_document(
        generate_words(300)
    )

    config = ChunkingSettings(
        chunk_size_words=150,
        chunk_overlap_words=30,
    )

    # Simulate five tokens per word.
    def dense_token_counter(text):
        return len(text.split()) * 5

    chunks = create_token_safe_chunks(
        document,
        dense_token_counter,
        config,
    )

    assert chunks[0].word_count == 75

    assert all(
        dense_token_counter(chunk.text) <= 512
        for chunk in chunks
    )


def test_exact_token_limit_allowed():
    document = create_document(
        "Example document"
    )

    chunks = create_token_safe_chunks(
        document,
        token_counter=lambda text: 512,
    )

    assert len(chunks) == 1


def test_unprocessable_word_rejected():
    document = create_document(
        "extremelylongword"
    )

    with pytest.raises(
        IngestionError,
        match="token limit",
    ):
        create_token_safe_chunks(
            document,
            token_counter=lambda text: 513,
        )


def test_empty_document_rejected():
    document = create_document("")

    with pytest.raises(
        IngestionError,
        match="no usable text",
    ):
        create_token_safe_chunks(
            document,
            fake_token_counter,
        )


def test_original_page_numbers_preserved():
    document = ExtractedDocument(
        page_count=4,
        pages=(
            ExtractedPage(
                page_number=1,
                text="Introduction",
            ),
            ExtractedPage(
                page_number=4,
                text="Company policy",
            ),
        ),
    )

    chunks = create_token_safe_chunks(
        document,
        fake_token_counter,
    )

    assert [
        chunk.page_number
        for chunk in chunks
    ] == [1, 4]


def test_reduced_chunks_preserve_all_words():
    text = generate_words(300)

    document = create_document(text)

    chunks = create_token_safe_chunks(
        document,
        token_counter=lambda value: (
            len(value.split()) * 5
        ),
        config=ChunkingSettings(
            chunk_size_words=150,
            chunk_overlap_words=30,
        ),
    )

    # The reduced configuration uses a 15-word overlap.
    reconstructed = chunks[0].text.split()

    for chunk in chunks[1:]:
        reconstructed.extend(
            chunk.text.split()[15:]
        )

    assert reconstructed == text.split()


@pytest.mark.anyio
async def test_successful_document_preparation():
    document = create_document(
        generate_words(300)
    )

    provider = FakeEmbeddingProvider()

    with patch(
        "app.services.ingestion.extract_pdf_text_async",
        new=AsyncMock(return_value=document),
    ):
        result = await prepare_document(
            Path("example.pdf"),
            provider=provider,
            token_counter=fake_token_counter,
            config=ChunkingSettings(
                chunk_size_words=150,
                chunk_overlap_words=30,
            ),
        )

    assert isinstance(result, PreparedDocument)

    assert result.page_count == 1

    assert result.chunk_count == 3

    assert provider.calls == 1


@pytest.mark.anyio
async def test_embedding_dimensions():
    document = create_document(
        "Company leave policy"
    )

    provider = FakeEmbeddingProvider()

    with patch(
        "app.services.ingestion.extract_pdf_text_async",
        new=AsyncMock(return_value=document),
    ):
        result = await prepare_document(
            Path("example.pdf"),
            provider=provider,
            token_counter=fake_token_counter,
        )

    assert isinstance(
        result.chunks[0],
        PreparedChunk,
    )

    assert len(result.chunks[0].embedding) == 384


@pytest.mark.anyio
async def test_chunk_embedding_alignment():
    document = create_document(
        "First page content",
        "Second page content",
        "Third page content",
    )

    provider = FakeEmbeddingProvider()

    with patch(
        "app.services.ingestion.extract_pdf_text_async",
        new=AsyncMock(return_value=document),
    ):
        result = await prepare_document(
            Path("example.pdf"),
            provider=provider,
            token_counter=fake_token_counter,
        )

    for index, chunk in enumerate(result.chunks):

        assert chunk.chunk_index == index

        assert chunk.page_number == index + 1

        assert chunk.embedding[index] == 1.0

    assert result.chunks[0].content == "First page content"

    assert result.chunks[1].content == "Second page content"


@pytest.mark.anyio
async def test_extraction_failure_stops_ingestion():
    provider = FakeEmbeddingProvider()

    with patch(
        "app.services.ingestion.extract_pdf_text_async",
        new=AsyncMock(
            side_effect=PDFExtractionError(
                "Unable to extract PDF."
            )
        ),
    ):
        with pytest.raises(PDFExtractionError):
            await prepare_document(
                Path("invalid.pdf"),
                provider=provider,
                token_counter=fake_token_counter,
            )

    assert provider.calls == 0


@pytest.mark.anyio
async def test_invalid_embeddings_stop_ingestion():
    class InvalidProvider(FakeEmbeddingProvider):

        async def embed_documents(self, texts):
            return [
                [1.0] * 128
                for _ in texts
            ]

    document = create_document(
        "Company policy"
    )

    with patch(
        "app.services.ingestion.extract_pdf_text_async",
        new=AsyncMock(return_value=document),
    ):
        with pytest.raises(EmbeddingError):
            await prepare_document(
                Path("example.pdf"),
                provider=InvalidProvider(),
                token_counter=fake_token_counter,
            )


@pytest.mark.anyio
async def test_token_failure_prevents_embedding():
    document = create_document(
        "unusableword"
    )

    provider = FakeEmbeddingProvider()

    with patch(
        "app.services.ingestion.extract_pdf_text_async",
        new=AsyncMock(return_value=document),
    ):
        with pytest.raises(IngestionError):
            await prepare_document(
                Path("example.pdf"),
                provider=provider,
                token_counter=lambda text: 600,
            )

    assert provider.calls == 0