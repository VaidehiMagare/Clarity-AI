from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

from app.services.context_selection import select_context
from app.services.document_overview import overview_intent, sample_indices
from app.services.rag import generate_rag_answer
from app.services.retrieval import RetrievedChunk
from app.services.versioned_retrieval import EligibleDocument


class OverviewTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.owner, self.doc = uuid4(), uuid4()
        self.db = AsyncMock()
        self.db.scalars.return_value = MagicMock()
        self.db.scalars.return_value.all.return_value = [0]
        self.db.execute.return_value = MagicMock()
        self.db.execute.return_value.all.return_value = [
            (uuid4(), self.doc, "course.pdf", 1, 0, "Training Certificate. Score 90%.")
        ]
        self.eligible = self.enterContext(patch(
            "app.services.document_overview.get_eligible_documents",
            new_callable=AsyncMock, return_value=[EligibleDocument(self.doc, None)]
        ))
        self.generate = self.enterContext(patch(
            "app.services.rag.generate_answer", new_callable=AsyncMock,
            return_value='{"claims":[{"text":"Training Certificate","source_ids":[1]}]}'
        ))

    def test_questions(self):
        for q in ("Summarize this PDF", "what is this document about?",
                  "so tell me a summary of what the pdf is about"):
            self.assertEqual(overview_intent(q), "summary")
        self.assertEqual(overview_intent("what is the title of the doc"), "title")
        for q in ("What is her score?", "summarize the salary in this PDF",
                  "what is the title of the project?", "how do I prepare cake?"):
            self.assertIsNone(overview_intent(q))

    async def test_summary(self):
        result = await generate_rag_answer(
            self.db, self.owner, "so tell me a summary of what the pdf is about",
            [self.doc], read_selected=True
        )
        self.eligible.assert_awaited_once_with(
            db=self.db, user_id=self.owner, document_ids=[self.doc], read_selected=True
        )
        self.assertTrue(result.has_answer)
        self.assertEqual(result.citations[0].document_id, self.doc)
        self.assertIn("Score 90%", self.generate.await_args.kwargs["user_prompt"])
        sql = self.db.execute.await_args.args[0].compile()
        self.assertIn(self.owner, sql.params.values())
        self.assertIn(self.doc, sql.params.values())

    async def test_title(self):
        result = await generate_rag_answer(self.db, self.owner, "what is the title of the doc")
        self.assertIn("Training Certificate", result.answer)
        self.assertIn("verbatim", self.generate.await_args.kwargs["system_prompt"])

    async def test_missing_title(self):
        self.generate.return_value = '{"claims":[]}'
        result = await generate_rag_answer(self.db, self.owner, "title of the PDF")
        self.assertFalse(result.has_answer)
        self.assertIn("Uploaded filename: course.pdf", result.answer)

    async def test_ambiguous(self):
        self.eligible.return_value.append(EligibleDocument(uuid4(), None))
        result = await generate_rag_answer(self.db, self.owner, "summarize this PDF")
        self.assertIn("select one PDF", result.answer)
        self.db.scalars.assert_not_awaited()
        self.generate.assert_not_awaited()

    async def test_empty_selection(self):
        result = await generate_rag_answer(self.db, self.owner, "summarize this PDF",
                                           [], read_selected=True)
        self.assertFalse(result.has_answer)
        self.eligible.assert_not_awaited()
        self.generate.assert_not_awaited()

    async def test_long_document(self):
        self.assertEqual(sample_indices(list(range(11)), 3), [0, 5, 10])
        self.db.scalars.return_value.all.return_value = list(range(50))
        result = await generate_rag_answer(self.db, self.owner, "summary of this file")
        self.assertIn("sampled excerpts", result.answer)

    def test_development_location(self):
        def allowed(content, question="where is spoken tutorial developed at"):
            chunk = RetrievedChunk(uuid4(), self.doc, "course.pdf", 1, 0, content, 0.1)
            return select_context([chunk], field_query=question).has_context

        self.assertTrue(allowed("Spoken Tutorial was developed at Example University."))
        self.assertFalse(allowed("Spoken Tutorial test was held at Example University."))
        self.assertFalse(allowed("Other software developed at Example University."))
        self.assertFalse(allowed("Spoken Tutorial developed here.", "What is her salary?"))
