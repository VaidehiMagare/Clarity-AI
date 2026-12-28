"""Offline regression cases for scoped retrieval, context and provider throttling."""
import json
from types import SimpleNamespace as NS
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import httpx
from pydantic import SecretStr

from app.providers.llm import GroqProvider, LLMRateLimitError
from app.services import followup
from app.services.context_selection import select_context
from app.services.retrieval import RetrievedChunk
from app.services.streaming import error_event


class QualityTests(IsolatedAsyncioTestCase):
    def test_literal_match_only_for_direct_fields(self):
        row = RetrievedChunk(uuid4(), uuid4(), "file.pdf", 1, 0, "GPA: 9.8", 0.35)
        self.assertFalse(select_context([row]).has_context)
        context = select_context([row], field_query="What is her GPA?")
        self.assertTrue(context.has_context)
        self.assertEqual(context.highest_similarity, 0.35)
        for query in ("What is her CGPA?", "What is her favourite food?", "GPA of another person?"):
            self.assertFalse(select_context([row], field_query=query).has_context)

    async def test_retry_after_stops_repeat_requests(self):
        settings = NS(groq_model="openai/gpt-oss-20b", groq_api_key=SecretStr("test"),
                      groq_timeout_seconds=5, groq_max_completion_tokens=512)
        calls = []
        def busy(request):
            calls.append(1)
            return httpx.Response(429, headers={"Retry-After": "12"})
        provider = GroqProvider(settings, httpx.MockTransport(busy))
        for _ in range(2):
            with self.assertRaises(LLMRateLimitError) as raised:
                await provider.generate("system", "question")
            self.assertIn("Retry in", error_event(raised.exception))
        self.assertEqual(len(calls), 1)
        provider._resume_at = 0
        with self.assertRaises(LLMRateLimitError):
            await provider.generate("system", "question")
        self.assertEqual(len(calls), 2)

    async def test_short_lookup_does_not_need_rewrite(self):
        request = NS(query="What is her GPA?", conversation_id=uuid4(),
                     read_selected=True, document_ids=[uuid4()])
        query = await followup.contextual_query(None, uuid4(), request, None)
        self.assertEqual(query, "What is the GPA in this document?")

    async def test_only_same_document_can_supply_older_context(self):
        doc = uuid4()
        dates = dict(as_of=None, comparison_start=None, comparison_end=None)
        chat = NS(document_ids=[doc], mode="CURRENT", **dates)
        req = NS(document_ids=[doc], mode=NS(value="CURRENT"), conversation_id=uuid4(),
                 read_selected=True, query="What technologies did she use there?", **dates)
        question = NS(role="USER", content="What is her GPA?", position=5)
        def answer(text, source):
            return NS(role="ASSISTANT", position=6, content=text, has_answer=True,
                      citations=[{"document_id": str(source)}])
        rows = MagicMock()
        rows.all.return_value = [(chat, item) for item in (
            answer("9.8", doc), question, answer("Mira worked at Acme", doc),
            question, answer("Excluded", uuid4()), question)]
        db = NS(execute=AsyncMock(return_value=rows))
        rewrite = AsyncMock(return_value='{"query":"What technologies did Mira use at Acme?"}')
        with patch.object(followup, "get_eligible_documents", AsyncMock(return_value=[NS(document_id=doc)])), \
             patch.object(followup, "generate_answer", rewrite):
            result = await followup.contextual_query(db, uuid4(), req, None)
            self.assertIn("Acme", result)
            data = json.loads(rewrite.await_args.kwargs["user_prompt"])
            self.assertEqual(data["earlier_answers_newest_first"], ["Mira worked at Acme"])

    async def test_label_query_keeps_owner_and_document_filters(self):
        from sqlalchemy.dialects import postgresql
        from app.services import retrieval

        user_id, doc_id = uuid4(), uuid4()
        db = AsyncMock()
        db.execute.return_value = []
        embedding = AsyncMock(return_value=[0.0] * 384)
        with patch.object(retrieval, "generate_query_embedding", embedding):
            await retrieval.retrieve_chunks(
                db, user_id, "What is the GPA?", document_ids=[doc_id], exact_label="gpa"
            )
        statement = db.execute.await_args.args[0]
        compiled = statement.compile(dialect=postgresql.dialect())
        sql = str(compiled)
        self.assertIn("~*", sql)
        self.assertIn("document_chunks.user_id =", sql)
        self.assertIn("document_chunks.document_id IN", sql)
        self.assertIn([doc_id], compiled.params.values())
        self.assertIn(user_id, compiled.params.values())
