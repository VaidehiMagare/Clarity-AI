"""Tests for grounded answer generation and citation validation."""

import json
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.core.config import RAGSettings
from app.services import rag
from app.services.context_selection import select_context
from app.services.rag import (
    FALLBACK_ANSWER,
    generate_rag_answer,
    validate_generated_answer,
)
from app.services.retrieval import RetrievedChunk
from app.services.version_resolution import VersionMode
from app.services.versioned_retrieval import (
    EligibleDocument,
    VersionedRetrieval,
)


def settings():
    return RAGSettings(
        _env_file=None,
        rag_min_similarity=0.49,
        rag_retrieval_limit=10,
        rag_max_context_chunks=6,
    )


def create_chunk(
    content="Employees receive 24 annual leaves.",
    similarity=0.85,
):
    return RetrievedChunk(
        chunk_id=uuid4(),
        document_id=uuid4(),
        filename="HR Policy.pdf",
        page_number=3,
        chunk_index=0,
        content=content,
        similarity=similarity,
    )


def create_context():
    return select_context(
        [create_chunk()],
        settings=settings(),
    )


def valid_response():
    return json.dumps({
        "claims": [
            {
                "text": "Employees receive 24 annual leaves.",
                "source_ids": [1],
            }
        ]
    })


def create_retrieval(chunks):
    return VersionedRetrieval(
        chunks=tuple(chunks),
        documents=tuple(
            EligibleDocument(
                document_id=chunk.document_id,
                version=None,
            )
            for chunk in chunks
        ),
    )


def test_valid_answer():
    result = validate_generated_answer(
        valid_response(),
        create_context(),
    )

    assert result.has_answer is True
    assert "24 annual leaves" in result.answer


def test_citation_marker():
    result = validate_generated_answer(
        valid_response(),
        create_context(),
    )

    assert "[1]" in result.answer


def test_citation_metadata():
    result = validate_generated_answer(
        valid_response(),
        create_context(),
    )

    citation = result.citations[0]

    assert citation.filename == "HR Policy.pdf"
    assert citation.page_number == 3
    assert citation.source_id == 1


def test_empty_claims_fallback():
    result = validate_generated_answer(
        '{"claims": []}',
        create_context(),
    )

    assert result.has_answer is False
    assert result.answer == FALLBACK_ANSWER
    assert result.citations == ()


def test_invalid_json():
    result = validate_generated_answer(
        "This is not JSON.",
        create_context(),
    )

    assert result.has_answer is False


@pytest.mark.parametrize(
    "source_ids",
    [
        [],
        [0],
        [-1],
        [99],
        [1, 99],
        ["1"],
        [True],
    ],
)
def test_invalid_source_ids(source_ids):
    raw = json.dumps({
        "claims": [
            {
                "text": "A generated answer.",
                "source_ids": source_ids,
            }
        ]
    })

    result = validate_generated_answer(
        raw,
        create_context(),
    )

    assert result.has_answer is False


def test_missing_citations():
    raw = json.dumps({
        "claims": [
            {
                "text": "An unsupported answer."
            }
        ]
    })

    result = validate_generated_answer(
        raw,
        create_context(),
    )

    assert result.has_answer is False


def test_duplicate_citations_removed():
    raw = json.dumps({
        "claims": [
            {
                "text": "Employees receive 24 annual leaves.",
                "source_ids": [1, 1],
            }
        ]
    })

    result = validate_generated_answer(
        raw,
        create_context(),
    )

    assert len(result.citations) == 1
    assert result.answer.count("[1]") == 1


def test_embedded_fake_citation_rejected():
    raw = json.dumps({
        "claims": [
            {
                "text": "Employees receive 24 leaves [99].",
                "source_ids": [1],
            }
        ]
    })

    result = validate_generated_answer(
        raw,
        create_context(),
    )

    assert result.has_answer is False


def test_duplicate_passage_sources_preserved():
    context = select_context(
        [create_chunk(), create_chunk()],
        settings=settings(),
    )

    result = validate_generated_answer(
        valid_response(),
        context,
    )

    assert len(result.citations) == 2


@pytest.mark.anyio
async def test_successful_rag_generation(monkeypatch):
    retrieval = create_retrieval(
        [create_chunk()]
    )

    monkeypatch.setattr(
        rag,
        "retrieve_versioned_chunks",
        AsyncMock(return_value=retrieval),
    )

    provider = AsyncMock()
    provider.generate.return_value = valid_response()

    result = await generate_rag_answer(
        db=AsyncMock(),
        user_id=uuid4(),
        query="How many annual leaves?",
        llm_provider=provider,
        settings=settings(),
    )

    assert result.has_answer is True
    assert len(result.citations) == 1

    provider.generate.assert_awaited_once()


@pytest.mark.anyio
async def test_empty_retrieval_skips_llm(monkeypatch):
    monkeypatch.setattr(
        rag,
        "retrieve_versioned_chunks",
        AsyncMock(
            return_value=create_retrieval([])
        ),
    )

    provider = AsyncMock()

    result = await generate_rag_answer(
        db=AsyncMock(),
        user_id=uuid4(),
        query="Leave policy",
        llm_provider=provider,
        settings=settings(),
    )

    assert result.has_answer is False

    provider.generate.assert_not_awaited()


@pytest.mark.anyio
async def test_low_similarity_skips_llm(monkeypatch):
    retrieval = create_retrieval([
        create_chunk(similarity=0.4662)
    ])

    monkeypatch.setattr(
        rag,
        "retrieve_versioned_chunks",
        AsyncMock(return_value=retrieval),
    )

    provider = AsyncMock()

    result = await generate_rag_answer(
        db=AsyncMock(),
        user_id=uuid4(),
        query="How do I prepare chocolate cake?",
        llm_provider=provider,
        settings=settings(),
    )

    assert result.has_answer is False

    provider.generate.assert_not_awaited()


@pytest.mark.anyio
async def test_incomplete_comparison_skips_llm(monkeypatch):
    chunk = create_chunk()

    retrieval = VersionedRetrieval(
        chunks=(chunk,),
        documents=(
            EligibleDocument(chunk.document_id, None),
            EligibleDocument(uuid4(), None),
        ),
    )

    monkeypatch.setattr(
        rag,
        "retrieve_versioned_chunks",
        AsyncMock(return_value=retrieval),
    )

    provider = AsyncMock()

    result = await generate_rag_answer(
        db=AsyncMock(),
        user_id=uuid4(),
        query="Compare both policies.",
        mode=VersionMode.COMPARE,
        llm_provider=provider,
        settings=settings(),
    )

    assert result.has_answer is False

    provider.generate.assert_not_awaited()


@pytest.mark.anyio
async def test_blank_question_rejected():
    with pytest.raises(ValueError):
        await generate_rag_answer(
            db=AsyncMock(),
            user_id=uuid4(),
            query="   ",
        )


@pytest.mark.anyio
async def test_oversized_question_rejected():
    with pytest.raises(ValueError):
        await generate_rag_answer(
            db=AsyncMock(),
            user_id=uuid4(),
            query="a" * 1001,
        )