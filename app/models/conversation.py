"""One user's chat, including the selected PDFs and policy dates."""
from datetime import date, datetime
from uuid import UUID, uuid4

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Conversation(Base):
    __tablename__ = "conversations"
    __table_args__ = (
        sa.UniqueConstraint("id", "user_id", name="uq_conversation_owner"),
        sa.Index("ix_conversations_user_updated", "user_id", "updated_at", "id"),
        sa.CheckConstraint("length(btrim(title)) > 0", name="ck_conversation_title"),
        sa.CheckConstraint(
            "document_ids IS NULL OR (cardinality(document_ids) <= 20 "
            "AND coalesce(array_ndims(document_ids), 1) = 1 "
            "AND array_position(document_ids, NULL) IS NULL)",
            name="ck_conversation_scope",
        ),
        sa.CheckConstraint(
            "(mode = 'CURRENT' AND as_of IS NULL AND comparison_start IS NULL "
            "AND comparison_end IS NULL) OR "
            "(mode = 'AS_OF' AND as_of IS NOT NULL AND comparison_start IS NULL "
            "AND comparison_end IS NULL) OR "
            "(mode = 'COMPARE' AND as_of IS NULL AND (comparison_start IS NULL "
            "OR comparison_end IS NULL OR comparison_start <= comparison_end))",
            name="ck_conversation_dates",
        ),
    )

    id: Mapped[UUID] = mapped_column(sa.Uuid, primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(
        sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(sa.String(80), server_default="New chat")
    # NULL means all documents. An empty array means no selection.
    document_ids: Mapped[list[UUID] | None] = mapped_column(ARRAY(sa.Uuid()))
    mode: Mapped[str] = mapped_column(sa.String(10), server_default="CURRENT")
    as_of: Mapped[date | None]
    comparison_start: Mapped[date | None]
    comparison_end: Mapped[date | None]
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), server_default=sa.func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), server_default=sa.func.now(), onupdate=sa.func.now()
    )
