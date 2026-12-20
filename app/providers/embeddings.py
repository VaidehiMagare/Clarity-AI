"""Embedding provider interface and local FastEmbed implementation."""

import asyncio
from collections.abc import Sequence
from threading import Lock
from typing import Protocol

from fastembed import TextEmbedding

from app.core.config import EmbeddingSettings


class EmbeddingProvider(Protocol):
    """Common interface for embedding implementations."""

    async def embed_documents(
        self,
        texts: Sequence[str],
    ) -> list[list[float]]:
        """Generate embeddings for document chunks."""

        ...

    async def embed_query(
        self,
        query: str,
    ) -> list[float]:
        """Generate an embedding for a search question."""

        ...


class FastEmbedProvider:
    """Generate embeddings locally using FastEmbed."""

    def __init__(
        self,
        settings: EmbeddingSettings | None = None,
    ) -> None:

        self.settings = settings or EmbeddingSettings()

        # Load the model lazily on the first embedding request.
        self._model: TextEmbedding | None = None

        # Serialize model loading and local inference.
        self._lock = Lock()

    def _load_model(self) -> TextEmbedding:
        """Initialize and reuse the embedding model."""

        if self._model is None:
            self._model = TextEmbedding(
                model_name=self.settings.embedding_model_name,
                cache_dir=str(
                    self.settings.embedding_cache_directory
                ),
            )

        return self._model

    def _embed_sync(
        self,
        texts: Sequence[str],
    ) -> list[list[float]]:
        """Run synchronous FastEmbed inference."""

        with self._lock:
            model = self._load_model()

            embeddings = model.embed(
                list(texts),
                batch_size=self.settings.embedding_batch_size,
            )

            # Fully consume the generator inside the worker thread.
            return [
                vector.tolist()
                for vector in embeddings
            ]

    async def embed_documents(
        self,
        texts: Sequence[str],
    ) -> list[list[float]]:
        """Generate document embeddings asynchronously."""

        if not texts:
            return []

        return await asyncio.to_thread(
            self._embed_sync,
            tuple(texts),
        )

    async def embed_query(
        self,
        query: str,
    ) -> list[float]:
        """Generate a retrieval-oriented query embedding."""

        # BGE recommends this instruction for retrieval queries.
        prepared_query = (
            "Represent this sentence for searching "
            "relevant passages: "
            + query.strip()
        )

        vectors = await self.embed_documents(
            [prepared_query]
        )

        if len(vectors) != 1:
            raise ValueError(
                "Expected exactly one query embedding."
            )

        return vectors[0]


# Reuse one provider instance throughout this backend process.
embedding_provider = FastEmbedProvider()


def get_embedding_provider() -> EmbeddingProvider:
    """Return the shared embedding provider."""

    return embedding_provider