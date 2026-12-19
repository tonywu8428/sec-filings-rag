"""Bounded, exact-source table captions and query-matched rows from retrieved docs.

No Gold facts, query IDs, benchmark periods or external data are accepted.
This is deliberately not a complete financial-table reconstruction engine.
"""

import hashlib
import re

from .answer_contract_v4 import render_packets
from .grounded_revision_v6 import revision_prompt


def cells(text):
    return [c.strip() for c in text.strip().strip("|").split("|") if c.strip()]


def is_header(text):
    values = cells(text)
    if not values:
        return False
    for cell in values:
        # Dates/years are valid column captions, not financial observations.
        if re.fullmatch(r"20\d{2}|Q[1-4](?:\s+FY)?\d*|FY\d+", cell, re.I):
            continue
        if re.fullmatch(r"\$?\(?-?\d[\d,.]*\)?\s*%?", cell):
            return False
    return True


def rows_for(document):
    return [
        {"start_char": m.start(), "end_char": m.end(), "text": m.group()}
        for m in re.finditer(r"^\|[^\n]*\|\s*$", document.body, re.M)
    ]


def captions(document, rows, target_index):
    rows[target_index]
    begin = target_index
    while begin > 0:
        gap = document.body[rows[begin - 1]["end_char"] : rows[begin]["start_char"]]
        if gap.strip() and not re.fullmatch(r"\s*\d{1,3}\s*", gap):
            break
        begin -= 1
    headers = [row for row in rows[begin:target_index] if is_header(row["text"])]
    # Keep the most recent basis marker and captions, not an earlier GAAP block.
    bases = [
        i
        for i, row in enumerate(headers)
        if re.fullmatch(r"\|\s*(?:non[- ]?)?gaap\s*\|\s*", row["text"], re.I)
    ]
    if bases:
        headers = headers[bases[-1] :]
    headers = headers[-5:]
    left = rows[begin]["start_char"]
    prefix = document.body[max(0, left - 250) : left]
    m = re.search(r"([^\n]+)\n\s*\n\s*$", prefix)
    if m:
        text = m.group(1).strip()
        if len(text.split()) <= 20 and not re.search(r"[.!?]$", text):
            start = max(0, left - 250) + m.start(1)
            headers.insert(
                0,
                {
                    "start_char": start,
                    "end_char": start + len(m.group(1)),
                    "text": m.group(1),
                },
            )
    return headers


def requested_metric(query):
    if re.search(r"\beps\b|earnings.{0,12}per share", query, re.I):
        return "eps"
    if re.search(r"\btotal (?:net )?revenues?\b", query, re.I):
        return "total_revenue"
    if re.search(r"\bgross margin\b", query, re.I):
        return "gross_margin"
    if re.search(r"\boperating income\b", query, re.I):
        return "operating_income"
    return None


def metric_row(row, metric):
    values = cells(row["text"])
    if not values or is_header(row["text"]):
        return False
    label = values[0].lower()
    patterns = {
        "eps": r"(?:diluted.{0,12}earnings|gaap net income).*per share|earnings.*per share.*diluted",
        "total_revenue": r"^(?:total\s+)?(?:net\s+)?revenues?(?:\s*\([^)]*\))?$",
        "gross_margin": r"^gross margin(?:\s*\([^)]*\))?$",
        "operating_income": r"^(?:(?:non[- ]?)?gaap\s+)?operating income(?:\s*\([^)]*\))?$",
    }
    return bool(re.search(patterns[metric], label))


def unique_spans(spans):
    found = {(s["start_char"], s["end_char"]): s for s in spans}
    return [found[k] for k in sorted(found)]


def repair_table_evidence(query, packets, documents, maximum_rows_per_document=2):
    metric = requested_metric(query)
    focused, repaired = [], []
    document_ids = dict.fromkeys(packet["document_id"] for packet in packets)
    table_rows = {key: rows_for(documents[key]) for key in document_ids}
    seen_documents = set()
    focused_rows = carried_captions = 0
    for packet in packets:
        doc = documents[packet["document_id"]]
        rows = table_rows[doc.document_id]
        if metric and doc.document_id not in seen_documents:
            seen_documents.add(doc.document_id)
            wants_forecast = bool(
                re.search(r"guidance|outlook|forecast|expect", query, re.I)
            )
            matches = [
                i
                for i, row in enumerate(rows)
                if metric_row(row, metric)
                and (
                    wants_forecast
                    or not any(
                        re.search(r"guidance|outlook|forecast", s["text"], re.I)
                        for s in captions(doc, rows, i)
                    )
                )
            ][:maximum_rows_per_document]
            spans = unique_spans(
                [s for i in matches for s in captions(doc, rows, i) + [rows[i]]]
            )
            if spans:
                key = ":".join(f"{s['start_char']}-{s['end_char']}" for s in spans)
                focused.append(
                    {
                        "document_id": doc.document_id,
                        "ticker": doc.ticker,
                        "chunk_id": doc.document_id
                        + "-table-"
                        + hashlib.sha256(key.encode()).hexdigest()[:16],
                        "query_bucket": packet.get("query_bucket", ["*", "*"]),
                        "start_char": spans[0]["start_char"],
                        "end_char": spans[-1]["end_char"],
                        "source_spans": spans,
                        "text": "\n\n".join(s["text"] for s in spans),
                        "retrieval_policy": "query_metric_rows_from_already_retrieved_document",
                    }
                )
                focused_rows += len(matches)
        original_spans = packet["source_spans"]
        extra = []
        for span in original_spans:
            if not span["text"].lstrip().startswith("|"):
                continue
            indexes = [
                i
                for i, row in enumerate(rows)
                if row["start_char"] >= span["start_char"]
                and row["start_char"] < span["end_char"]
            ]
            if indexes:
                for cap in captions(doc, rows, indexes[0]):
                    if not any(
                        s["start_char"] <= cap["start_char"]
                        and s["end_char"] >= cap["end_char"]
                        for s in original_spans
                    ):
                        extra.append(cap)
        spans = unique_spans(original_spans + extra)
        carried_captions += len(unique_spans(extra))
        repaired.append(
            {
                **packet,
                "source_spans": spans,
                "text": "\n\n".join(s["text"] for s in spans),
            }
        )
    rendered = render_packets(focused + repaired, documents)
    return rendered, {
        "requested_metric": metric,
        "focused_rows": focused_rows,
        "focused_packets": len(focused),
        "carried_caption_spans": carried_captions,
        "policy": "bounded_query_only_table_rows_and_captions_no_invented_cells",
    }


REVISION_BUDGET = 7600


def select_revision_packets(
    query, packets, draft, tokenizer, maximum=REVISION_BUDGET, wrapper=8
):
    def count(selected):
        return (
            len(
                tokenizer.encode(
                    revision_prompt(query, selected, draft)[0], add_special_tokens=False
                ).ids
            )
            + wrapper
        )

    expected = count([])
    if expected > maximum:
        raise ValueError("draft/question alone exceeds budget")
    chosen, groups = set(), {}
    for i, p in enumerate(packets):
        groups.setdefault(tuple(p.get("query_bucket", ["*", "*"])), []).append(i)

    def add(i):
        nonlocal expected
        selected = [packets[j] for j in sorted(chosen | {i})]
        tokens = count(selected)
        if tokens <= maximum:
            expected = tokens
            chosen.add(i)
            return True
        return False

    for indexes in groups.values():
        for i in indexes:
            if add(i):
                break
    for i in range(len(packets)):
        if i not in chosen:
            add(i)
    result = [p for i, p in enumerate(packets) if i in chosen]
    return result, {
        "expected_prompt_tokens": expected,
        "omitted_indexes": [i for i in range(len(packets)) if i not in chosen],
        "missing_query_buckets": [
            list(k) for k, idx in groups.items() if not chosen.intersection(idx)
        ],
    }
