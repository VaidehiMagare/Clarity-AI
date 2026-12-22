"""Request and response schemas for grounded document chat."""

from datetime import date
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from app.services.version_resolution import (
    VersionMode,
    resolve_document_versions,
)


class ChatRequest(BaseModel):
    """Validate an authenticated document question."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    conversation_id: UUID | None = None

    query: str = Field(
        min_length=1,
        max_length=1000,
        description="Question about the uploaded documents.",
    )

    document_ids: list[UUID] | None = Field(
        default=None,
        min_length=1,
        max_length=20,
        description="Optional selection of documents.",
    )

    read_selected: bool = Field(
        default=False, strict=True,
        description="Read the specified PDFs as written, including older versions.",
    )
    mode: VersionMode = VersionMode.CURRENT

    as_of: date | None = None

    comparison_start: date | None = None

    comparison_end: date | None = None

    @field_validator("document_ids")
    @classmethod
    def remove_duplicate_documents(
        cls,
        document_ids: list[UUID] | None,
    ) -> list[UUID] | None:
        """Remove duplicate IDs while preserving selection order."""

        if document_ids is None:
            return None

        return list(dict.fromkeys(document_ids))

    @model_validator(mode="after")
    def validate_version_selection(self):
        """Reuse the existing document version validation rules."""

        if self.read_selected and (
            not self.document_ids or self.mode != VersionMode.CURRENT
        ):
            raise ValueError("Reading selected PDFs requires explicit IDs and no date filters.")

        resolve_document_versions(
            [],
            mode=self.mode,
            as_of=self.as_of,
            comparison_start=self.comparison_start,
            comparison_end=self.comparison_end,
        )

        return self


class CitationResponse(BaseModel):
    """Verified source metadata for an answer."""

    model_config = ConfigDict(
        from_attributes=True,
    )

    source_id: int = Field(ge=1)

    document_id: UUID

    chunk_id: UUID

    filename: str

    page_number: int = Field(ge=1)

    chunk_index: int = Field(ge=0)

    excerpt: str

    version_number: int | None = None

    effective_from: date | None = None


class ChatResponse(BaseModel):
    """Grounded answer returned to the frontend."""

    model_config = ConfigDict(
        from_attributes=True,
    )

    answer: str

    has_answer: bool

    citations: list[CitationResponse]