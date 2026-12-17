"""Assemble the two R3 systems from the same reader and runtime."""

from . import grounded_frontend_v5
from .answer_contract_v4 import render_packets
from .chunking import chunk_corpus
from .configured_chinese_rag import ConfiguredChineseRAG
from .corpus import load_documents
from .financial_table_locator import intent
from .header_complete_column_source import HeaderCompleteColumnSource
from .projected_column_app import ProjectedColumnApp
from .retrieval import BM25Retriever
from .safe_unit_guard import bind_projected_unit, bind_units


class SimpleBM25Source:
    def __init__(self, root, tokenizer):
        self.documents = load_documents(root)
        self.tokenizer = tokenizer
        chunks = chunk_corpus(
            self.documents, {"strategy": "fixed", "chunk_size": 400, "overlap": 80}
        )
        self.retriever = BM25Retriever(chunks)

    def verify(self, packets):
        for packet in packets:
            if not (
                packet["source_text"]
                == "\n\n".join((s["text"] for s in packet["source_spans"]))
            ):
                raise ValueError("factory integrity check failed")
            for span in packet["source_spans"]:
                if not (
                    self.documents[packet["document_id"]].body[
                        span["start_char"] : span["end_char"]
                    ]
                    == span["text"]
                ):
                    raise ValueError("factory integrity check failed")

    def direct(self, query):
        found = self.retriever.search(query, top_k=5)
        source = [
            dict(
                p,
                source_spans=[
                    {
                        "start_char": p["start_char"],
                        "end_char": p["end_char"],
                        "text": p["text"],
                    }
                ],
                query_bucket=["*", "*"],
                retrieval_policy="plain_BM25_fixed400_80_top5",
            )
            for p in found
        ]
        packets = render_packets(source, self.documents)
        self.verify(packets)
        # Returning these packets takes a single reader call, without a draft.
        return packets, {
            "used": True,
            "policy": "plain_BM25_fixed400_80_top5",
            "retrieved": len(found),
        }

    def draft(self, query):
        raise RuntimeError(
            "BM25 empty retrieval; explicit failure retained, no hidden model fallback"
        )


def build_app(root, config, runtime, method):
    if method not in ("g6h", "bm25", "g6h-fast"):
        raise ValueError("unknown method")
    source_cls = HeaderCompleteColumnSource if method != "bm25" else SimpleBM25Source
    app = ConfiguredChineseRAG(
        root,
        config,
        runtime,
        source=source_cls(root, runtime.tokenizer),
        frontend_module=grounded_frontend_v5,
        policy_version={
            "g6h": "grounded_g6h",
            "g6h-fast": "grounded_g6h_fast",
            "bm25": "validation_r3_bm25",
        }[method],
        allow_draft_skip=method == "g6h-fast",
    )
    return ProjectedColumnApp(app) if method != "bm25" else app


def render_guarded(result):
    raw = result["raw_output"]
    if raw is None:
        return dict(result, guarded_output=None)
    metric = (intent(result.get("english_query") or "") or {}).get("metric")
    first = bind_units(raw, result["context"], metric)
    projected = bind_projected_unit(raw, result["context"])
    display = (
        projected["rendered_output"]
        if projected["changed"]
        else first["rendered_output"]
    )
    return dict(
        result,
        guarded_output=display,
        guarded_display_changed=display != raw,
        conservative_unit_guard={"ordinary": first, "projected": projected},
    )
