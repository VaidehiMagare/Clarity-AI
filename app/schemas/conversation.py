"""Public conversation and message schemas."""
from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.chat import CitationResponse
from app.services.version_resolution import VersionMode


class RenameConversation(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=80, pattern=r"^[^\x00-\x1f]+$")


class CreateConversation(RenameConversation):
    title: str = Field(default="New chat", min_length=1, max_length=80, pattern=r"^[^\x00-\x1f]+$")


class ConversationSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    title: str
    document_ids: list[UUID] | None
    mode: VersionMode
    as_of: date | None
    comparison_start: date | None
    comparison_end: date | None
    created_at: datetime
    updated_at: datetime


class MessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    position: int
    role: Literal["USER", "ASSISTANT"]
    content: str
    citations: list[CitationResponse]
    has_answer: bool | None
    created_at: datetime


class ConversationDetail(ConversationSummary):
    messages: list[MessageResponse]
