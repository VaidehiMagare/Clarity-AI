"""Public schemas for document version registration and history."""

from datetime import date, datetime
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    model_validator,
)

from app.models import DocumentUpdateType


class DocumentVersionCreate(BaseModel):
    """Validate document version registration."""

    model_config = ConfigDict(
        extra="forbid",
    )

    update_type: DocumentUpdateType
    effective_from: date
    effective_to: date | None = None

    # Required for replacements and amendments.
    previous_document_id: UUID | None = None

    @model_validator(mode="after")
    def validate_version_request(self):
        """Validate effective dates and previous document selection."""

        if (
            self.effective_to is not None
            and self.effective_to < self.effective_from
        ):
            raise ValueError(
                "Effective end date cannot precede the start date."
            )

        if self.update_type == DocumentUpdateType.ORIGINAL:

            if self.previous_document_id is not None:
                raise ValueError(
                    "An original document cannot have a predecessor."
                )

        elif self.previous_document_id is None:
            raise ValueError(
                "An updated document requires a previous document."
            )

        return self


class DocumentVersionResponse(BaseModel):
    """Public version metadata returned to the frontend."""

    model_config = ConfigDict(
        from_attributes=True,
    )

    document_id: UUID
    family_id: UUID
    version_number: int
    previous_version_number: int | None

    update_type: DocumentUpdateType

    effective_from: date
    effective_to: date | None

    created_at: datetime