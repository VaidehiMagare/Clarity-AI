"""Authenticated document management endpoints."""

from uuid import UUID, uuid4

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    UploadFile,
    status,
)
from sqlalchemy import func, insert, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user
from app.core.config import DocumentSettings
from app.db.rls import set_current_user_id
from app.db.session import get_db
from app.models import Document, User
from app.schemas.document import DocumentResponse
from app.services.pdf_service import (
    PDFValidationError,
    validate_pdf_async,
)
from app.services.storage import (
    delete_document_file,
    save_document_async,
)


router = APIRouter(
    prefix="/documents",
    tags=["Documents"],
)

settings = DocumentSettings()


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
)
async def upload_document(
    file: UploadFile,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DocumentResponse:
    """Upload a PDF belonging to the authenticated user."""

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

    return response