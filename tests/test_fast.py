"""Checks for draft selection, replay integrity and empty retrieval."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from financial_rag.assets import settings
from financial_rag.configured_chinese_rag import (
    ConfiguredChineseRAG,
    has_draft_headroom,
)
from financial_rag.evaluation import Replay


class FastPath(unittest.TestCase):
    def test_reserve_boundary(self):
        self.assertTrue(
            has_draft_headroom(
                dict(omitted_indexes=[], expected_prompt_tokens=6576), 512
            )
        )
        self.assertFalse(
            has_draft_headroom(
                dict(omitted_indexes=[], expected_prompt_tokens=6577), 512
            )
        )

    def test_omitted_packets_or_unknown_packing(self):
        self.assertFalse(
            has_draft_headroom(
                dict(omitted_indexes=[1], expected_prompt_tokens=1000), 512
            )
        )
        self.assertFalse(has_draft_headroom({}, 512))

    def test_skip_cannot_hide_reader_drift(self):
        engine = Replay(settings(), ".", None)
        engine.allow_skip = True
        engine.pending = [dict(key="draft", tokens=0), dict(key="wrong", tokens=0)]
        engine.case = "test"
        with (
            patch.object(engine, "request", return_value=({}, 0)),
            self.assertRaises(ValueError),
        ):
            engine.call("changed")
        self.assertFalse(engine.skipped)

    def run_query(
        self, fast=True, near_limit=False, empty=False, no_hits=False, oversized=False
    ):
        runtime = Mock()
        runtime.tokenizer.encode.return_value.ids = range(8192 if oversized else 1)
        runtime.call.side_effect = lambda prompt: dict(
            success=True, raw_output="answer", key=prompt, full_response={}
        )
        source = Mock(documents={})
        source.direct.return_value = ([], {"used": empty, "retrieved": 0})
        packets = [] if no_hits else [{"document_id": "d", "text": "evidence"}]
        source.draft.return_value = {"prompt": "draft", "context": packets, "plan": {}}
        source.final.return_value = dict(
            context=packets.copy(),
            packing=dict(
                omitted_indexes=[], expected_prompt_tokens=7000 if near_limit else 4000
            ),
        )
        with (
            TemporaryDirectory() as d,
            patch(
                "financial_rag.configured_chinese_rag.resolve_scope",
                return_value={"action": "ok", "resolved_query": "test"},
            ),
            patch("financial_rag.configured_chinese_rag.ambiguity", return_value=None),
        ):
            app = ConfiguredChineseRAG(
                Path(d), settings(), runtime, source=source, allow_draft_skip=fast
            )
            result = app.answer("test", Path(d))
        return result, runtime.call.call_count

    def test_empty_bm25(self):
        x, n = self.run_query(fast=False, empty=True)
        self.assertEqual((x["status"], n), ("no_evidence", 0))

    def test_original_always_drafts(self):
        self.assertEqual(self.run_query(fast=False)[1], 2)

    def test_fast_skips_only_with_space(self):
        self.assertEqual(self.run_query()[1], 1)
        self.assertEqual(self.run_query(near_limit=True)[1], 2)

    def test_empty_structured_context(self):
        for fast in (False, True):
            with self.subTest(fast=fast):
                x, n = self.run_query(fast=fast, no_hits=True)
                self.assertEqual((x["status"], n), ("no_evidence", 0))

    def test_only_packet_over_reader_budget(self):
        x, n = self.run_query(oversized=True)
        self.assertEqual((x["status"], n), ("no_evidence", 0))
        self.assertEqual(x["reason"], "empty_reader_context")

    def test_scoped_indexes_are_shared(self):
        from financial_rag.corpus import CorpusDocument
        from financial_rag.faceted_financial_source import (
            EndpointPlannedRetriever,
            FacetedFinancialSource,
        )

        docs = {
            year: CorpusDocument(
                year, "AMD", "AMD", "one line", "hash", {"fiscal_period": year}
            )
            for year in ["FY2025", "FY2026"]
        }
        source = FacetedFinancialSource(".", None, docs)
        self.assertIs(source.scoped_retriever("AMD employees"), source.retriever)
        short = source.scoped_retriever("AMD FY2025 employees")
        self.assertIsInstance(short, EndpointPlannedRetriever)
        self.assertEqual(set(short.documents), {"FY2025"})
        self.assertIs(short, source.scoped_retriever("AMD FY2025 revenue"))
        self.assertEqual(len(source.scoped_cache), 1)
        self.assertEqual(short.plan("AMD employees")["issuers"], ["AMD"])

    def test_last_rejected_packet_does_not_change_token_count(self):
        from financial_rag.table_context_repair import select_revision_packets
        from financial_rag.token_budget_v5 import select_safe_packets

        tok = Mock()
        tok.encode.side_effect = lambda text, **kwargs: Mock(
            ids=range(300 if "OVER_BUDGET" in text else 10)
        )
        packets = [{"document_id": "d", "text": s} for s in ["fits", "OVER_BUDGET"]]
        for chosen, report in [
            select_safe_packets("q", packets, tok, 100),
            select_revision_packets("q", packets, "draft", tok, 100),
        ]:
            self.assertEqual(chosen, packets[:1])
            self.assertEqual(report["expected_prompt_tokens"], 18)
            self.assertEqual(report["omitted_indexes"], [1])
