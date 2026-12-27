"""Follow-up interpretation and authenticated end-to-end request tests."""
import json
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.services import followup

if __package__:
    from . import test_chat as support
else:
    import test_chat as support

chat_context = support.chat_context
chat_providers = support.chat_providers


class TestRewrite(TestCase):
    def test_reference(self):
        for q in ("Where has she worked?", "What about his projects?", "Skills from that resume?"):
            self.assertIsNotNone(followup.REFERENCE.search(q))

    def test_standalone(self):
        self.assertIsNone(followup.REFERENCE.search("List annual leave entitlements."))

    def test_parse(self):
        self.assertEqual(followup.parse_rewrite('{"query":"Where did Vaidehi work?"}', "Where did she work?"),
                         "Where did Vaidehi work?")

    def test_invalid_output(self):
        for output in ("plain text", "[]", "{}", '{"query":null}', '{"query":" "}',
                       '{"query":"test","document_ids":[]}', json.dumps({"query":"x"*1001})):
            self.assertEqual(followup.parse_rewrite(output, "What about her?"), "What about her?")

    def test_change_of_year(self):
        self.assertEqual(followup.parse_rewrite('{"query":"Leave in 2026?"}', "And in 2024?"), "And in 2024?")

    def test_scope(self):
        a, b = uuid4(), uuid4()
        dates = dict(as_of=None, comparison_start=None, comparison_end=None)
        chat = SimpleNamespace(document_ids=[a, b], mode="CURRENT", **dates)
        req = SimpleNamespace(document_ids=[b, a], mode=SimpleNamespace(value="CURRENT"), **dates)
        self.assertTrue(followup.same_scope(chat, req))
        for scope in ([a], [uuid4()], None, []):
            req.document_ids = scope
            self.assertFalse(followup.same_scope(chat, req))


@pytest.mark.anyio
@pytest.mark.parametrize("endpoint", ["/chat", "/chat/stream"])
@pytest.mark.parametrize("change_scope", [False, True])
async def test_followup_turn(chat_context, monkeypatch, endpoint, change_scope):
    c = chat_context
    client, headers = c["client"], c["headers"]
    created = await client.post("/conversations", headers=headers, json={})
    assert created.status_code == 201
    chat_id = created.json()["id"]
    rewrite = AsyncMock(return_value=json.dumps({"query": support.QUESTION}))
    monkeypatch.setattr(followup, "generate_answer", rewrite)
    body = {"query": support.QUESTION, "conversation_id": chat_id,
            "document_ids": [str(c["document_id"])]}
    first = await client.post("/chat", headers=headers, json=body)
    assert first.status_code == 200 and first.json()["has_answer"]
    rewrite.assert_not_awaited()
    if change_scope:
        del body["document_ids"]
    body["query"] = "What does that policy say?"
    second = await client.post(endpoint, headers=headers, json=body)
    assert second.status_code == 200
    if endpoint.endswith("/stream"):
        assert "event: done" in second.text
    if change_scope:
        rewrite.assert_not_awaited()
    else:
        rewrite.assert_awaited_once()
        prompt = json.loads(rewrite.await_args.kwargs["user_prompt"])
        assert prompt["previous_question"] == support.QUESTION
        assert prompt["follow_up"] == body["query"]
        assert prompt["source_names"]
        assert c["embedding"].queries[-1] == c["embedding"].queries[0]
    history = await client.get("/conversations/" + chat_id, headers=headers)
    assert history.json()["messages"][2]["content"] == body["query"]
