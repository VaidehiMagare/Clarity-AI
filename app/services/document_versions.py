"""Database operations for document version management."""

from uuid import UUID, uuid4

from sqlalchemy import insert, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.rls import set_current_user_id
from app.models import (
    Document,
    DocumentStatus,
    DocumentUpdateType,
    DocumentVersion,
)
from app.schemas.document_version import DocumentVersionCreate


class VersionNotFoundError(Exception):
    """Requested document or version is unavailable."""


class VersionConflictError(Exception):
    """Document version registration conflicts with existing data."""


async def lock_user_documents(
    db: AsyncSession,
    user_id: UUID,
) -> None:
    """Serialize document changes belonging to the same user."""

    await db.execute(
        text(
            """
            SELECT pg_advisory_xact_lock(
                hashtextextended(:user_key, 0)
            )
            """
        ),
        {"user_key": str(user_id)},
    )


async def get_document_version(
    db: AsyncSession,
    user_id: UUID,
    document_id: UUID,
) -> DocumentVersion | None:
    """Retrieve version metadata belonging to one user."""

    await set_current_user_id(db, user_id)

    statement = select(DocumentVersion).where(
        DocumentVersion.document_id == document_id,
        DocumentVersion.user_id == user_id,
    )

    return await db.scalar(statement)


async def get_version_history(
    db: AsyncSession,
    user_id: UUID,
    document_id: UUID,
) -> list[DocumentVersion]:
    """Retrieve all registered versions in a document family."""

    version = await get_document_version(
        db,
        user_id,
        document_id,
    )

    if version is None:
        raise VersionNotFoundError(
            "Document version not found."
        )

    statement = (
        select(DocumentVersion)
        .where(
            DocumentVersion.user_id == user_id,
            DocumentVersion.family_id == version.family_id,
        )
        .order_by(DocumentVersion.version_number.asc())
    )

    result = await db.scalars(statement)

    return list(result.all())


async def register_document_version(
    db: AsyncSession,
    user_id: UUID,
    document_id: UUID,
    data: DocumentVersionCreate,
) -> DocumentVersion:
    """Register an original document, replacement or amendment."""

    await set_current_user_id(db, user_id)

    # Prevent concurrent requests from assigning the same version.
    await lock_user_documents(db, user_id)

    document = await db.scalar(
        select(Document).where(
            Document.id == document_id,
            Document.user_id == user_id,
        )
    )

    if document is None:
        raise VersionNotFoundError(
            "Document not found."
        )

    # Only successfully processed documents can be registered.
    if document.status != DocumentStatus.PROCESSED:
        raise VersionConflictError(
            "Document processing must complete before registration."
        )

    existing = await get_document_version(
        db,
        user_id,
        document_id,
    )

    if existing is not None:
        raise VersionConflictError(
            "This document already has version metadata."
        )

    if data.update_type == DocumentUpdateType.ORIGINAL:

        # Start a new, independent document family.
        family_id = uuid4()
        version_number = 1
        previous_number = None

    else:

        if data.previous_document_id == document_id:
            raise VersionConflictError(
                "A document cannot replace itself."
            )

        if data.previous_document_id is None:
            raise VersionConflictError(
                "A previous document is required."
            )

        previous = await get_document_version(
            db,
            user_id,
            data.previous_document_id,
        )

        if previous is None:
            raise VersionNotFoundError(
                "Previous document version not found."
            )

        # Locate the latest registered version.
        latest = await db.scalar(
            select(DocumentVersion)
            .where(
                DocumentVersion.user_id == user_id,
                DocumentVersion.family_id == previous.family_id,
            )
            .order_by(
                DocumentVersion.version_number.desc()
            )
            .limit(1)
        )

        if (
            latest is None
            or latest.document_id != previous.document_id
        ):
            raise VersionConflictError(
                "Select the latest registered version."
            )

        # Prevent inconsistent version chronology.
        if data.effective_from < latest.effective_from:
            raise VersionConflictError(
                "A new version cannot start before its predecessor."
            )

        family_id = latest.family_id

        previous_number = latest.version_number

        version_number = previous_number + 1

        # An amendment requires an applicable base policy.
        if data.update_type == DocumentUpdateType.AMENDMENT:

            base = await db.scalar(
                select(DocumentVersion)
                .where(
                    DocumentVersion.user_id == user_id,
                    DocumentVersion.family_id == family_id,
                    DocumentVersion.update_type.in_(
                        [
                            DocumentUpdateType.ORIGINAL,
                            DocumentUpdateType.REPLACEMENT,
                        ]
                    ),
                )
                .order_by(
                    DocumentVersion.version_number.desc()
                )
                .limit(1)
            )

            if (
                base is None
                or (
                    base.effective_to is not None
                    and data.effective_from > base.effective_to
                )
            ):
                raise VersionConflictError(
                    "An amendment requires an applicable base policy."
                )

    statement = (
        insert(DocumentVersion)
        .values(
            document_id=document_id,
            user_id=user_id,
            family_id=family_id,
            version_number=version_number,
            previous_version_number=previous_number,
            update_type=data.update_type,
            effective_from=data.effective_from,
            effective_to=data.effective_to,
        )
        .returning(DocumentVersion)
    )

    result = await db.execute(statement)

    return result.scalar_one()


async def ensure_document_deletable(
    db: AsyncSession,
    user_id: UUID,
    document_id: UUID,
) -> None:
    """Protect linked version histories from accidental deletion."""

    await set_current_user_id(db, user_id)

    await lock_user_documents(db, user_id)

    version = await get_document_version(
        db,
        user_id,
        document_id,
    )

    # Standalone documents can be deleted normally.
    if version is None:
        return

    # Protect later versions against accidental policy rollback.
    if version.version_number > 1:
        raise VersionConflictError(
            "This document belongs to a linked version history."
        )

    successor = await db.scalar(
        select(DocumentVersion.document_id)
        .where(
            DocumentVersion.user_id == user_id,
            DocumentVersion.family_id == version.family_id,
            DocumentVersion.version_number > 1,
        )
        .limit(1)
    )

    if successor is not None:
        raise VersionConflictError(
            "This document has dependent versions."
        )