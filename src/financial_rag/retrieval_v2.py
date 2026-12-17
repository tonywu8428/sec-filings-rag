"""Query-only lexical routing. No benchmark/gold inputs are accepted here."""

from __future__ import annotations

import re
from collections import Counter

from .retrieval import BM25Retriever

STOP = set(
    "a an the and or of in on at to for from its it was were is are did does do what how why which with as by that this each company companies report reported specifically retained preserve own terminology include stated".split()
)


def normalized_terms(text: str) -> list[str]:
    text = text.lower()
    text = re.sub(r"first\s+two\s+quarters", "q1 q2", text)
    for word, number in [("first", 1), ("second", 2), ("third", 3), ("fourth", 4)]:
        text = re.sub(rf"\b{word}[-\s]+quarter(?:s)?\b", f"q{number}", text)
    text = re.sub(r"\bfiscal\s+(\d{4})\b", r"fy\1", text)
    return [
        term
        for term in re.findall(r"[a-z]+\d*|\d+(?:\.\d+)?", text)
        if term not in STOP
    ]


class RoutedBM25Retriever(BM25Retriever):
    def __init__(self, chunks, documents, metadata=True, routing=True):
        self.documents = documents
        self.routing = routing
        self.aliases = {}
        for doc in documents.values():
            self.aliases.setdefault(doc.ticker, set()).update(
                [doc.ticker.lower(), doc.company.lower()]
            )
        self.chunks = chunks
        self.k1, self.b = 1.5, 0.75
        self.term_counts = []
        for chunk in chunks:
            doc = documents[chunk.document_id]
            fields = (
                " ".join(
                    str(doc.metadata.get(k, ""))
                    for k in (
                        "company",
                        "ticker",
                        "fiscal_period",
                        "form_type",
                        "document_type",
                    )
                )
                if metadata
                else ""
            )
            self.term_counts.append(
                Counter(normalized_terms(chunk.text + "\n" + fields))
            )
        self.lengths = [sum(c.values()) for c in self.term_counts]
        self.avg_len = sum(self.lengths) / len(self.lengths) if self.lengths else 0
        import math

        df = Counter()
        for counts in self.term_counts:
            df.update(counts.keys())
        n = len(chunks)
        self.idf = {
            term: math.log(1 + (n - freq + 0.5) / (freq + 0.5))
            for term, freq in df.items()
        }

    def scope(self, query):
        issuers = sorted(
            ticker
            for ticker, aliases in self.aliases.items()
            if any(
                re.search(r"(?<!\w)" + re.escape(alias) + r"(?!\w)", query.lower())
                for alias in aliases
            )
        )
        if re.search(
            r"\b(four companies|each company|each company\W?s|all companies)\b",
            query.lower(),
        ):
            issuers = sorted(self.aliases)
        return issuers

    def search(self, query, top_k):
        # Parent search uses legacy tokenizer: score explicitly with normalized unique terms.
        query_terms = sorted(set(normalized_terms(query)))
        issuers = self.scope(query) if self.routing else []
        release_only = (
            bool(re.search(r"\b(?:earnings )?release\b", query.lower()))
            and self.routing
        )
        latest = "latest" in query.lower() and release_only
        newest = {}
        if latest:
            for doc in self.documents.values():
                if doc.metadata["document_type"] == "earnings_release":
                    newest[doc.ticker] = max(
                        newest.get(doc.ticker, ""),
                        doc.metadata["filing_or_publication_date"],
                    )
        scored = []
        for chunk, counts, length in zip(self.chunks, self.term_counts, self.lengths):
            doc = self.documents[chunk.document_id]
            if issuers and chunk.ticker not in issuers:
                continue
            if release_only and doc.metadata["document_type"] != "earnings_release":
                continue
            if latest and doc.metadata["filing_or_publication_date"] != newest.get(
                doc.ticker
            ):
                continue
            score = 0.0
            for term in query_terms:
                freq = counts.get(term, 0)
                if freq:
                    score += (
                        self.idf.get(term, 0)
                        * freq
                        * (self.k1 + 1)
                        / (
                            freq
                            + self.k1
                            * (1 - self.b + self.b * length / (self.avg_len or 1))
                        )
                    )
            if score:
                item = chunk.to_dict()
                item["score"] = score
                scored.append(item)
        scored.sort(key=lambda row: (-row["score"], row["chunk_id"]))
        return scored[:top_k]
