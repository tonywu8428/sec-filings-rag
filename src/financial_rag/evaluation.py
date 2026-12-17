"""Offline scoring and strict request replay. No transport is used here."""

import json
from hashlib import sha256

from .assets import RES, settings, tokenizer
from .chinese_runtime import ChineseRuntime
from .pipeline import Pipeline


def records(name):
    return [
        json.loads(line)
        for line in (RES / name).read_text(encoding="utf8").splitlines()
    ]


def passed(row):
    cited = row["citation_status"] == "supported"
    exempt = not row["answerable"] and row["citation_status"] == "not_applicable"
    return row["content_status"] == "correct" and (cited or exempt)


def summary():
    rows = records("reviews.jsonl")
    keys = set()
    totals = {}
    for r in rows:
        key = (r["query_id"], r["language"], r["method"])
        if key in keys or sha256(r["output"].encode()).hexdigest() != r["sha256"]:
            raise ValueError(f"Duplicate case or corrupt output {key}")
        keys.add(key)
        group = "/".join(key[1:])
        totals[group] = totals.get(group, 0) + int(passed(r))
    ids = {k[0] for k in keys}
    if len(ids) != 24 or keys != {
        (q, lang, m) for q in ids for lang in ("zh", "en") for m in ("bm25", "g6h")
    }:
        raise ValueError("Incomplete paired evaluation")
    return totals


class Replay(ChineseRuntime):
    """Only consume a saved response after the full request digest matches."""

    allow_skip = False
    skipped = False

    def call(self, prompt, schema=None):
        body, count = self.request(prompt, schema)
        payload = json.dumps(
            {"request": body, "model_digest": self.config["expected_digest"]},
            sort_keys=True,
        )
        if not self.pending:
            raise ValueError("Extra model request")
        digest = sha256(payload.encode()).hexdigest()
        # R3 G6H traces end with draft, reader. Only the penultimate
        # request may be absent, and the reader must match exactly.
        if (
            self.allow_skip
            and len(self.pending) == 2
            and self.pending[-1]["key"] == digest
        ):
            self.pending.pop(0)
            self.skipped = True
        event = self.pending.pop(0)
        if event["key"] != digest or event["tokens"] != count:
            raise ValueError(f"Request diverged in {self.case}")
        return dict(
            event, success=True, full_response={"done_reason": event["done_reason"]}
        )


def replay(home, fast=False):
    summary()
    runtime = Replay(settings(), home, tokenizer(home))
    systems = {
        "bm25": Pipeline(home, "bm25", runtime),
        "g6h": Pipeline(home, "g6h-fast" if fast else "g6h", runtime),
    }
    traces = {r["case"]: r for r in records("traces.jsonl")}
    calls = spans = skipped = 0
    for r in records("reviews.jsonl"):
        runtime.case = "-".join(r[k] for k in ("query_id", "language", "method"))
        trace = traces.pop(runtime.case)
        runtime.pending = list(trace["calls"])
        runtime.skipped = False
        runtime.allow_skip = fast and r["method"] == "g6h"
        x = systems[r["method"]].answer(r["question"])
        calls += len(x["call_keys"])
        if runtime.skipped != (
            x.get("draft_skipped") == "all_packets_fit_with_reserve"
        ):
            raise ValueError(f"Unexpected skipped request in {runtime.case}")
        skipped += int(runtime.skipped)
        actual = [
            [p["document_id"], s["start_char"], s["end_char"]]
            for p in x["context"]
            for s in p["source_spans"]
        ]
        spans += len(actual)
        if (
            runtime.pending
            or actual != trace["spans"]
            or x["raw_output"] != r["output"]
            or x["guarded_output"] != trace["display"]
        ):
            raise ValueError(f"Replay mismatch in {runtime.case}")
    if traces:
        raise ValueError("Unused cases")
    report = {"cases": 96, "requests": calls, "spans": spans, "new_calls": 0}
    if fast:
        report["g6h_drafts_skipped"] = skipped
    return report
