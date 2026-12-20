"""Request and response schemas for semantic document search."""

from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
)

from app.services.retrieval import MAX_RETRIEVAL_LIMIT


class SearchRequest(BaseModel):
    """Validate a semantic search request."""

    model_config = ConfigDict(
        extra="forbid",
    )

    query: str = Field(
        min_length=1,
        max_length=1000,
        description="Question to search for in uploaded PDFs.",
    )

    document_ids: list[UUID] | None = Field(
        default=None,
        min_length=1,
        max_length=20,
        description=(
            "Selected document IDs. Omit to search all "
            "accessible processed documents."
        ),
    )

    limit: int = Field(
        default=5,
        ge=1,
        le=MAX_RETRIEVAL_LIMIT,
        strict=True,
        description="Maximum number of matching passages.",
    )

    @field_validator("query", mode="before")
    @classmethod
    def normalize_query(cls, value: object) -> object:
        """Remove surrounding whitespace before validation."""

        if isinstance(value, str):
            return value.strip()

        return value

    @field_validator("document_ids")
    @classmethod
    def remove_duplicate_ids(
        cls,
        value: list[UUID] | None,
    ) -> list[UUID] | None:
        """Remove repeated document IDs while preserving order."""

        if value is None:
            return None

        return list(dict.fromkeys(value))


class SearchResult(BaseModel):
    """One relevant passage with citation metadata."""

    model_config = ConfigDict(
        from_attributes=True,
        allow_inf_nan=False,
    )

    chunk_id: UUID
    document_id: UUID

    filename: str

    page_number: int = Field(ge=1)
    chunk_index: int = Field(ge=0)

    content: str

    similarity: float


class SearchResponse(BaseModel):
    """Public response returned by the semantic search API."""

    query: str
    total_results: int = Field(ge=0)
    results: list[SearchResult]