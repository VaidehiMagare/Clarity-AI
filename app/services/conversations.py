"""Owner-scoped history operations. The caller owns the session."""
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.rls import set_current_user_id
from app.models import ChatMessage, Conversation, Document
from app.schemas.chat import ChatRequest, ChatResponse


async def owned_chat(
    db: AsyncSession, user_id: UUID, chat_id: UUID, *, lock: bool = False
) -> Conversation:
    await set_current_user_id(db, user_id)
    statement = select(Conversation).where(
        Conversation.id == chat_id, Conversation.user_id == user_id
    )
    if lock:
        statement = statement.with_for_update().execution_options(populate_existing=True)
    row = await db.scalar(statement)
    if row is None:
        raise HTTPException(404, "Conversation not found.")
    return row


async def check_history(db: AsyncSession, user_id: UUID, question: ChatRequest):
    """Check access before starting inference or opening the event stream."""
    if question.conversation_id is None:
        return
    await owned_chat(db, user_id, question.conversation_id)
    if question.document_ids:
        selected = set(question.document_ids)
        visible = await db.scalars(select(Document.id).where(
            Document.user_id == user_id, Document.id.in_(selected)
        ))
        if set(visible) != selected:
            raise HTTPException(404, "Selected document unavailable.")


async def save_turn(
    db: AsyncSession, user_id: UUID, question: ChatRequest, answer: ChatResponse
) -> None:
    """Serialize completed turns per conversation, after model inference."""
    chat_id = question.conversation_id
    if chat_id is None:
        return
    chat = await owned_chat(db, user_id, chat_id, lock=True)
    last = await db.scalar(select(func.max(ChatMessage.position)).where(
        ChatMessage.user_id == user_id, ChatMessage.conversation_id == chat_id
    )) or 0
    if not last and chat.title == "New chat":
        chat.title = " ".join(question.query.split())[:80]
    chat.document_ids = question.document_ids
    chat.mode = question.mode.value
    chat.as_of = question.as_of
    chat.comparison_start = question.comparison_start
    chat.comparison_end = question.comparison_end
    chat.updated_at = func.clock_timestamp()
    db.add_all([
        ChatMessage(conversation_id=chat_id, user_id=user_id, position=last + 1,
                    role="USER", content=question.query, citations=[]),
        ChatMessage(conversation_id=chat_id, user_id=user_id, position=last + 2,
                    role="ASSISTANT", content=answer.answer, has_answer=answer.has_answer,
                    citations=[c.model_dump(mode="json") for c in answer.citations]),
    ])
    await db.commit()
