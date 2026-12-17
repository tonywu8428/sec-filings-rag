"""Lossless, query-selected original table cells; never Gold/answer agreement."""

import re

from .financial_table_locator import dates, intent
from .query_form_financial_source import QueryFormFinancialSource, normalize_lookup
from .table_context_repair import cells


def numeric_cells(span):
    found = []
    for m in re.finditer(r"[^|]+", span["text"]):
        raw = m[0].strip()
        normalized = re.sub(r"\s", "", raw)
        if re.fullmatch(r"\(?-?\d[\d,]*(?:\.\d+)?\)?", normalized):
            start = span["start_char"] + m.start() + len(m[0]) - len(m[0].lstrip())
            found.append(
                {"text": raw, "start_char": start, "end_char": start + len(raw)}
            )
    return found


class ComparativeColumnSource(QueryFormFinancialSource):
    def direct(self, query):
        packets, audit = super().direct(query)
        target = intent(normalize_lookup(query))
        if len(packets) != 1 or not target or target["kind"] not in ["point", "annual"]:
            return packets, audit
        p = packets[0]
        d = self.documents[p["document_id"]]
        metric = target["metric"]
        if metric not in ["cash", "inventory", "assets", "rd", "revenue"]:
            return packets, audit
        candidates = []
        for group, title in self.locator.tables[d.document_id]:
            selected = [
                row
                for row in group
                if any(
                    s["start_char"] == row.start() and s["end_char"] == row.end()
                    for s in p["source_spans"]
                )
                and numeric_cells({"start_char": row.start(), "text": row[0]})
            ]
            if len(selected) != 1:
                continue
            row = selected[0]
            labels = cells(row[0])
            headers = []
            for s in p["source_spans"]:
                ds = (
                    [(cell, dates(cell)) for cell in cells(s["text"])]
                    if s["text"].lstrip().startswith("|")
                    else []
                )
                ds = [(cell, x[0]) for cell, x in ds if len(x) == 1]
                if len(ds) >= 2:
                    headers.append((s, ds))
            if len(headers) != 1:
                continue
            header, columns = headers[0]
            nums = numeric_cells({"start_char": row.start(), "text": row[0]})
            if len(nums) != len(columns) or len({date for _, date in columns}) != len(
                columns
            ):
                continue
            if target["kind"] == "point":
                wanted = [
                    i for i, (_, date) in enumerate(columns) if date == target["date"]
                ]
            else:
                fy = re.search(r"FY(20\d{2})", d.metadata["fiscal_period"])
                end = re.search(r"ended\s+(20\d{2})-", d.metadata["fiscal_period"])
                if not fy or not end:
                    continue
                year = int(end[1]) - (int(fy[1]) - int(target["year"]))
                wanted = [
                    i
                    for i, (_, date) in enumerate(columns)
                    if date.startswith(str(year) + "-")
                ]
            if len(wanted) != 1 or wanted[0] == 0:
                continue
            i = wanted[0]
            unit = [
                s
                for s in p["source_spans"]
                if re.search(r"\bin millions\b", s["text"], re.I)
            ]
            if not unit or any(
                re.search(r"\bin (?:thousands|billions)\b|€|£", s["text"], re.I)
                for s in p["source_spans"]
            ):
                continue
            witness = next((r for r in group if "$" in r[0]), None)
            if witness is None:
                continue
            selected_cell = nums[i]
            if not (
                d.body[selected_cell["start_char"] : selected_cell["end_char"]]
                == selected_cell["text"]
            ):
                raise ValueError("comparative_column_source integrity check failed")
            extra = {
                "start_char": witness.start(),
                "end_char": witness.end(),
                "text": witness[0],
            }
            spans = sorted(
                {
                    (s["start_char"], s["end_char"]): s
                    for s in p["source_spans"] + [extra]
                }.values(),
                key=lambda s: s["start_char"],
            )
            receipt = {
                "policy": "lossless_comparative_column_v1",
                "metric": metric,
                "source_metric_label": labels[0],
                "column_index": i,
                "source_column_label": columns[i][0],
                "source_column_date": columns[i][1],
                "selected_cell": selected_cell,
                "literal_unit_caption": unit[0],
                "currency_witness": extra,
                "scale": "million",
                "currency": "$",
                "selection_basis": "explicit_query_period_and_original_header_alignment_not_Gold_or_numeric_answer_agreement",
            }
            text = (
                f"Programmatic lossless source-cell projection, not a verbatim table or model summary.\n"
                f"Issuer: {d.company} ({d.ticker})\nOriginal document period: {d.metadata['fiscal_period']}\n"
                f"Requested source column: {columns[i][0]}\nMetric: {labels[0]}\n"
                f"| Reported source column | Metric | Amount (millions of dollars) |\n"
                f"| {columns[i][0]} | {labels[0]} | $ {selected_cell['text']} |\n"
                "Original full row, header, cell offsets and same-statement currency witness retained in provenance."
            )
            candidates.append(
                dict(
                    p,
                    text=text,
                    source_spans=spans,
                    source_text="\n\n".join(s["text"] for s in spans),
                    column_projection=receipt,
                )
            )
        if len(candidates) != 1:
            return packets, dict(audit, column_projection_used=False)
        self.verify(candidates)
        return candidates, dict(
            audit,
            column_projection_used=True,
            projection_policy="lossless_comparative_column_v1",
        )
