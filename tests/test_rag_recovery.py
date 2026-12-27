"""Regression checks for structured answers and unanswered follow-ups."""
import json
from types import SimpleNamespace as NS
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import httpx
from pydantic import SecretStr

from app.providers.llm import GroqProvider
from app.services import followup, rag
from app.services.llm import generate_answer


class RecoveryTests(IsolatedAsyncioTestCase):
    async def test_schema_is_opt_in(self):
        requests = []

        def handle(request):
            requests.append(json.loads(request.content))
            return httpx.Response(200, json={"choices": [{
                "finish_reason": "stop", "message": {"content": '{"claims":[]}'},
            }]})

        settings = NS(groq_model="openai/gpt-oss-20b", groq_api_key=SecretStr("test"),
                      groq_timeout_seconds=5, groq_max_completion_tokens=512)
        provider = GroqProvider(settings, httpx.MockTransport(handle))
        await generate_answer("system", "question", provider, response_schema=rag.ANSWER_SCHEMA)
        await generate_answer("system", "question", provider)
        self.assertNotIn("response_format", requests[1])
        fmt = requests[0]["response_format"]
        self.assertEqual(fmt["type"], "json_schema")
        self.assertIs(fmt["json_schema"]["strict"], True)
        item = fmt["json_schema"]["schema"]["properties"]["claims"]["items"]
        self.assertEqual(set(item["required"]), {"text", "source_ids"})
        self.assertFalse(item["additionalProperties"])

    def test_invalid_citation_still_rejected(self):
        raw = '{"claims":[{"text":"Unsupported","source_ids":[2]}]}'
        self.assertFalse(rag.validate_generated_answer(raw, NS(passage_count=1)).has_answer)

    async def test_unanswered_reference_is_scoped(self):
        doc = uuid4()
        dates = dict(as_of=None, comparison_start=None, comparison_end=None)
        chat = NS(document_ids=[doc], mode="CURRENT", **dates)
        req = NS(document_ids=[doc], mode=NS(value="CURRENT"), conversation_id=uuid4(),
                 read_selected=True, query="Where has she worked?", **dates)
        q = NS(position=1, role="USER", content="What are Mira's skills?")
        a = NS(position=2, role="ASSISTANT", has_answer=False, citations=[], content="fallback")
        rows = MagicMock()
        rows.all.return_value = [(chat, a), (chat, q)]
        db = NS(execute=AsyncMock(return_value=rows))
        rewrite = AsyncMock(return_value='{"query":"Where has Mira worked?"}')
        eligible = AsyncMock(return_value=[NS(document_id=doc)])
        with patch.object(followup, "get_eligible_documents", eligible), patch.object(
            followup, "generate_answer", rewrite
        ):
            async def run():
                return await followup.contextual_query(db, uuid4(), req, None)

            self.assertEqual(await run(), "Where has Mira worked?")
            data = json.loads(rewrite.await_args.kwargs["user_prompt"])
            self.assertEqual(data["previous_question"], q.content)
            self.assertEqual(data["previous_answer"], "")
            eligible.return_value = []
            self.assertEqual(await run(), req.query)
            req.document_ids = [uuid4()]
            self.assertEqual(await run(), req.query)
            chat.document_ids = req.document_ids = None
            req.read_selected = False
            self.assertEqual(await run(), req.query)
            rewrite.assert_awaited_once()
