"""SQLAlchemy model for document chunks and vector embeddings."""

import uuid
from datetime import datetime

from pgvector.sqlalchemy import Vector

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Integer,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)

from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


# BAAI/bge-small-en-v1.5 produces 384-dimensional embeddings.
EMBEDDING_DIMENSION = 384


class DocumentChunk(Base):
    """An independently searchable section of an uploaded PDF."""

    __tablename__ = "document_chunks"

    __table_args__ = (
        # Ensure that the chunk and its document share an owner.
        ForeignKeyConstraint(
            ["document_id", "user_id"],
            ["documents.id", "documents.user_id"],
            name="fk_document_chunks_document_owner",
            ondelete="CASCADE",
        ),

        # Prevent duplicate chunk positions within one document.
        UniqueConstraint(
            "document_id",
            "chunk_index",
            name="uq_document_chunks_document_index",
        ),

        # Chunk indexes start at zero.
        CheckConstraint(
            "chunk_index >= 0",
            name="ck_document_chunks_nonnegative_index",
        ),

        # Original PDF page numbers start at one.
        CheckConstraint(
            "page_number > 0",
            name="ck_document_chunks_positive_page",
        ),

        # Every chunk must contain at least one word.
        CheckConstraint(
            "word_count > 0",
            name="ck_document_chunks_positive_word_count",
        ),

        # Prevent empty or whitespace-only content.
        CheckConstraint(
            "content ~ '[^[:space:]]'",
            name="ck_document_chunks_nonempty_content",
        ),
    )

    # Unique identifier for this chunk.
    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    # Parent document reference.
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        nullable=False,
    )

    # Ownership information used by PostgreSQL RLS.
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        nullable=False,
        index=True,
    )

    # Sequential position within the document.
    chunk_index: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    # Original PDF page number used for citations.
    page_number: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    # Text supplied to embedding and retrieval services.
    content: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    # Number of words in the chunk.
    word_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    # Numerical representation used for semantic search.
    embedding: Mapped[list[float]] = mapped_column(
        Vector(EMBEDDING_DIMENSION),
        nullable=False,
    )

    # PostgreSQL generates the creation timestamp.
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )