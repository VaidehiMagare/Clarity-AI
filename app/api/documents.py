"""Authenticated document management endpoints."""

import asyncio
import logging
from uuid import UUID, uuid4

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    HTTPException,
    Response,
    UploadFile,
    status,
)
from sqlalchemy import delete, func, insert, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user
from app.core.config import DocumentSettings
from app.db.rls import set_current_user_id
from app.db.session import get_db
from app.models import Document, User
from app.schemas.document import DocumentResponse

from app.services.document_processor import process_document

from app.services.pdf_service import (
    PDFValidationError,
    validate_pdf_async,
)
from app.services.storage import (
    delete_document_file,
    get_document_path,
    save_document_async,
)

from app.services.document_versions import (
    VersionConflictError,
    ensure_document_deletable,
)

from app.api.rate_limit import limit_upload


router = APIRouter(
    prefix="/documents",
    tags=["Documents"],
)

settings = DocumentSettings()

logger = logging.getLogger(__name__)


async def check_upload_limits(
    db: AsyncSession,
    user_id: UUID,
    file_size: int,
) -> None:
    """Check document count and storage limits for one user."""

    # Serialize concurrent uploads belonging to the same user.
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

    # Calculate the user's existing document count and storage.
    statement = (
        select(
            func.count(Document.id),
            func.coalesce(
                func.sum(Document.file_size),
                0,
            ),
        )
        .where(Document.user_id == user_id)
    )

    result = await db.execute(statement)

    document_count, storage_used = result.one()

    if document_count >= settings.max_documents_per_user:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Document limit reached. "
                f"Maximum {settings.max_documents_per_user} "
                "documents are allowed."
            ),
        )

    if storage_used + file_size > settings.max_user_storage_bytes:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Storage limit exceeded. "
                f"Maximum {settings.max_user_storage_mb} MB "
                "is allowed per user."
            ),
        )


@router.post(
    "/upload",
    response_model=DocumentResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(limit_upload)],
    responses={
        429: {"description": "Upload rate limit exceeded"},
    },
)

async def upload_document(
    file: UploadFile,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DocumentResponse:
    """Upload a PDF and schedule automatic background ingestion."""

    # Read at most the configured limit plus one detection byte.
    try:
        content = await file.read(
            settings.max_pdf_size_bytes + 1
        )
    finally:
        await file.close()

    if len(content) > settings.max_pdf_size_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=(
                f"PDF exceeds the "
                f"{settings.max_pdf_size_mb} MB limit."
            ),
        )

    # Inspect the actual PDF contents.
    try:
        metadata = await validate_pdf_async(
            file.filename or "",
            content,
        )

    except PDFValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc

    # Activate PostgreSQL RLS for this transaction.
    await set_current_user_id(
        db,
        current_user.id,
    )

    # Enforce cumulative user quotas.
    await check_upload_limits(
        db,
        current_user.id,
        metadata.file_size,
    )

    # Each upload receives its own unique storage identity.
    document_id = uuid4()

    try:
        storage_filename = await save_document_async(
            document_id,
            content,
            settings.upload_directory,
        )

    except OSError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to store the uploaded document.",
        ) from exc

    try:
        # Insert only columns permitted to the ragapp role.
        statement = (
            insert(Document)
            .values(
                id=document_id,
                user_id=current_user.id,
                original_filename=metadata.original_filename,
                storage_filename=storage_filename,
                file_size=metadata.file_size,
            )
            .returning(Document)
        )

        result = await db.execute(statement)

        document = result.scalar_one()

        # Validate the public response before committing.
        response = DocumentResponse.model_validate(document)

        await db.commit()

    except Exception:
        # Remove the saved file if database persistence fails.
        try:
            await db.rollback()
        finally:
            await delete_document_file(
                document_id,
                settings.upload_directory,
            )

        raise

    # Schedule ingestion only after the document is committed.
    background_tasks.add_task(
        process_document,
        document_id=document_id,
        user_id=current_user.id,
    )

    return response


@router.get(
    "",
    response_model=list[DocumentResponse],
    status_code=status.HTTP_200_OK,
)
async def list_documents(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[DocumentResponse]:
    """Return all documents belonging to the authenticated user."""

    # Set the authenticated identity for PostgreSQL RLS.
    await set_current_user_id(
        db,
        current_user.id,
    )

    # Retrieve the newest documents first.
    statement = (
        select(Document)
        .where(Document.user_id == current_user.id)
        .order_by(
            Document.created_at.desc(),
            Document.id.desc(),
        )
    )

    result = await db.scalars(statement)

    documents = result.all()

    return [
        DocumentResponse.model_validate(document)
        for document in documents
    ]



@router.get(
    "/{document_id}",
    response_model=DocumentResponse,
    status_code=status.HTTP_200_OK,
)
async def get_document(
    document_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DocumentResponse:
    """Retrieve a single document owned by the current user."""

    await set_current_user_id(
        db,
        current_user.id,
    )

    statement = select(Document).where(
        Document.id == document_id,
        Document.user_id == current_user.id,
    )

    document = await db.scalar(statement)

    if document is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found.",
        )

    return DocumentResponse.model_validate(document)




@router.delete(
    "/{document_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
async def delete_document(
    document_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Delete an owned document and its stored PDF."""

    await set_current_user_id(
        db,
        current_user.id,
    )

    # Prevent accidental deletion of linked document versions.
    try:
        await ensure_document_deletable(
            db=db,
            user_id=current_user.id,
            document_id=document_id,
        )

    except VersionConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    # Delete only a document owned by the authenticated user.
    statement = (
        delete(Document)
        .where(
            Document.id == document_id,
            Document.user_id == current_user.id,
        )
        .returning(Document.id)
    )

    result = await db.execute(statement)

    deleted_id = result.scalar_one_or_none()

    if deleted_id is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found.",
        )

    # Build the path only after ownership has been verified.
    original_path = get_document_path(
        deleted_id,
        settings.upload_directory,
    )

    # Temporarily move the PDF until the database commit succeeds.
    temporary_path = original_path.with_name(
        f"{deleted_id}.{uuid4().hex}.deleting"
    )

    file_moved = False

    try:
        try:
            await asyncio.to_thread(
                original_path.rename,
                temporary_path,
            )

            file_moved = True

        except FileNotFoundError:
            # Permit removal of metadata for an already-missing PDF.
            pass

        except OSError as exc:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Unable to remove the stored document.",
            ) from exc

        # Permanently remove the database record.
        await db.commit()

    except Exception:
        await db.rollback()

        # Restore the PDF if the database operation fails.
        if file_moved:
            try:
                await asyncio.to_thread(
                    temporary_path.rename,
                    original_path,
                )

            except OSError:
                logger.exception(
                    "Failed to restore document %s",
                    deleted_id,
                )

        raise

    # Remove the temporary file after the successful commit.
    if file_moved:
        try:
            await asyncio.to_thread(
                temporary_path.unlink,
                missing_ok=True,
            )

        except OSError as exc:
            logger.exception(
                "Failed to remove temporary file for document %s",
                deleted_id,
            )

            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=(
                    "Document record deleted, but file cleanup failed."
                ),
            ) from exc

    return Response(
        status_code=status.HTTP_204_NO_CONTENT,
    )