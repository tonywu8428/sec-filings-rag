import unittest
from unittest.mock import patch

from financial_rag.assets import RES, checked, settings
from financial_rag.chinese_runtime import ChineseRuntime
from financial_rag.chunking import chunk_corpus
from financial_rag.cleaner import clean_html
from financial_rag.corpus import CorpusDocument
from financial_rag.evaluation import Replay, passed, records, summary
from financial_rag.factory import SimpleBM25Source
from financial_rag.retrieval import BM25Retriever
from financial_rag.safe_unit_guard import guard_proposal


class Release(unittest.TestCase):
    def test_totals(self):
        self.assertEqual(
            summary(), {"zh/bm25": 10, "en/bm25": 11, "zh/g6h": 15, "en/g6h": 17}
        )

    def test_no_unearned_citation(self):
        row = dict(
            content_status="correct", answerable=True, citation_status="not_applicable"
        )
        self.assertFalse(passed(row))
        self.assertTrue(passed(dict(row, answerable=False)))
        self.assertFalse(passed(dict(row, citation_status="unresolved")))

    def test_trace_alignment(self):
        traces = {x["case"]: x for x in records("traces.jsonl")}
        self.assertEqual(sum(len(t["calls"]) for t in traces.values()), 198)
        for r in records("reviews.jsonl"):
            trace = traces.pop(
                "-".join(r[k] for k in ("query_id", "language", "method"))
            )
            self.assertEqual(trace["calls"][-1]["raw_output"], r["output"])
        self.assertFalse(traces)

    def test_asset_change(self):
        with self.assertRaises(ValueError):
            checked(b"changed", "0" * 64)

    def test_html(self):
        text, _ = clean_html(
            "<p>Employees &amp; sales</p><table><tr><td>AMD</td><td>31,000</td></tr></table>"
        )
        self.assertIn("Employees & sales", text)
        self.assertIn("31,000", text)

    def test_retrieval_offsets(self):
        body = "revenue growth operating margin warranty amount"
        doc = CorpusDocument("test", "AMD", "AMD", body, "hash", {})
        chunks = chunk_corpus(
            {"test": doc}, {"strategy": "fixed", "chunk_size": 3, "overlap": 1}
        )
        hit = BM25Retriever(chunks).search("warranty", top_k=1)[0]
        self.assertIn("warranty", hit["text"])
        self.assertEqual(body[hit["start_char"] : hit["end_char"]], hit["text"])

    def test_invalid_span(self):
        source = object.__new__(SimpleBM25Source)
        source.documents = {"d": CorpusDocument("d", "AMD", "AMD", "12", "hash", {})}
        with self.assertRaises(ValueError):
            source.verify(
                [
                    dict(
                        document_id="d",
                        source_text="21",
                        source_spans=[dict(text="21", start_char=0, end_char=2)],
                    )
                ]
            )

    def test_currency_veto(self):
        for raw in ["12%", "EUR 12", "12 shares"]:
            out = guard_proposal(raw, dict(changed=True, rendered_output="$12 million"))
            self.assertEqual(out["rendered_output"], raw)

    def test_known_scale_failure_retained(self):
        html = (RES / "demo.html").read_text()
        self.assertIn("76.7 億", html)
        self.assertIn("76.7 billion", html)

    def test_budget(self):
        class Tokens:
            def encode(self, *args, **kwargs):
                self.ids = range(8192)
                return self

        with self.assertRaises(ValueError):
            ChineseRuntime(settings(), ".", Tokens()).request("large")

    def test_replay_refuses_drift(self):
        engine = Replay(settings(), ".", None)
        engine.pending = [dict(key="wrong", tokens=0)]
        engine.case = "demo"
        with (
            patch.object(engine, "request", return_value=({}, 0)),
            self.assertRaises(ValueError),
        ):
            engine.call("changed")
