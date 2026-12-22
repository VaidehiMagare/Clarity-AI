"""Serve the authenticated owner's original PDF."""
from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.api.dependencies import get_current_user
from app.core.config import DocumentSettings
from app.db.rls import set_current_user_id
from app.db.session import get_db
from app.models import Document, User

router = APIRouter(prefix="/documents", tags=["Documents"])
settings = DocumentSettings()


def read_pdf(directory: Path, document_id: UUID, size: int) -> bytes:
    path = directory / f"{document_id}.pdf"
    if path.is_symlink() or not path.is_file() or size <= 0 or size > settings.max_pdf_size_bytes:
        raise FileNotFoundError
    with path.open("rb") as file:
        data = file.read(size + 1)
    if len(data) != size or not data.startswith(b"%PDF-"):
        raise FileNotFoundError
    return data


@router.get(
    "/{document_id}/content",
    response_class=Response,
    responses={200: {"content": {"application/pdf": {"schema": {"type": "string", "format": "binary"}}}}},
)
async def preview_pdf(
    document_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    await set_current_user_id(db, current_user.id)
    size = await db.scalar(select(Document.file_size).where(
        Document.id == document_id, Document.user_id == current_user.id
    ))
    missing = HTTPException(404, "PDF unavailable.", headers={"Cache-Control": "no-store"})
    if size is None:
        raise missing
    try:
        content = await run_in_threadpool(read_pdf, settings.upload_directory, document_id, size)
    except OSError:
        raise missing from None
    return Response(content, media_type="application/pdf", headers={
        "Content-Disposition": 'inline; filename="document.pdf"',
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
    })
