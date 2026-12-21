"""Exercise the database constraints through the restricted application role."""
import secrets
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.rls import set_current_user_id
from app.models import ChatMessage, Conversation

pytestmark = pytest.mark.anyio


@pytest.fixture
async def history(registration_client):
    client, connection = registration_client
    owners = []
    for _ in range(2):
        result = await client.post("/auth/register", json={
            "full_name": "History Test",
            "email": f"history-{uuid4().hex}@example.com",
            "password": secrets.token_urlsafe(24),
        })
        assert result.status_code == 201
        owners.append(UUID(result.json()["id"]))
    async with AsyncSession(bind=connection, expire_on_commit=False,
                            join_transaction_mode="create_savepoint") as db:
        a, b = owners
        await set_current_user_id(db, a)
        chat = uuid4()
        await db.execute(sa.insert(Conversation).values(id=chat, user_id=a))
        await db.execute(sa.insert(ChatMessage).values(
            id=uuid4(), conversation_id=chat, user_id=a, position=1,
            role="USER", content="When does the policy apply?",
        ))
        yield db, chat, a, b


async def messages(db, chat):
    result = await db.scalars(sa.select(ChatMessage.content).where(
        ChatMessage.conversation_id == chat
    ).order_by(ChatMessage.position))
    return result.all()


async def test_order_and_citations(history):
    db, chat, owner, _ = history
    evidence = [{"source_id": 1, "page_number": 2, "filename": "policy.pdf"}]
    await db.execute(sa.insert(ChatMessage).values(
        id=uuid4(), user_id=owner, conversation_id=chat, position=2,
        role="ASSISTANT", content="In January. [1]", has_answer=True, citations=evidence,
    ))
    assert await messages(db, chat) == ["When does the policy apply?", "In January. [1]"]
    assert await db.scalar(sa.select(ChatMessage.citations).where(
        ChatMessage.conversation_id == chat, ChatMessage.position == 2
    )) == evidence


async def test_scope_and_rename(history):
    db, chat, _, _ = history
    row = await db.get(Conversation, chat)
    assert row.mode == "CURRENT" and row.document_ids is None
    row.title = "Policy dates"
    row.document_ids = []
    await db.flush()
    await db.refresh(row)
    assert row.title == "Policy dates" and row.document_ids == []


async def test_cross_user_isolation(history):
    db, chat, a, b = history
    await set_current_user_id(db, b)
    assert await db.scalar(sa.select(Conversation.id).where(Conversation.id == chat)) is None
    assert await messages(db, chat) == []
    for operation in (sa.update(Conversation).values(title="Other"), sa.delete(Conversation)):
        assert await db.scalar(operation.where(Conversation.id == chat)
                               .returning(Conversation.id)) is None
    await set_current_user_id(db, a)
    assert len(await messages(db, chat)) == 1


async def test_missing_identity(history):
    db, chat, _, _ = history
    await db.execute(sa.text("SELECT set_config('app.current_user_id', '', true)"))
    assert await messages(db, chat) == []
    assert await db.scalar(sa.select(Conversation.id).where(Conversation.id == chat)) is None


async def test_parent_delete_cascades(history):
    db, chat, _, _ = history
    await db.execute(sa.delete(Conversation).where(Conversation.id == chat))
    assert await messages(db, chat) == []


@pytest.mark.parametrize(("case", "code"), [
    ("duplicate", "23505"), ("wrong_parent", "23503"), ("wrong_user", "42501"),
    ("bad_role", "23514"), ("no_citations", "23514"), ("bad_dates", "23514"),
    ("edit_message", "42501"), ("delete_message", "42501"),
])
async def test_rejected_operations(history, case, code):
    db, chat, a, b = history
    fields = dict(id=uuid4(), user_id=a, conversation_id=chat, position=2,
                  role="USER", content="Test")
    if case == "wrong_parent":
        await set_current_user_id(db, b)
        fields["user_id"] = b
    if case == "wrong_user":
        fields["user_id"] = b
    if case == "duplicate":
        fields["position"] = 1
    if case == "bad_role":
        fields["role"] = "OTHER"
    if case == "no_citations":
        fields.update(role="ASSISTANT", has_answer=True)
    statement = sa.insert(ChatMessage).values(**fields)
    if case == "bad_dates":
        statement = sa.update(Conversation).where(Conversation.id == chat).values(mode="AS_OF")
    if case == "edit_message":
        statement = sa.update(ChatMessage).where(ChatMessage.conversation_id == chat).values(content="Edited")
    if case == "delete_message":
        statement = sa.delete(ChatMessage).where(ChatMessage.conversation_id == chat)
    with pytest.raises(DBAPIError) as exc:
        async with db.begin_nested():
            await db.execute(statement)
    assert exc.value.orig.sqlstate == code
