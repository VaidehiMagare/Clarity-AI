"""Tests for document version model definitions."""

from datetime import date
from uuid import uuid4

from sqlalchemy import (
    CheckConstraint,
    Date,
    ForeignKeyConstraint,
    Integer,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable

from app.db.base import Base
from app.models import (
    DocumentUpdateType,
    DocumentVersion,
)


def test_version_table_registered():
    assert "document_versions" in Base.metadata.tables


def test_version_table_name():
    assert DocumentVersion.__tablename__ == "document_versions"


def test_version_primary_key():
    table = DocumentVersion.__table__

    assert list(table.primary_key.columns.keys()) == [
        "document_id"
    ]


def test_version_columns():
    columns = DocumentVersion.__table__.columns

    assert set(columns.keys()) == {
        "document_id",
        "user_id",
        "family_id",
        "version_number",
        "previous_version_number",
        "update_type",
        "effective_from",
        "effective_to",
        "created_at",
    }


def test_uuid_columns():
    columns = DocumentVersion.__table__.columns

    assert isinstance(columns.document_id.type, Uuid)
    assert isinstance(columns.user_id.type, Uuid)
    assert isinstance(columns.family_id.type, Uuid)


def test_version_number_type():
    columns = DocumentVersion.__table__.columns

    assert isinstance(columns.version_number.type, Integer)
    assert isinstance(columns.previous_version_number.type, Integer)


def test_effective_date_types():
    columns = DocumentVersion.__table__.columns

    assert isinstance(columns.effective_from.type, Date)
    assert isinstance(columns.effective_to.type, Date)


def test_mandatory_fields():
    columns = DocumentVersion.__table__.columns

    assert columns.document_id.nullable is False
    assert columns.user_id.nullable is False
    assert columns.family_id.nullable is False
    assert columns.version_number.nullable is False
    assert columns.update_type.nullable is False
    assert columns.effective_from.nullable is False


def test_optional_fields():
    columns = DocumentVersion.__table__.columns

    assert columns.effective_to.nullable is True
    assert columns.previous_version_number.nullable is True


def test_update_types():
    assert set(DocumentUpdateType) == {
        "ORIGINAL",
        "REPLACEMENT",
        "AMENDMENT",
    }


def test_document_owner_foreign_key():
    constraints = DocumentVersion.__table__.constraints

    assert any(
        isinstance(item, ForeignKeyConstraint)
        and item.name == "fk_document_versions_document_owner"
        and item.ondelete == "CASCADE"
        for item in constraints
    )


def test_previous_version_foreign_key():
    constraints = DocumentVersion.__table__.constraints

    assert any(
        isinstance(item, ForeignKeyConstraint)
        and item.name == "fk_document_versions_previous_version"
        and item.ondelete == "NO ACTION"
        for item in constraints
    )


def test_unique_version_number():
    constraints = DocumentVersion.__table__.constraints

    assert any(
        isinstance(item, UniqueConstraint)
        and item.name == "uq_document_versions_family_number"
        for item in constraints
    )


def test_positive_version_constraint():
    constraints = DocumentVersion.__table__.constraints

    assert any(
        isinstance(item, CheckConstraint)
        and item.name == "ck_document_versions_positive_number"
        for item in constraints
    )


def test_effective_date_constraint():
    constraints = DocumentVersion.__table__.constraints

    assert any(
        isinstance(item, CheckConstraint)
        and item.name == "ck_document_versions_valid_dates"
        for item in constraints
    )


def test_version_sequence_constraint():
    constraints = DocumentVersion.__table__.constraints

    assert any(
        isinstance(item, CheckConstraint)
        and item.name == "ck_document_versions_valid_sequence"
        for item in constraints
    )


def test_version_lookup_index():
    indexes = DocumentVersion.__table__.indexes

    assert any(
        item.name == "ix_document_versions_owner_family_date"
        for item in indexes
    )


def test_original_document_creation():
    version = DocumentVersion(
        document_id=uuid4(),
        user_id=uuid4(),
        family_id=uuid4(),
        version_number=1,
        previous_version_number=None,
        update_type=DocumentUpdateType.ORIGINAL,
        effective_from=date(2024, 1, 1),
    )

    assert version.version_number == 1
    assert version.previous_version_number is None


def test_replacement_document_creation():
    version = DocumentVersion(
        document_id=uuid4(),
        user_id=uuid4(),
        family_id=uuid4(),
        version_number=2,
        previous_version_number=1,
        update_type=DocumentUpdateType.REPLACEMENT,
        effective_from=date(2025, 1, 1),
    )

    assert version.version_number == 2
    assert version.previous_version_number == 1


def test_amendment_document_creation():
    version = DocumentVersion(
        document_id=uuid4(),
        user_id=uuid4(),
        family_id=uuid4(),
        version_number=3,
        previous_version_number=2,
        update_type=DocumentUpdateType.AMENDMENT,
        effective_from=date(2026, 1, 1),
    )

    assert version.update_type == DocumentUpdateType.AMENDMENT


def test_postgresql_table_compilation():
    statement = str(
        CreateTable(
            DocumentVersion.__table__
        ).compile(
            dialect=postgresql.dialect()
        )
    )

    assert "CREATE TABLE document_versions" in statement
    assert "UUID" in statement
    assert "effective_from DATE" in statement
    assert "FOREIGN KEY" in statement