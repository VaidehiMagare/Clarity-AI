"""Embedding service tests without real AI inference."""

from unittest.mock import patch

import numpy as np
import pytest

from app.providers.embeddings import (
    FastEmbedProvider,
    get_embedding_provider,
)

from app.services.embeddings import (
    EmbeddingError,
    generate_document_embeddings,
    generate_query_embedding,
    validate_embedding,
)


def make_vector(position=0):
    """Create a predictable 384-dimensional vector."""

    vector = [0.0] * 384

    vector[position] = 1.0

    return vector


class FakeEmbeddingProvider:
    """Predictable embedding provider for automated tests."""

    def __init__(self):
        self.document_calls = 0
        self.query_calls = 0

    async def embed_documents(self, texts):
        self.document_calls += 1

        return [
            make_vector(index % 384)
            for index, _ in enumerate(texts)
        ]

    async def embed_query(self, query):
        self.query_calls += 1

        return make_vector()


def test_valid_embedding():
    validate_embedding(make_vector())


def test_incorrect_embedding_dimension():
    with pytest.raises(
        EmbeddingError,
        match="384",
    ):
        validate_embedding([1.0] * 128)


def test_empty_embedding():
    with pytest.raises(EmbeddingError):
        validate_embedding([])


def test_zero_embedding():
    with pytest.raises(
        EmbeddingError,
        match="zero vector",
    ):
        validate_embedding([0.0] * 384)


def test_nan_embedding():
    vector = make_vector()

    vector[5] = float("nan")

    with pytest.raises(
        EmbeddingError,
        match="non-finite",
    ):
        validate_embedding(vector)


def test_infinite_embedding():
    vector = make_vector()

    vector[5] = float("inf")

    with pytest.raises(
        EmbeddingError,
        match="non-finite",
    ):
        validate_embedding(vector)


@pytest.mark.anyio
async def test_document_embedding_generation():
    provider = FakeEmbeddingProvider()

    vectors = await generate_document_embeddings(
        [
            "Company leave policy",
            "Remote work guidelines",
            "Employee benefits",
        ],
        provider=provider,
    )

    assert len(vectors) == 3

    assert all(
        len(vector) == 384
        for vector in vectors
    )

    assert provider.document_calls == 1


@pytest.mark.anyio
async def test_embedding_order_preserved():
    provider = FakeEmbeddingProvider()

    vectors = await generate_document_embeddings(
        [
            "First chunk",
            "Second chunk",
            "Third chunk",
        ],
        provider=provider,
    )

    assert vectors[0] == make_vector(0)
    assert vectors[1] == make_vector(1)
    assert vectors[2] == make_vector(2)


@pytest.mark.anyio
async def test_empty_document_list():
    provider = FakeEmbeddingProvider()

    vectors = await generate_document_embeddings(
        [],
        provider=provider,
    )

    assert vectors == []

    assert provider.document_calls == 0


@pytest.mark.anyio
async def test_blank_document_chunk():
    provider = FakeEmbeddingProvider()

    with pytest.raises(EmbeddingError):
        await generate_document_embeddings(
            ["Valid chunk", "   "],
            provider=provider,
        )

    assert provider.document_calls == 0


@pytest.mark.anyio
async def test_single_string_rejected():
    provider = FakeEmbeddingProvider()

    with pytest.raises(EmbeddingError):
        await generate_document_embeddings(
            "This should be a list.",
            provider=provider,
        )


@pytest.mark.anyio
async def test_query_embedding():
    provider = FakeEmbeddingProvider()

    vector = await generate_query_embedding(
        "What is the leave policy?",
        provider=provider,
    )

    assert len(vector) == 384

    assert provider.query_calls == 1


@pytest.mark.anyio
async def test_empty_query_rejected():
    provider = FakeEmbeddingProvider()

    with pytest.raises(EmbeddingError):
        await generate_query_embedding(
            "   ",
            provider=provider,
        )

    assert provider.query_calls == 0


@pytest.mark.anyio
async def test_embedding_count_mismatch():
    class IncorrectCountProvider(FakeEmbeddingProvider):

        async def embed_documents(self, texts):
            return [make_vector()]

    with pytest.raises(
        EmbeddingError,
        match="count",
    ):
        await generate_document_embeddings(
            ["First chunk", "Second chunk"],
            provider=IncorrectCountProvider(),
        )


@pytest.mark.anyio
async def test_invalid_provider_dimensions():
    class InvalidProvider(FakeEmbeddingProvider):

        async def embed_query(self, query):
            return [1.0] * 128

    with pytest.raises(
        EmbeddingError,
        match="384",
    ):
        await generate_query_embedding(
            "Example question",
            provider=InvalidProvider(),
        )


def test_shared_provider_instance():
    first = get_embedding_provider()

    second = get_embedding_provider()

    assert first is second


@pytest.mark.anyio
async def test_model_loaded_only_once():
    with patch(
        "app.providers.embeddings.TextEmbedding"
    ) as mock_model:

        mock_model.return_value.embed.side_effect = (
            lambda texts, batch_size: iter(
                [
                    np.array(make_vector())
                    for _ in texts
                ]
            )
        )

        provider = FastEmbedProvider()

        await provider.embed_documents(
            ["First document"]
        )

        await provider.embed_documents(
            ["Second document"]
        )

        assert mock_model.call_count == 1


@pytest.mark.anyio
async def test_query_instruction_applied():
    with patch(
        "app.providers.embeddings.TextEmbedding"
    ) as mock_model:

        mock_model.return_value.embed.return_value = iter(
            [np.array(make_vector())]
        )

        provider = FastEmbedProvider()

        await provider.embed_query(
            "What is the leave policy?"
        )

        submitted_texts = (
            mock_model.return_value.embed.call_args.args[0]
        )

        assert submitted_texts == [
            "Represent this sentence for searching "
            "relevant passages: What is the leave policy?"
        ]