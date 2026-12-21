"""Manage conversations owned by the signed-in user."""
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user
from app.db.rls import set_current_user_id
from app.db.session import get_db
from app.models import ChatMessage, Conversation, User
from app.schemas.conversation import (
    ConversationDetail, ConversationSummary, CreateConversation, RenameConversation,
)
from app.services.conversations import owned_chat


def no_cache(response: Response):
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(prefix="/conversations", tags=["Conversations"],
                   dependencies=[Depends(no_cache)])
Owner = Annotated[User, Depends(get_current_user)]
Session = Annotated[AsyncSession, Depends(get_db)]


@router.post("", status_code=201)
async def create_conversation(data: CreateConversation, user: Owner, db: Session) -> ConversationSummary:
    await set_current_user_id(db, user.id)
    chat = Conversation(user_id=user.id, title=data.title)
    db.add(chat)
    await db.flush()
    await db.refresh(chat)
    result = ConversationSummary.model_validate(chat)
    await db.commit()
    return result


@router.get("")
async def list_conversations(
    user: Owner, db: Session, limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> list[ConversationSummary]:
    await set_current_user_id(db, user.id)
    rows = await db.scalars(
        select(Conversation).where(Conversation.user_id == user.id)
        .order_by(Conversation.updated_at.desc(), Conversation.id.desc())
        .offset(offset).limit(limit)
    )
    return [ConversationSummary.model_validate(row) for row in rows]


@router.get("/{chat_id}")
async def get_conversation(chat_id: UUID, user: Owner, db: Session) -> ConversationDetail:
    chat = await owned_chat(db, user.id, chat_id)
    rows = await db.scalars(select(ChatMessage).where(
        ChatMessage.user_id == user.id, ChatMessage.conversation_id == chat_id
    ).order_by(ChatMessage.position))
    return ConversationDetail(
        **ConversationSummary.model_validate(chat).model_dump(), messages=rows.all()
    )


@router.patch("/{chat_id}")
async def rename_conversation(
    chat_id: UUID, data: RenameConversation, user: Owner, db: Session
) -> ConversationSummary:
    chat = await owned_chat(db, user.id, chat_id, lock=True)
    chat.title = data.title
    await db.flush()
    await db.refresh(chat)
    result = ConversationSummary.model_validate(chat)
    await db.commit()
    return result


@router.delete("/{chat_id}", status_code=204)
async def delete_conversation(chat_id: UUID, user: Owner, db: Session) -> Response:
    chat = await owned_chat(db, user.id, chat_id, lock=True)
    await db.delete(chat)
    await db.commit()
    return Response(status_code=204, headers={"Cache-Control": "no-store"})
