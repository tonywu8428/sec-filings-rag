from __future__ import annotations

import math
import re
from collections import Counter

from .chunking import Chunk

TOKEN_RE = re.compile(r"[A-Za-z0-9$%.+-]+")


def tokenize(text: str) -> list[str]:
    return [token.lower() for token in TOKEN_RE.findall(text)]


class BM25Retriever:
    def __init__(self, chunks: list[Chunk], k1: float = 1.5, b: float = 0.75):
        self.chunks = chunks
        self.k1 = k1
        self.b = b
        self.term_counts = [Counter(tokenize(chunk.text)) for chunk in chunks]
        self.lengths = [sum(counts.values()) for counts in self.term_counts]
        self.avg_len = sum(self.lengths) / len(self.lengths) if self.lengths else 0.0
        document_frequency = Counter()
        for counts in self.term_counts:
            document_frequency.update(counts.keys())
        n = len(chunks)
        self.idf = {
            term: math.log(1 + (n - freq + 0.5) / (freq + 0.5))
            for term, freq in document_frequency.items()
        }

    def search(self, query: str, top_k: int) -> list[dict]:
        query_terms = tokenize(query)
        scored = []
        for chunk, counts, length in zip(self.chunks, self.term_counts, self.lengths):
            score = 0.0
            for term in query_terms:
                frequency = counts.get(term, 0)
                if not frequency:
                    continue
                denominator = frequency + self.k1 * (
                    1 - self.b + self.b * length / (self.avg_len or 1)
                )
                score += (
                    self.idf.get(term, 0.0) * frequency * (self.k1 + 1) / denominator
                )
            if score > 0:
                item = chunk.to_dict()
                item["score"] = score
                scored.append(item)
        scored.sort(key=lambda row: (-row["score"], row["chunk_id"]))
        return scored[:top_k]
