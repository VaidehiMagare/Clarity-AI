"""Tests for the DocumentChunk SQLAlchemy model."""

from sqlalchemy import (
    CheckConstraint,
    ForeignKeyConstraint,
    UniqueConstraint,
)

from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable

from app.db.base import Base

from app.models import (
    Document,
    DocumentChunk,
)

from app.models.document_chunk import EMBEDDING_DIMENSION


def test_chunk_table_name():
    assert DocumentChunk.__tablename__ == "document_chunks"


def test_chunk_model_registration():
    assert "document_chunks" in Base.metadata.tables

    assert (
        Base.metadata.tables["document_chunks"]
        is DocumentChunk.__table__
    )


def test_chunk_columns():
    expected_columns = {
        "id",
        "document_id",
        "user_id",
        "chunk_index",
        "page_number",
        "content",
        "word_count",
        "embedding",
        "created_at",
    }

    actual_columns = set(
        DocumentChunk.__table__.columns.keys()
    )

    assert actual_columns == expected_columns


def test_chunk_primary_key():
    table = DocumentChunk.__table__

    assert table.c.id.primary_key

    assert not table.c.id.nullable


def test_required_chunk_fields():
    table = DocumentChunk.__table__

    for column in table.columns:
        assert not column.nullable


def test_embedding_dimension():
    assert EMBEDDING_DIMENSION == 384

    embedding_column = DocumentChunk.__table__.c.embedding

    assert str(embedding_column.type) == "VECTOR(384)"


def test_chunk_owner_foreign_key():
    constraints = [
        constraint
        for constraint in DocumentChunk.__table__.constraints
        if isinstance(
            constraint,
            ForeignKeyConstraint,
        )
    ]

    assert len(constraints) == 1

    foreign_key = constraints[0]

    assert list(foreign_key.column_keys) == [
        "document_id",
        "user_id",
    ]

    referenced_columns = [
        element.target_fullname
        for element in foreign_key.elements
    ]

    assert referenced_columns == [
        "documents.id",
        "documents.user_id",
    ]


def test_cascading_document_deletion():
    foreign_key = next(
        iter(
            DocumentChunk.__table__.foreign_key_constraints
        )
    )

    assert foreign_key.ondelete == "CASCADE"


def test_unique_chunk_position():
    constraints = [
        constraint
        for constraint in DocumentChunk.__table__.constraints
        if isinstance(
            constraint,
            UniqueConstraint,
        )
    ]

    assert any(
        list(constraint.columns.keys())
        == ["document_id", "chunk_index"]
        for constraint in constraints
    )


def test_parent_document_ownership_constraint():
    constraints = [
        constraint
        for constraint in Document.__table__.constraints
        if isinstance(
            constraint,
            UniqueConstraint,
        )
    ]

    assert any(
        list(constraint.columns.keys())
        == ["id", "user_id"]
        for constraint in constraints
    )


def test_chunk_check_constraints():
    constraint_names = {
        constraint.name
        for constraint in DocumentChunk.__table__.constraints
        if isinstance(
            constraint,
            CheckConstraint,
        )
    }

    expected_constraints = {
        "ck_document_chunks_nonnegative_index",
        "ck_document_chunks_positive_page",
        "ck_document_chunks_positive_word_count",
        "ck_document_chunks_nonempty_content",
    }

    assert expected_constraints.issubset(
        constraint_names
    )


def test_chunk_user_index():
    indexes = DocumentChunk.__table__.indexes

    assert any(
        list(index.columns.keys()) == ["user_id"]
        for index in indexes
    )


def test_chunk_creation_timestamp():
    column = DocumentChunk.__table__.c.created_at

    assert column.server_default is not None

    assert column.type.timezone is True


def test_postgresql_table_compilation():
    statement = CreateTable(
        DocumentChunk.__table__
    )

    sql = str(
        statement.compile(
            dialect=postgresql.dialect()
        )
    )

    assert "CREATE TABLE document_chunks" in sql

    assert "VECTOR(384)" in sql

    assert "ON DELETE CASCADE" in sql

    assert "PRIMARY KEY" in sql