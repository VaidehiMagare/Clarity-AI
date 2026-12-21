"""Authenticated document version management endpoints."""

from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    status,
)
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user
from app.db.session import get_db
from app.models import User
from app.schemas.document_version import (
    DocumentVersionCreate,
    DocumentVersionResponse,
)
from app.services.document_versions import (
    VersionConflictError,
    VersionNotFoundError,
    get_document_version,
    get_version_history,
    register_document_version,
)


router = APIRouter(
    prefix="/documents",
    tags=["Document Versions"],
)


@router.post(
    "/{document_id}/version",
    response_model=DocumentVersionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_document_version(
    document_id: UUID,
    data: DocumentVersionCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DocumentVersionResponse:
    """Register an uploaded PDF as a document version."""

    try:
        version = await register_document_version(
            db=db,
            user_id=current_user.id,
            document_id=document_id,
            data=data,
        )

        response = DocumentVersionResponse.model_validate(
            version
        )

        await db.commit()

        return response

    except VersionNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    except VersionConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    except IntegrityError as exc:
        await db.rollback()

        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Document version registration conflict.",
        ) from exc


@router.get(
    "/{document_id}/version",
    response_model=DocumentVersionResponse,
)
async def read_document_version(
    document_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DocumentVersionResponse:
    """Retrieve the version information of one document."""

    version = await get_document_version(
        db=db,
        user_id=current_user.id,
        document_id=document_id,
    )

    if version is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document version not found.",
        )

    return DocumentVersionResponse.model_validate(
        version
    )


@router.get(
    "/{document_id}/versions",
    response_model=list[DocumentVersionResponse],
)
async def read_version_history(
    document_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[DocumentVersionResponse]:
    """Retrieve complete document version history."""

    try:
        versions = await get_version_history(
            db=db,
            user_id=current_user.id,
            document_id=document_id,
        )

    except VersionNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    return [
        DocumentVersionResponse.model_validate(version)
        for version in versions
    ]