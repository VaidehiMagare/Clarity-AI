import json
from datetime import date
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from app.models import DocumentUpdateType
from app.services import rag
from app.services.policy_history import asks_for_history
from app.services.retrieval import RetrievedChunk
from app.services.version_resolution import VersionCandidate, VersionMode
from app.services.versioned_retrieval import EligibleDocument, VersionedRetrieval

QUESTION = "Explain how the leave policy has evolved over the years."


class TimelineTests(IsolatedAsyncioTestCase):
    def test_routing(self):
        for q in (QUESTION, "Compare the 2024 and 2026 leave policies",
                  "How has our leave policy changed?", "Show the policy history"):
            self.assertTrue(asks_for_history(q))
        for q in ("What is the current annual leave entitlement?", "List my files",
                  "What is her work history?", "How many paid leaves are provided?"):
            self.assertFalse(asks_for_history(q))

    async def test_timeline_excludes_unrelated_pdf(self):
        family = uuid4()
        versions = [VersionCandidate(uuid4(), family, i,
                    DocumentUpdateType.ORIGINAL if i == 1 else DocumentUpdateType.REPLACEMENT,
                    date(2023+i, 1, 1)) for i in (1, 2, 3)]
        docs = [EligibleDocument(v.document_id, v) for v in versions]
        docs.append(EligibleDocument(uuid4(), None))
        chunks = tuple(RetrievedChunk(uuid4(), d.document_id, "example.pdf", 1, 0,
                       str(days) + " days", 0.9 - i * 0.05)
                       for i, (d, days) in enumerate(zip(docs, [20, 22, 24, 99])))
        search = AsyncMock(return_value=VersionedRetrieval(chunks, tuple(docs)))
        llm = AsyncMock(return_value=json.dumps({"claims": [
            {"text": "20, 22 and 24 days", "source_ids": [1, 2, 3]}]}))
        with patch.object(rag, "retrieve_versioned_chunks", search), patch.object(rag, "generate_answer", llm):
            answer = await rag.generate_rag_answer(AsyncMock(), uuid4(), QUESTION)
        self.assertEqual(search.await_args.kwargs["mode"], VersionMode.COMPARE)
        self.assertEqual(search.await_args.kwargs["comparison_end"], date.today())
        self.assertEqual({c.version_number for c in answer.citations}, {1, 2, 3})
        self.assertNotIn("99 days", llm.await_args.kwargs["user_prompt"])

    async def test_manual_selection_and_current_stay_unchanged(self):
        selected = [uuid4()]
        search = AsyncMock(return_value=VersionedRetrieval((), ()))
        with patch.object(rag, "retrieve_versioned_chunks", search):
            await rag.generate_rag_answer(AsyncMock(), uuid4(), QUESTION,
                                          document_ids=selected, read_selected=True)
            self.assertEqual(search.await_args.kwargs["document_ids"], selected)
            self.assertEqual(search.await_args.kwargs["mode"], VersionMode.CURRENT)
            await rag.generate_rag_answer(AsyncMock(), uuid4(), "What is the current leave policy?")
            self.assertEqual(search.await_args.kwargs["mode"], VersionMode.CURRENT)


class EvaluationTests(IsolatedAsyncioTestCase):
    def test_wrong_account_stops_before_search(self):
        from scripts import evaluate_retrieval as evaluation

        with patch.object(evaluation.httpx, "Client") as factory, patch(
            "sys.argv", ["evaluate_retrieval.py", str(uuid4())]
        ), patch("builtins.input", return_value="demo@example.com"), patch.object(
            evaluation, "getpass", return_value="dummy"
        ), patch("builtins.print"):
            client = factory.return_value.__enter__.return_value
            client.post.return_value.json.return_value = {"access_token": "dummy"}
            client.get.return_value.json.return_value = []
            with self.assertRaisesRegex(SystemExit, "sign in as its owner"):
                evaluation.main()
            client.get.assert_called_once_with("/documents")
            client.post.assert_called_once()
