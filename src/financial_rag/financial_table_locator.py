"""Query-only, conservative direct financial-statement row location.

No query ID, Gold, stored answer or benchmark period is accepted. Complex or
uncertain scopes fall back to the existing source preparation unchanged.
"""

import calendar
import hashlib
import re

from .answer_contract_v4 import render_packets
from .chinese_frontend import ALIASES, fiscal_matches
from .table_context_repair import cells, is_header

MONTHS = {
    s.lower(): i
    for i in range(1, 13)
    for s in (calendar.month_name[i], calendar.month_abbr[i])
}
METRICS = {
    "cash": (r"cash\s+and\s+cash\s+equivalents", r"^cash and cash equivalents$"),
    "inventory": (r"\binventor(?:y|ies)\b", r"^inventor(?:y|ies)(?:, net)?$"),
    "assets": (r"\btotal assets\b", r"^total assets$"),
    "rd": (
        r"\br\s*&\s*d\b|\bresearch and development\b",
        r"^research and development$",
    ),
    "revenue": (
        r"\b(?:total\s+)?(?:net\s+)?revenue\b",
        r"^(?:total\s+)?(?:net\s+)?revenue$",
    ),
    "eps": (
        r"\bdiluted\b.{0,30}(?:per share|eps)|(?:earnings|loss).{0,30}per share",
        r"^diluted(?: earnings per share)?$|^diluted earnings per share$|^earnings \(loss\) per share attributable to .*diluted$",
    ),
}


def dates(text):
    result = set(re.findall(r"\b20\d{2}-\d{2}-\d{2}\b", text))
    pattern = (
        r"\b("
        + "|".join(sorted(MONTHS, key=len, reverse=True))
        + r")\.?\s+(\d{1,2}),?\s+(20\d{2})\b"
    )
    for m in re.finditer(pattern, text, re.I):
        result.add(f"{m[3]}-{MONTHS[m[1].lower()]:02d}-{int(m[2]):02d}")
    return sorted(result)


def intent(query):
    # Narrow direct-query grammar by semantics, not source popularity or scores.
    if not re.match(r"\s*(?:what (?:was|were|is|are)|how much)\b", query, re.I):
        return None
    if query.count("?") > 1 or re.search(
        r"\b(?:customers?|distributors?|recogniz\w*|polic(?:y|ies)|threshold|accounted|name|disclosure|separately|first half|not|without|respectively)\b",
        query,
        re.I,
    ):
        return None
    if re.search(
        r"\b(compare|change|difference|increase|decrease|growth|why|explain|risk|"
        r"guidance|outlook|forecast|non[- ]?gaap|segment|data center|datacenter|"
        r"combined|sum|ratio|percentage|both|between|supplier|excluding|including)\b",
        query,
        re.I,
    ):
        return None
    issuers = [k for k, pat in ALIASES.items() if re.search(pat, query, re.I)]
    if len(issuers) != 1:
        return None
    found = [k for k, (pat, _) in METRICS.items() if re.search(pat, query, re.I)]
    if len(found) != 1:
        return None
    metric = found[0]
    remainder = re.sub(METRICS[metric][0], "", query, flags=re.I)
    if re.search(r"\band\b|;|\balso\b", remainder, re.I):
        return None
    ds = dates(query)
    years = sorted({re.search(r"20\d{2}", m[0])[0] for m in fiscal_matches(query)})
    quarters = set(re.findall(r"\bq([1-4])\b", query, re.I))
    for word, n in [("first", "1"), ("second", "2"), ("third", "3"), ("fourth", "4")]:
        if re.search(r"\b" + word + r"\s+quarter\b", query, re.I):
            quarters.add(n)
    if len(ds) == 1 and metric in {"cash", "inventory", "assets"} and not quarters:
        return {"ticker": issuers[0], "metric": metric, "date": ds[0], "kind": "point"}
    if ds or len(years) != 1:
        return None
    if len(quarters) == 1 and metric in {"revenue", "rd", "eps"}:
        if re.search(
            r"year.to.date|cumulative|six months|nine months|half.year", query, re.I
        ):
            return None
        return {
            "ticker": issuers[0],
            "metric": metric,
            "year": years[0],
            "quarter": next(iter(quarters)),
            "kind": "quarter",
        }
    if not quarters and metric in {"revenue", "rd"}:
        return {
            "ticker": issuers[0],
            "metric": metric,
            "year": years[0],
            "kind": "annual",
        }
    return None


def row_header(text):
    # SEC parentheses can contain spaces: '( 0.73 )' is still a numeric cell.
    text = re.sub(r"\(\s+", "(", text)
    text = re.sub(r"\s+\)", ")", text)
    return is_header(text)


def table_blocks(document):
    """Original adjacent rows with a literal title; no cell reconstruction."""
    rows = list(re.finditer(r"^\|[^\n]*\|[^\S\n]*$", document.body, re.M))
    groups = []
    for row in rows:
        if not groups or document.body[groups[-1][-1].end() : row.start()].strip():
            groups.append([])
        groups[-1].append(row)
    for group in groups:
        left = group[0].start()
        prefix = document.body[max(0, left - 300) : left]
        matches = list(re.finditer(r"[^\n]+", prefix))
        spans = [
            {
                "start_char": max(0, left - 300) + line.start(),
                "end_char": max(0, left - 300) + line.end(),
                "text": line[0],
            }
            for line in matches[-4:]
            if len(line[0]) < 180
        ]
        yield group, spans


class FinancialTableLocator:
    def __init__(self, documents):
        self.documents = documents
        self.tables = {k: list(table_blocks(d)) for k, d in documents.items()}

    def locate(self, query):
        target = intent(query)
        audit = {
            "policy": "query_only_direct_statement_v1",
            "intent": target,
            "used": False,
        }
        if target is None:
            return [], dict(audit, reason="unsupported_or_complex_scope")
        candidates = []
        for doc in self.documents.values():
            m = doc.metadata
            if doc.ticker != target["ticker"] or m["form_type"] not in {"10-K", "10-Q"}:
                continue
            if target["kind"] == "annual" and (
                m["form_type"] != "10-K"
                or not re.search(r"\bFY" + target["year"] + r"\b", m["fiscal_period"])
            ):
                continue
            if target["kind"] == "quarter" and not re.search(
                r"\bFY" + target["year"] + r"\s+Q" + target["quarter"] + r"\b",
                m["fiscal_period"],
            ):
                continue
            for group, title in self.tables[doc.document_id]:
                start = (
                    " ".join(s["text"] for s in title)
                    + " "
                    + " ".join(row[0] for row in group[:3])
                )
                labels = [s["text"].strip() for s in title] + [
                    c for row in group[:3] for c in cells(row[0])
                ]
                subject = (
                    r"balance sheets?"
                    if target["kind"] == "point"
                    else r"statements of (?:operations|income)"
                )
                expected = (
                    r"(?:condensed\s+)?consolidated\s+(?:condensed\s+)?"
                    + subject
                    + r"(?: and other information)?(?:\s*[—–-]\s*unaudited)?"
                )
                if not any(re.fullmatch(expected, label, re.I) for label in labels):
                    continue
                if re.search(r"non[- ]?gaap|reportable segments?", start, re.I):
                    continue
                headers = [
                    {"start_char": row.start(), "end_char": row.end(), "text": row[0]}
                    for row in group
                    if row_header(row[0])
                ]
                header_text = "\n".join(s["text"] for s in title + headers)
                if not re.search(
                    r"in millions|\(millions|in thousands", header_text, re.I
                ):
                    continue
                if target["kind"] == "point" and target["date"] not in dates(
                    header_text
                ):
                    continue
                if target["kind"] == "quarter" and not re.search(
                    r"three months|fiscal quarter ended", header_text, re.I
                ):
                    continue
                if target["kind"] == "annual" and not re.search(
                    r"year.*ended|years ended", header_text, re.I
                ):
                    continue
                for row in group:
                    label = cells(row[0])
                    if (
                        not label
                        or row_header(row[0])
                        or not re.search(METRICS[target["metric"]][1], label[0], re.I)
                    ):
                        continue
                    ancestors = [
                        s for s in title + headers if s["start_char"] < row.start()
                    ]
                    if target["metric"] == "eps" and label[0].lower() == "diluted":
                        previous = [
                            s["text"] for s in headers if s["start_char"] < row.start()
                        ]
                        if (
                            not previous
                            or not re.search(r"per share", previous[-1], re.I)
                            or re.search(
                                r"shares (?:used|outstanding)|weighted.average",
                                previous[-1],
                                re.I,
                            )
                        ):
                            continue
                    span = {
                        "start_char": row.start(),
                        "end_char": row.end(),
                        "text": row[0],
                    }
                    spans = sorted(
                        {
                            (s["start_char"], s["end_char"]): s
                            for s in ancestors + [span]
                        }.values(),
                        key=lambda s: s["start_char"],
                    )
                    if target["metric"] == "eps" and not re.search(
                        r"per share", header_text, re.I
                    ):
                        continue
                    text = "\n\n".join(s["text"] for s in spans)
                    if len(text) > 9000:
                        continue
                    key = ":".join(f"{s['start_char']}-{s['end_char']}" for s in spans)
                    candidates.append(
                        {
                            "document_id": doc.document_id,
                            "ticker": doc.ticker,
                            "chunk_id": doc.document_id
                            + "-direct-"
                            + hashlib.sha256(key.encode()).hexdigest()[:16],
                            "source_spans": spans,
                            "text": text,
                            "start_char": spans[0]["start_char"],
                            "end_char": spans[-1]["end_char"],
                            "query_bucket": [doc.ticker, target.get("date", "*")],
                            "retrieval_policy": "query_only_original_statement_header_and_row",
                        }
                    )
        if target["kind"] == "point":
            exact = [
                p
                for p in candidates
                if target["date"]
                in self.documents[p["document_id"]].metadata["fiscal_period"]
            ]
            if exact:
                candidates = exact
        # No ranking by answer agreement, values, Gold or post-generation grade.
        audit["candidate_count"] = len(candidates)
        if len(candidates) != 1:
            return [], dict(audit, reason="no_unique_verified_statement_row")
        return render_packets(candidates, self.documents), dict(
            audit, used=True, reason="unique_original_statement_row"
        )
