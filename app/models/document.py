"""SQLAlchemy model for uploaded PDF documents."""

import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class DocumentStatus(StrEnum):
    """Supported document ingestion states."""

    PENDING = "PENDING"
    PROCESSING = "PROCESSING"
    PROCESSED = "PROCESSED"
    FAILED = "FAILED"


class Document(Base):
    """Metadata and ownership of an uploaded PDF."""

    __tablename__ = "documents"

    __table_args__ = (
        # Allow chunks to reference a document and its owner together.
        UniqueConstraint(
            "id",
            "user_id",
            name="uq_documents_id_user_id",
        ),
        CheckConstraint(
            "file_size > 0",
            name="ck_documents_positive_file_size",
        ),
        CheckConstraint(
            "page_count IS NULL OR page_count > 0",
            name="ck_documents_positive_page_count",
        ),
        CheckConstraint(
            "chunk_count >= 0",
            name="ck_documents_nonnegative_chunk_count",
        ),
    )

    # Unique identifier for each uploaded document.
    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    # Associate the document with its authenticated owner.
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    # Preserve the filename provided during upload.
    original_filename: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    # Store a unique internal filename to prevent overwrites.
    storage_filename: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        unique=True,
    )

    # File size in bytes.
    file_size: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
    )

    # Restrict document status to the four supported values.
    status: Mapped[DocumentStatus] = mapped_column(
        Enum(
            DocumentStatus,
            name="document_status",
            native_enum=False,
            create_constraint=True,
            validate_strings=True,
            length=20,
        ),
        nullable=False,
        server_default=text("'PENDING'"),
    )

    # Available after PDF parsing.
    page_count: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    # Track the number of generated text chunks.
    chunk_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        server_default=text("0"),
    )

    # Store a safe failure description if ingestion fails.
    error_message: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )