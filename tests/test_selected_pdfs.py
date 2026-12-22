"""Explicit reading is separate from current-policy resolution."""
from datetime import date
from unittest import TestCase
from uuid import uuid4

from pydantic import ValidationError

from app.models import DocumentUpdateType
from app.schemas.chat import ChatRequest
from app.services.version_resolution import VersionCandidate, VersionMode
from app.services.versioned_retrieval import choose_eligible_documents


class SelectedPDFTests(TestCase):
    def setUp(self):
        family = uuid4()
        self.old, self.new, self.extra = uuid4(), uuid4(), uuid4()
        self.versions = [
            VersionCandidate(self.old, family, 1, DocumentUpdateType.ORIGINAL, date(2024, 1, 1)),
            VersionCandidate(self.new, family, 2, DocumentUpdateType.REPLACEMENT, date(2025, 1, 1)),
        ]

    def choose(self, ids, **options):
        return choose_eligible_documents(
            standalone_ids=[self.extra],
            versions=self.versions,
            processed_ids={self.old, self.new, self.extra},
            document_ids=ids,
            today=date(2026, 6, 1),
            **options,
        )

    def test_old_pdf_is_readable_with_warning(self):
        rows = self.choose([self.old], read_selected=True)
        self.assertEqual([d.document_id for d in rows], [self.old])
        self.assertTrue(rows[0].incomplete_or_outdated)

    def test_both_versions_without_unselected_standalone(self):
        rows = self.choose([self.old, self.new], read_selected=True)
        self.assertEqual({d.document_id for d in rows}, {self.old, self.new})

    def test_current_is_unchanged(self):
        self.assertEqual(self.choose([self.old]), [])
        self.assertEqual({d.document_id for d in self.choose(None)}, {self.new, self.extra})

    def test_selected_current_needs_no_warning(self):
        rows = self.choose([self.new], read_selected=True)
        self.assertFalse(rows[0].incomplete_or_outdated)

    def test_omitted_amendment_warns_without_adding_it(self):
        self.versions.append(VersionCandidate(
            uuid4(), self.versions[0].family_id, 3,
            DocumentUpdateType.AMENDMENT, date(2026, 1, 1),
        ))
        rows = self.choose([self.new], read_selected=True)
        self.assertEqual([d.document_id for d in rows], [self.new])
        self.assertTrue(rows[0].incomplete_or_outdated)

    def test_unknown_selection_never_widens(self):
        self.assertEqual(self.choose([uuid4()], read_selected=True), [])

    def test_unprocessed_selected_pdf_is_skipped(self):
        rows = choose_eligible_documents(
            standalone_ids=[], versions=self.versions, processed_ids={self.new},
            document_ids=[self.old], read_selected=True, today=date(2026, 6, 1),
        )
        self.assertEqual(rows, [])

    def test_explicit_request_requires_ids(self):
        with self.assertRaises(ValidationError):
            ChatRequest(query="What does it say?", read_selected=True)

    def test_explicit_request_rejects_mixed_modes(self):
        for mode in (VersionMode.AS_OF, VersionMode.COMPARE):
            with self.assertRaises(ValidationError):
                ChatRequest(query="Leave?", mode=mode, document_ids=[self.old],
                            read_selected=True, as_of=date(2024, 6, 1) if mode == VersionMode.AS_OF else None)

    def test_historical_filter_still_works(self):
        rows = self.choose([self.old], mode=VersionMode.AS_OF, as_of=date(2024, 6, 1))
        self.assertEqual([d.document_id for d in rows], [self.old])

    def test_warning_follows_the_cited_source(self):
        from app.services.context_selection import ContextPassage, PassageSource, SelectedContext
        from app.services.rag import validate_generated_answer

        source = PassageSource(uuid4(), self.old, "2024.pdf", 1, 0)
        passage = ContextPassage("20 days", 0.9, (source,))
        context = SelectedContext((passage,), 0.9)
        answer = '{"claims":[{"text":"20 days","source_ids":[1]}]}'
        for doc, expected in [(self.old, True), (self.extra, False)]:
            result = validate_generated_answer(answer, context, warning_ids=frozenset({doc}))
            self.assertTrue(result.has_answer)
            self.assertEqual("A cited PDF" in result.answer, expected)
            self.assertEqual(result.citations[0].document_id, self.old)
