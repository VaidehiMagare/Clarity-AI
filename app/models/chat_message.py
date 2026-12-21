"""Append-only messages with a stable per-conversation order."""
from datetime import datetime
from uuid import UUID, uuid4

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ChatMessage(Base):
    __tablename__ = "chat_messages"
    __table_args__ = (
        sa.ForeignKeyConstraint(
            ["conversation_id", "user_id"], ["conversations.id", "conversations.user_id"],
            name="fk_message_owner", ondelete="CASCADE",
        ),
        sa.UniqueConstraint("conversation_id", "position", name="uq_message_position"),
        sa.CheckConstraint("position > 0", name="ck_message_position"),
        sa.CheckConstraint("length(btrim(content)) > 0", name="ck_message_content"),
        sa.CheckConstraint(
            "jsonb_typeof(citations) = 'array' AND "
            "((role = 'USER' AND has_answer IS NULL AND citations = '[]') OR "
            "(role = 'ASSISTANT' AND has_answer IS NOT NULL "
            "AND has_answer = (citations <> '[]')))",
            name="ck_message_evidence",
        ),
    )

    id: Mapped[UUID] = mapped_column(sa.Uuid, primary_key=True, default=uuid4)
    conversation_id: Mapped[UUID] = mapped_column(sa.Uuid)
    user_id: Mapped[UUID] = mapped_column(sa.Uuid)
    position: Mapped[int]
    role: Mapped[str] = mapped_column(sa.String(9))
    content: Mapped[str] = mapped_column(sa.Text)
    citations: Mapped[list[dict]] = mapped_column(JSONB, server_default=sa.text("'[]'::jsonb"))
    has_answer: Mapped[bool | None]
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), server_default=sa.func.now()
    )
