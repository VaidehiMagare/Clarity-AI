"""Tests for the ClarityAI document database model."""

import uuid

from sqlalchemy import CheckConstraint

from app.db.base import Base
from app.models.document import Document, DocumentStatus
from app.models.user import User


def test_document_model_registration():
    """Verify that SQLAlchemy registers the documents table."""

    assert Document.__tablename__ == "documents"

    assert "documents" in Base.metadata.tables
    assert "users" in Base.metadata.tables


def test_document_columns():
    """Verify the expected document metadata columns."""

    expected_columns = {
        "id",
        "user_id",
        "original_filename",
        "storage_filename",
        "file_size",
        "status",
        "page_count",
        "chunk_count",
        "error_message",
        "created_at",
        "updated_at",
    }

    assert set(Document.__table__.columns.keys()) == expected_columns


def test_document_ownership_foreign_key():
    """Verify that documents reference an existing user."""

    column = Document.__table__.c.user_id

    foreign_key = next(iter(column.foreign_keys))

    assert foreign_key.column is User.__table__.c.id
    assert foreign_key.ondelete == "CASCADE"
    assert column.nullable is False
    assert column.index is True


def test_document_status_values():
    """Verify all supported ingestion states."""

    expected_statuses = {
        "PENDING",
        "PROCESSING",
        "PROCESSED",
        "FAILED",
    }

    assert {status.value for status in DocumentStatus} == (
        expected_statuses
    )


def test_document_storage_filename_unique():
    """Verify unique internal filenames."""

    assert Document.__table__.c.storage_filename.unique is True

    # Different uploads may share the same original filename.
    assert not Document.__table__.c.original_filename.unique


def test_document_check_constraints():
    """Verify database-level metadata constraints."""

    constraints = {
        constraint.name
        for constraint in Document.__table__.constraints
        if isinstance(constraint, CheckConstraint)
    }

    assert "ck_documents_positive_file_size" in constraints
    assert "ck_documents_positive_page_count" in constraints
    assert "ck_documents_nonnegative_chunk_count" in constraints
    assert "document_status" in constraints


def test_document_object_creation():
    """Create a document object without inserting it into PostgreSQL."""

    owner_id = uuid.uuid4()

    document = Document(
        user_id=owner_id,
        original_filename="Requirements.pdf",
        storage_filename=f"{uuid.uuid4()}.pdf",
        file_size=102400,
        status=DocumentStatus.PENDING,
    )

    assert document.user_id == owner_id
    assert document.original_filename == "Requirements.pdf"
    assert document.storage_filename.endswith(".pdf")
    assert document.file_size == 102400
    assert document.status == DocumentStatus.PENDING


def test_document_database_defaults():
    """Verify that database-generated defaults are configured."""

    columns = Document.__table__.c

    assert columns.status.server_default is not None
    assert columns.chunk_count.server_default is not None
    assert columns.created_at.server_default is not None
    assert columns.updated_at.server_default is not None

    assert columns.page_count.nullable is True
    assert columns.error_message.nullable is True