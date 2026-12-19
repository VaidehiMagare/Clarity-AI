"""Public response schemas for ClarityAI documents."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.models import DocumentStatus


class DocumentResponse(BaseModel):
    """Document information returned to the frontend."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    original_filename: str
    file_size: int
    status: DocumentStatus

    page_count: int | None
    chunk_count: int

    error_message: str | None

    created_at: datetime
    updated_at: datetime