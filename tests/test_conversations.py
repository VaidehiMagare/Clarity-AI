"""HTTP and database tests with the same fake AI providers as the chat tests."""
from uuid import uuid4

import pytest

if __package__:
    from . import test_chat as support
else:
    import test_chat as support

pytestmark = pytest.mark.anyio
chat_providers = support.chat_providers
chat_context = support.chat_context


@pytest.fixture
async def thread(chat_context):
    c = chat_context
    r = await c["client"].post("/conversations", headers=c["headers"], json={})
    assert r.status_code == 201, r.text
    assert r.json()["title"] == "New chat"
    return c, r.json()["id"]


async def detail(c, chat):
    r = await c["client"].get(f"/conversations/{chat}", headers=c["headers"])
    assert r.status_code == 200, r.text
    assert r.headers["cache-control"] == "no-store"
    return r.json()


async def test_list_rename_delete(thread):
    c, chat = thread
    url = f"/conversations/{chat}"
    client, headers = c["client"], c["headers"]
    assert (await detail(c, chat))["messages"] == []
    r = await client.patch(url, headers=headers, json={"title": "  Policy  "})
    assert r.status_code == 200 and r.json()["title"] == "Policy"
    rows = await client.get("/conversations", headers=headers)
    assert [x["id"] for x in rows.json()] == [chat]
    assert "user_id" not in rows.json()[0]
    assert (await client.delete(url, headers=headers)).status_code == 204
    assert (await client.get(url, headers=headers)).status_code == 404


@pytest.mark.parametrize("endpoint", ["/chat", "/chat/stream"])
async def test_completed_pair(thread, endpoint):
    c, chat = thread
    r = await c["client"].post(endpoint, headers=c["headers"], json={
        "conversation_id": chat, "query": support.QUESTION,
        "document_ids": [str(c["document_id"])],
    })
    assert r.status_code == 200
    if endpoint.endswith("stream"):
        assert "event: done" in r.text
    history = await detail(c, chat)
    assert history["document_ids"] == [str(c["document_id"])]
    assert history["title"] == support.QUESTION
    question, answer = history["messages"]
    assert question["role"] == "USER" and question["content"] == support.QUESTION
    assert answer["role"] == "ASSISTANT" and answer["has_answer"]
    assert answer["citations"][0]["chunk_id"] == str(c["chunk_id"])
    assert "user_id" not in answer
    assert support.NEW_POLICY in answer["content"]


async def test_multiple_turns_and_fallback(thread):
    c, chat = thread
    for query in ("First question", "Second question"):
        c["embedding"].position = 1
        r = await support.ask(c, query=query, conversation_id=chat)
        assert r.status_code == 200 and not r.json()["has_answer"]
    result = await detail(c, chat)
    assert result["title"] == "First question"
    assert [m["position"] for m in result["messages"]] == [1, 2, 3, 4]
    assert result["messages"][-1]["citations"] == []


@pytest.mark.parametrize("endpoint", ["/chat", "/chat/stream"])
async def test_generation_failure_leaves_no_half_turn(thread, endpoint):
    c, chat = thread
    c["llm"].error = support.LLMTimeoutError("test")
    r = await c["client"].post(endpoint, headers=c["headers"],
                                json={"conversation_id": chat, "query": support.QUESTION})
    if endpoint == "/chat":
        assert r.status_code == 504
    else:
        assert "event: error" in r.text
    assert (await detail(c, chat))["messages"] == []


async def test_other_account_cannot_access_thread(thread):
    c, chat = thread
    client = c["client"]
    _, other = await support.create_authenticated_user(client)
    url = f"/conversations/{chat}"
    assert (await client.get("/conversations", headers=other)).json() == []
    assert (await client.get(url, headers=other)).status_code == 404
    assert (await client.patch(url, headers=other, json={"title": "Other"})).status_code == 404
    assert (await client.delete(url, headers=other)).status_code == 404
    for endpoint in ["/chat", "/chat/stream"]:
        r = await client.post(endpoint, headers=other,
                              json={"query": support.QUESTION, "conversation_id": chat})
        assert r.status_code == 404
    assert not c["llm"].calls and not c["embedding"].queries
    assert (await detail(c, chat))["messages"] == []


async def test_unknown_pdf_rejected(thread):
    c, chat = thread
    r = await support.ask(c, conversation_id=chat, document_ids=[str(uuid4())])
    assert r.status_code == 404
    assert (await detail(c, chat))["messages"] == []


@pytest.mark.parametrize("body", [{"title": " "}, {"title": "x"*81}, {"user_id": str(uuid4())}])
async def test_invalid_conversation(chat_context, body):
    c = chat_context
    r = await c["client"].post("/conversations", headers=c["headers"], json=body)
    assert r.status_code == 422


async def test_history_requires_login(registration_client):
    client, _ = registration_client
    assert (await client.get("/conversations")).status_code == 401


async def test_no_id_preserves_stateless_chat(chat_context):
    c = chat_context
    assert (await support.ask(c)).status_code == 200
    r = await c["client"].get("/conversations", headers=c["headers"])
    assert r.json() == []
