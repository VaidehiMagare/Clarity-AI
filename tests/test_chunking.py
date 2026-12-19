"""Tests for page-aware document chunking."""

import pytest

from app.core.config import ChunkingSettings

from app.services.chunking import (
    TextChunk,
    chunk_document,
    chunk_document_async,
    split_page_text,
)

from app.services.pdf_extractor import (
    ExtractedDocument,
    ExtractedPage,
)


def generate_words(count: int) -> str:
    """Generate predictable words for chunk boundary tests."""

    return " ".join(
        f"word{number}"
        for number in range(1, count + 1)
    )


def create_document(*texts: str) -> ExtractedDocument:
    """Create an extracted document without reading a PDF."""

    pages = tuple(
        ExtractedPage(
            page_number=number,
            text=text,
        )
        for number, text in enumerate(
            texts,
            start=1,
        )
    )

    return ExtractedDocument(
        page_count=len(texts),
        pages=pages,
    )


def test_short_text_creates_single_chunk():
    text = generate_words(20)

    chunks = split_page_text(
        text,
        chunk_size=150,
        overlap=30,
    )

    assert len(chunks) == 1
    assert chunks[0] == text


def test_exact_chunk_size():
    text = generate_words(150)

    chunks = split_page_text(
        text,
        chunk_size=150,
        overlap=30,
    )

    assert len(chunks) == 1
    assert len(chunks[0].split()) == 150


def test_multiple_chunks():
    text = generate_words(500)

    chunks = split_page_text(
        text,
        chunk_size=150,
        overlap=30,
    )

    assert len(chunks) == 4

    assert [
        len(chunk.split())
        for chunk in chunks
    ] == [150, 150, 150, 140]


def test_overlap_preserved():
    text = generate_words(300)

    chunks = split_page_text(
        text,
        chunk_size=150,
        overlap=30,
    )

    first_chunk = chunks[0].split()
    second_chunk = chunks[1].split()

    # Last 30 words must match the next chunk's first 30.
    assert first_chunk[-30:] == second_chunk[:30]


def test_no_overlap():
    text = generate_words(300)

    chunks = split_page_text(
        text,
        chunk_size=100,
        overlap=0,
    )

    assert len(chunks) == 3

    assert chunks[0].split()[-1] == "word100"

    assert chunks[1].split()[0] == "word101"


def test_empty_text():
    chunks = split_page_text(
        "",
        chunk_size=150,
        overlap=30,
    )

    assert chunks == []


def test_whitespace_only_text():
    chunks = split_page_text(
        "   \n\t  ",
        chunk_size=150,
        overlap=30,
    )

    assert chunks == []


def test_invalid_chunk_size():
    with pytest.raises(ValueError):
        split_page_text(
            "Example",
            chunk_size=0,
            overlap=0,
        )


def test_negative_overlap():
    with pytest.raises(ValueError):
        split_page_text(
            "Example",
            chunk_size=150,
            overlap=-1,
        )


def test_overlap_equal_to_chunk_size():
    with pytest.raises(ValueError):
        split_page_text(
            "Example",
            chunk_size=150,
            overlap=150,
        )


def test_overlap_greater_than_chunk_size():
    with pytest.raises(ValueError):
        split_page_text(
            "Example",
            chunk_size=150,
            overlap=200,
        )


def test_no_words_lost():
    text = generate_words(500)

    chunks = split_page_text(
        text,
        chunk_size=150,
        overlap=30,
    )

    # Reconstruct the original words without repeated overlap.
    reconstructed = chunks[0].split()

    for chunk in chunks[1:]:
        reconstructed.extend(
            chunk.split()[30:]
        )

    assert reconstructed == text.split()


def test_paragraph_formatting_preserved():
    text = "Company policy\n\nAnnual leave guidelines."

    chunks = split_page_text(
        text,
        chunk_size=150,
        overlap=30,
    )

    assert chunks[0] == text


def test_preserve_page_numbers():
    document = ExtractedDocument(
        page_count=5,
        pages=(
            ExtractedPage(
                page_number=1,
                text="Introduction",
            ),
            ExtractedPage(
                page_number=3,
                text="Employee benefits",
            ),
            ExtractedPage(
                page_number=5,
                text="Conclusion",
            ),
        ),
    )

    chunks = chunk_document(document)

    assert [
        chunk.page_number
        for chunk in chunks
    ] == [1, 3, 5]


def test_continuous_chunk_indexes():
    document = create_document(
        generate_words(300),
        generate_words(100),
        generate_words(200),
    )

    config = ChunkingSettings(
        chunk_size_words=150,
        chunk_overlap_words=30,
    )

    chunks = chunk_document(
        document,
        config,
    )

    assert len(chunks) == 6

    assert [
        chunk.chunk_index
        for chunk in chunks
    ] == [0, 1, 2, 3, 4, 5]

    assert [
        chunk.page_number
        for chunk in chunks
    ] == [1, 1, 1, 2, 3, 3]


def test_chunk_word_count():
    document = create_document(
        "Employees receive twenty annual leaves."
    )

    chunks = chunk_document(document)

    assert chunks[0].word_count == 5


def test_chunk_type():
    document = create_document(
        "Document intelligence assistant."
    )

    chunks = chunk_document(document)

    assert isinstance(chunks, tuple)
    assert isinstance(chunks[0], TextChunk)


def test_custom_chunk_configuration():
    document = create_document(
        generate_words(100)
    )

    config = ChunkingSettings(
        chunk_size_words=40,
        chunk_overlap_words=10,
    )

    chunks = chunk_document(
        document,
        config,
    )

    assert len(chunks) == 3

    assert [
        chunk.word_count
        for chunk in chunks
    ] == [40, 40, 40]


def test_no_cross_page_content():
    document = create_document(
        "First page content",
        "Second page content",
    )

    chunks = chunk_document(document)

    assert len(chunks) == 2

    assert chunks[0].text == "First page content"

    assert chunks[1].text == "Second page content"


@pytest.mark.anyio
async def test_async_document_chunking():
    document = create_document(
        generate_words(300)
    )

    config = ChunkingSettings(
        chunk_size_words=150,
        chunk_overlap_words=30,
    )

    chunks = await chunk_document_async(
        document,
        config,
    )

    assert len(chunks) == 3

    assert chunks[0].chunk_index == 0

    assert chunks[-1].chunk_index == 2