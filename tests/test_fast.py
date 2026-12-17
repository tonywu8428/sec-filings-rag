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

    def run_query(self, fast=True, near_limit=False, empty=False):
        runtime = Mock()
        runtime.tokenizer.encode.return_value.ids = [0]
        runtime.call.side_effect = lambda prompt: dict(
            success=True, raw_output="answer", key=prompt, full_response={}
        )
        source = Mock(documents={})
        source.direct.return_value = ([], {"used": empty, "retrieved": 0})
        source.draft.return_value = {"prompt": "draft", "context": [], "plan": {}}
        source.final.return_value = dict(
            context=[],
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
