"""Query-only period planning and source-structure-preserving lexical retrieval.

No benchmark ID, required fact, expected answer or gold span enters this module.
"""

from __future__ import annotations

import calendar
import re

from .chunking import _fixed_region, _make_chunk
from .retrieval_v2 import RoutedBM25Retriever, normalized_terms

ORDINALS = {"first": "q1", "second": "q2", "third": "q3", "fourth": "q4"}
MONTHS = {name.lower(): i for i, name in enumerate(calendar.month_name) if name}
MONTHS.update({name.lower(): i for i, name in enumerate(calendar.month_abbr) if name})


def canonical_query(query):
    def coordinated(match):
        return " ".join(
            ORDINALS[word]
            for word in re.findall("|".join(ORDINALS), match.group().lower())
        )

    text = re.sub(
        r"\b(?:first|second|third|fourth)(?:\s*(?:,|and|to|through|-)\s*(?:first|second|third|fourth))+\s+quarters?\b",
        coordinated,
        query,
        flags=re.I,
    )
    return " ".join(normalized_terms(text))


def date_targets(query):
    years = re.findall(r"\b20\d{2}\b", query)
    default = years[-1] if years else None
    targets = []
    for m in re.finditer(
        r"\b(" + "|".join(MONTHS) + r")\.?\s+(\d{1,2})(?:,?\s+(20\d{2}))?\b",
        query,
        re.I,
    ):
        year = m.group(3) or default
        if year:
            value = f"{year}-{MONTHS[m.group(1).lower()]:02d}-{int(m.group(2)):02d}"
            if value not in targets:
                targets.append(value)
    return targets


def heading(text):
    text = text.strip()
    return (
        bool(text)
        and "\n" not in text
        and len(text.split()) <= 12
        and not re.search(r"[|$%]|\d{3,}|[.;:]$", text)
        and (text.startswith("#") or text[0].isupper())
    )


def structural_chunks(document, maximum_words=400):
    """Paragraph packing; never silently extract a financial sentence from its heading.

    Oversized blocks use source windows, with title/caption ancestry as separate
    exact source spans. Tables may still span windows; that limitation is logged.
    """
    blocks = [
        (m.start(), m.end(), m.group())
        for m in re.finditer(r"\S.*?(?=\n\s*\n|\Z)", document.body, re.S)
    ]
    chunks = []
    ancestry = []
    pending = []
    words = 0

    def emit():
        nonlocal pending, words
        if pending:
            a, b = pending[0][0], pending[-1][1]
            chunk = _make_chunk(document, a, b, document.body[a:b]).to_dict()
            chunk["heading_spans"] = [s for s in ancestry[-2:] if s["end_char"] <= a]
            chunks.append(chunk)
            pending, words = [], 0

    for a, b, text in blocks:
        count = len(text.split())
        if heading(text):
            emit()
            ancestry.append({"start_char": a, "end_char": b, "text": text})
        if count > maximum_words:
            emit()
            for original in _fixed_region(document, a, b, maximum_words, 80):
                chunk = original.to_dict()
                chunk["heading_spans"] = list(ancestry[-2:])
                chunks.append(chunk)
        else:
            if words + count > maximum_words:
                emit()
            pending.append((a, b, text))
            words += count
    emit()
    return chunks


class PlannedRetriever:
    def __init__(self, chunks, documents):
        self.documents = documents
        # Reuse original BM25 equation with body-only indexing; no metadata repetition.
        from .chunking import Chunk

        fields = set(Chunk.__dataclass_fields__)
        base = [
            Chunk(**{k: v for k, v in item.items() if k in fields})
            if isinstance(item, dict)
            else item
            for item in chunks
        ]
        self.extra = {
            item["chunk_id"]: item for item in chunks if isinstance(item, dict)
        }
        self.lexical = RoutedBM25Retriever(
            base, documents, metadata=False, routing=False
        )
        self.scoper = RoutedBM25Retriever(base, documents, metadata=False, routing=True)

    def plan(self, query):
        issuers = self.scoper.scope(query)
        terms = canonical_query(query).split()
        quarters = sorted(set(terms) & {"q1", "q2", "q3", "q4"})
        dates = date_targets(query)
        release = bool(re.search(r"\b(?:earnings )?release\b", query, re.I))
        forward = bool(
            re.search(r"\b(outlook|guidance|forecast|expect\w*)\b", query, re.I)
        )
        # Guidance source may precede the requested quarter: don't impose a false date filter.
        targets = dates or (quarters if not forward else [])
        issuer_terms = set()
        for doc in self.documents.values():
            if doc.ticker in issuers:
                issuer_terms.update(normalized_terms(doc.company))
                issuer_terms.add(doc.ticker.lower())
        month_terms = set(MONTHS)
        content = [
            t
            for t in terms
            if t
            not in issuer_terms
            | month_terms
            | {
                "s",
                "q1",
                "q2",
                "q3",
                "q4",
                "fy",
                "between",
                "compare",
                "change",
                "quarter",
                "quarters",
                "year",
                "fiscal",
                "ended",
                "published",
                "related",
            }
            and not re.fullmatch(r"(?:fy)?20\d{2}|\d{1,2}", t)
        ]
        return {
            "issuers": issuers,
            "targets": targets,
            "release_only": release,
            "content_query": " ".join(content) or canonical_query(query),
            "forward": forward,
            "latest_release": release and bool(re.search(r"\blatest\b", query, re.I)),
        }

    def search(
        self, query, budget=4000, max_chunks=8, per_bucket_pool=100, structure=False
    ):
        plan = self.plan(query)
        ranking = self.lexical.search(plan["content_query"], len(self.lexical.chunks))
        buckets = {}
        requested_issuers = plan["issuers"] or ["*"]
        for issuer in requested_issuers:
            for target in plan["targets"] or ["*"]:
                eligible = []
                for row in ranking:
                    doc = self.documents[row["document_id"]]
                    if issuer != "*" and doc.ticker != issuer:
                        continue
                    if (
                        plan["release_only"]
                        and doc.metadata["document_type"] != "earnings_release"
                    ):
                        continue
                    period = doc.metadata["fiscal_period"]
                    if (
                        target != "*"
                        and target not in set(normalized_terms(period))
                        and target not in period
                    ):
                        continue
                    if plan["latest_release"]:
                        newest = max(
                            d.metadata["filing_or_publication_date"]
                            for d in self.documents.values()
                            if d.ticker == doc.ticker
                            and d.metadata["document_type"] == "earnings_release"
                        )
                        if doc.metadata["filing_or_publication_date"] != newest:
                            continue
                    eligible.append(row)
                    if len(eligible) >= per_bucket_pool:
                        break
                buckets[(issuer, target)] = eligible
        # Round-robin evidence allocation: reserve every declared need before filling.
        selected, seen, used = [], set(), 0
        for depth in range(per_bucket_pool):
            for key in sorted(buckets):
                if depth >= len(buckets[key]):
                    continue
                row = dict(buckets[key][depth])
                if row["chunk_id"] in seen:
                    continue
                if any(
                    old["document_id"] == row["document_id"]
                    and max(
                        0,
                        min(old["end_char"], row["end_char"])
                        - max(old["start_char"], row["start_char"]),
                    )
                    / max(
                        1,
                        min(
                            old["end_char"] - old["start_char"],
                            row["end_char"] - row["start_char"],
                        ),
                    )
                    > 0.5
                    for old in selected
                ):
                    continue
                row["source_spans"] = [
                    {
                        "start_char": row["start_char"],
                        "end_char": row["end_char"],
                        "text": row["text"],
                    }
                ]
                if structure:
                    ancestors = self.extra.get(row["chunk_id"], {}).get(
                        "heading_spans", []
                    )
                    ancestors = [
                        s for s in ancestors if s["end_char"] <= row["start_char"]
                    ]
                    row["source_spans"] = ancestors + row["source_spans"]
                    row["text"] = "\n\n".join(s["text"] for s in row["source_spans"])
                row["estimated_tokens"] = (len(row["text"]) + 3) // 4
                # Budget includes document ID wrapper, unlike legacy accounting.
                cost = (len(f"[{row['document_id']}]\n{row['text']}") + 3) // 4 + 1
                if used + cost > budget:
                    continue
                row["query_bucket"] = list(key)
                selected.append(row)
                seen.add(row["chunk_id"])
                used += cost
                if len(selected) >= max_chunks:
                    return selected, plan
        return selected, plan
