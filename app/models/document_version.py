"""Document version metadata for time-aware retrieval."""

import uuid
from datetime import date, datetime
from enum import StrEnum

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    ForeignKeyConstraint,
    Index,
    Integer,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class DocumentUpdateType(StrEnum):
    """Describe how a document relates to earlier versions."""

    ORIGINAL = "ORIGINAL"
    REPLACEMENT = "REPLACEMENT"
    AMENDMENT = "AMENDMENT"


class DocumentVersion(Base):
    """Version and effective-date metadata for a document."""

    __tablename__ = "document_versions"

    __table_args__ = (
        # Ensure version metadata belongs to the document owner.
        ForeignKeyConstraint(
            ["document_id", "user_id"],
            ["documents.id", "documents.user_id"],
            name="fk_document_versions_document_owner",
            ondelete="CASCADE",
        ),

        # Prevent duplicate version numbers within one family.
        UniqueConstraint(
            "user_id",
            "family_id",
            "version_number",
            name="uq_document_versions_family_number",
        ),

        # Require an existing previous version in the same family.
        ForeignKeyConstraint(
            [
                "user_id",
                "family_id",
                "previous_version_number",
            ],
            [
                "document_versions.user_id",
                "document_versions.family_id",
                "document_versions.version_number",
            ],
            name="fk_document_versions_previous_version",
            ondelete="NO ACTION",
        ),

        # Version numbering begins at one.
        CheckConstraint(
            "version_number >= 1",
            name="ck_document_versions_positive_number",
        ),

        # Effective dates must form a valid date range.
        CheckConstraint(
            "effective_to IS NULL OR effective_to >= effective_from",
            name="ck_document_versions_valid_dates",
        ),

        # An original document starts the version chain.
        CheckConstraint(
            """
            (
                version_number = 1
                AND previous_version_number IS NULL
                AND update_type = 'ORIGINAL'
            )
            OR
            (
                version_number > 1
                AND previous_version_number IS NOT NULL
                AND previous_version_number = version_number - 1
                AND update_type IN ('REPLACEMENT', 'AMENDMENT')
            )
            """,
            name="ck_document_versions_valid_sequence",
        ),

        # Support user-specific, date-based version lookups.
        Index(
            "ix_document_versions_owner_family_date",
            "user_id",
            "family_id",
            "effective_from",
        ),
    )

    # One version record per uploaded PDF.
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
    )

    # Authenticated document owner.
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        nullable=False,
    )

    # Shared identity for related document versions.
    family_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        nullable=False,
    )

    # Sequential version number within a document family.
    version_number: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    # Earlier version associated with this update.
    previous_version_number: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    # Original policy, full replacement or partial amendment.
    update_type: Mapped[DocumentUpdateType] = mapped_column(
        Enum(
            DocumentUpdateType,
            name="document_update_type",
            native_enum=False,
            create_constraint=True,
            validate_strings=True,
            length=20,
        ),
        nullable=False,
    )

    # Date from which this document becomes applicable.
    effective_from: Mapped[date] = mapped_column(
        Date,
        nullable=False,
    )

    # Optional final day of applicability.
    effective_to: Mapped[date | None] = mapped_column(
        Date,
        nullable=True,
    )

    # Administrative record creation timestamp.
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )