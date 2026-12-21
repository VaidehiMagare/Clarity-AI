"""Tests for RAG context selection and passage deduplication."""

from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.core.config import RAGSettings
from app.services.context_selection import (
    ContextPassage,
    PassageSource,
    SelectedContext,
    normalize_passage,
    select_context,
)
from app.services.retrieval import RetrievedChunk


def create_settings(**overrides):
    """Create predictable RAG settings for testing."""

    values = {
        "rag_min_similarity": 0.49,
        "rag_retrieval_limit": 10,
        "rag_max_context_chunks": 6,
    }

    values.update(overrides)

    return RAGSettings(
        _env_file=None,
        **values,
    )


def create_chunk(
    content="Employees receive 20 annual leaves.",
    similarity=0.80,
    filename="policy.pdf",
    page_number=1,
    chunk_index=0,
    document_id=None,
):
    """Create an artificial retrieval result."""

    return RetrievedChunk(
        chunk_id=uuid4(),
        document_id=document_id or uuid4(),
        filename=filename,
        page_number=page_number,
        chunk_index=chunk_index,
        content=content,
        similarity=similarity,
    )


def select(chunks, **overrides):
    """Run context selection with isolated settings."""

    return select_context(
        chunks,
        settings=create_settings(**overrides),
    )


def test_empty_retrieval():
    result = select([])

    assert result.has_context is False
    assert result.passage_count == 0
    assert result.highest_similarity is None


def test_valid_context():
    result = select([create_chunk()])

    assert result.has_context is True
    assert result.passage_count == 1


def test_result_type():
    result = select([create_chunk()])

    assert isinstance(result, SelectedContext)
    assert isinstance(result.passages[0], ContextPassage)
    assert isinstance(
        result.passages[0].sources[0],
        PassageSource,
    )


def test_low_similarity_rejected():
    result = select([
        create_chunk(similarity=0.4662)
    ])

    assert result.has_context is False
    assert result.highest_similarity == pytest.approx(0.4662)


def test_unrelated_question_rejected():
    result = select([
        create_chunk(similarity=0.4535),
        create_chunk(similarity=0.4105),
    ])

    assert result.has_context is False


def test_exact_threshold_accepted():
    result = select([
        create_chunk(similarity=0.49)
    ])

    assert result.has_context is True


def test_professional_experience_score_accepted():
    result = select([
        create_chunk(similarity=0.5101)
    ])

    assert result.has_context is True


def test_supporting_passages_preserved():
    result = select([
        create_chunk(
            content="Professional work experience.",
            similarity=0.5101,
        ),
        create_chunk(
            content="Internship at DynPro.",
            similarity=0.4746,
        ),
    ])

    assert result.passage_count == 2


def test_duplicate_passages_removed():
    result = select([
        create_chunk(),
        create_chunk(),
    ])

    assert result.passage_count == 1


def test_duplicate_sources_preserved():
    result = select([
        create_chunk(filename="policy-2024.pdf"),
        create_chunk(filename="policy-2025.pdf"),
    ])

    sources = result.passages[0].sources

    assert len(sources) == 2

    assert {source.filename for source in sources} == {
        "policy-2024.pdf",
        "policy-2025.pdf",
    }


def test_repeated_chunk_id_not_duplicated():
    chunk = create_chunk()

    result = select([chunk, chunk])

    assert result.passage_count == 1
    assert len(result.passages[0].sources) == 1


def test_whitespace_duplicates_removed():
    result = select([
        create_chunk(content="Annual leave policy"),
        create_chunk(content="Annual   leave\npolicy"),
    ])

    assert result.passage_count == 1


def test_updated_policy_preserved():
    result = select([
        create_chunk(
            content="Employees receive 20 annual leaves.",
            filename="policy-2024.pdf",
        ),
        create_chunk(
            content="Employees receive 24 annual leaves.",
            filename="policy-2026.pdf",
        ),
    ])

    assert result.passage_count == 2


def test_same_filename_different_content():
    result = select([
        create_chunk(
            content="Original company requirements.",
            filename="requirements.pdf",
        ),
        create_chunk(
            content="Updated company requirements.",
            filename="requirements.pdf",
        ),
    ])

    assert result.passage_count == 2


def test_highest_duplicate_score_preserved():
    result = select([
        create_chunk(similarity=0.60),
        create_chunk(similarity=0.90),
    ])

    assert result.passage_count == 1
    assert result.passages[0].similarity == 0.90


def test_context_sorted_by_similarity():
    result = select([
        create_chunk(content="First", similarity=0.60),
        create_chunk(content="Second", similarity=0.90),
        create_chunk(content="Third", similarity=0.75),
    ])

    scores = [
        passage.similarity
        for passage in result.passages
    ]

    assert scores == [0.90, 0.75, 0.60]


def test_maximum_context_limit():
    chunks = [
        create_chunk(content=f"Passage {index}")
        for index in range(10)
    ]

    result = select(chunks)

    assert result.passage_count == 6


def test_custom_context_limit():
    chunks = [
        create_chunk(content=f"Passage {index}")
        for index in range(8)
    ]

    result = select(
        chunks,
        rag_max_context_chunks=3,
    )

    assert result.passage_count == 3


def test_page_numbers_preserved():
    result = select([
        create_chunk(page_number=7)
    ])

    assert result.passages[0].sources[0].page_number == 7


def test_document_identity_preserved():
    document_id = uuid4()

    result = select([
        create_chunk(document_id=document_id)
    ])

    assert (
        result.passages[0].sources[0].document_id
        == document_id
    )


def test_empty_passage_excluded():
    result = select([
        create_chunk(content="   ")
    ])

    assert result.has_context is False


def test_whitespace_normalization():
    assert normalize_passage(
        "  Company   leave\npolicy  "
    ) == "Company leave policy"


@pytest.mark.parametrize(
    "score",
    [
        float("nan"),
        float("inf"),
        float("-inf"),
    ],
)
def test_invalid_similarity_excluded(score):
    result = select([
        create_chunk(similarity=score)
    ])

    assert result.has_context is False


@pytest.mark.parametrize(
    "overrides",
    [
        {"rag_min_similarity": -0.1},
        {"rag_min_similarity": 1.1},
        {"rag_retrieval_limit": 0},
        {"rag_retrieval_limit": 21},
        {"rag_max_context_chunks": 0},
        {
            "rag_retrieval_limit": 5,
            "rag_max_context_chunks": 6,
        },
    ],
)
def test_invalid_rag_settings(overrides):
    with pytest.raises(ValidationError):
        create_settings(**overrides)