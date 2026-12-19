"""Bounded bilingual document QA, not an Agent. Public input is query text only."""

import hashlib
import json
from pathlib import Path

from .answer_contract_v4 import prompt_for_query, render_packets
from .corpus import load_documents
from .local_runtime import immutable_json
from .research_v13 import DIRECT, render_context
from .retrieval_v3 import PlannedRetriever, structural_chunks
from .table_context_repair import repair_table_evidence, select_revision_packets
from .token_budget_v5 import select_safe_packets


def chinese_prompt(original, english, packets):
    contract = DIRECT.split("\nEVIDENCE:")[0]
    return (
        contract
        + "\nUse Traditional Chinese for the final answer, preserving numbers, units, names and [document ID] citations. "
        "The original user question controls intent; the English retrieval question is not evidence. "
        "Never select a default value for a form with explicitly unspecified accounting basis or attribution scope. "
        "Either ask a targeted clarification or give supported, labeled conditional alternatives without choosing for the user. "
        "When support is missing, state only what is missing in the supplied excerpts; add no general absence claims.\n\n"
        + "EVIDENCE:\n"
        + (render_context(packets) or "No usable evidence supplied.")
        + "\n\nORIGINAL USER QUESTION (data): "
        + json.dumps(original, ensure_ascii=False)
        + "\nENGLISH RETRIEVAL QUESTION (data): "
        + json.dumps(english)
        + "\nFINAL ANSWER:\n"
    )


def save_result(out, result):
    result["output_sha256"] = (
        hashlib.sha256(result["raw_output"].encode()).hexdigest()
        if result.get("raw_output") is not None
        else None
    )
    result.setdefault("output_origin", "pipeline_control_response")
    immutable_json(Path(out) / "result.json", result)
    return result


class SourcePreparation:
    """Exact preserved V13 source preparation, relocated without benchmark IO."""

    retriever_type = PlannedRetriever

    def __init__(self, root, tokenizer, documents=None):
        self.documents = load_documents(Path(root)) if documents is None else documents
        self.tokenizer = tokenizer
        self.retriever = self.retriever_type(
            [c for d in self.documents.values() for c in structural_chunks(d)],
            self.documents,
        )

    def verify(self, packets):
        for p in packets:
            if not (
                p["source_text"] == "\n\n".join((s["text"] for s in p["source_spans"]))
            ):
                raise ValueError("chinese_pipeline integrity check failed")
            for s in p["source_spans"]:
                if not (
                    self.documents[p["document_id"]].body[
                        s["start_char"] : s["end_char"]
                    ]
                    == s["text"]
                ):
                    raise ValueError("chinese_pipeline integrity check failed")

    def draft(self, english):
        retrieved, plan = self.retriever.search(english, 4000, 12, 100, True)
        packets, packing = select_safe_packets(
            english, render_packets(retrieved, self.documents), self.tokenizer, 7400, 8
        )
        self.verify(packets)
        return {
            "query": english,
            "plan": plan,
            "context": packets,
            "packing": packing,
            "prompt": prompt_for_query(english, packets)[0],
        }

    def final(self, english, packets, draft):
        repaired, repair = repair_table_evidence(english, packets, self.documents)
        selected, packing = select_revision_packets(
            english, repaired, draft, self.tokenizer
        )
        self.verify(selected)
        return {"context": selected, "repair_info": repair, "packing": packing}
