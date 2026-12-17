"""Restore period/basis-bearing original headers omitted by G6 renderer."""

import re

from .comparative_column_source import ComparativeColumnSource
from .financial_table_locator import intent
from .query_form_financial_source import normalize_lookup


class HeaderCompleteColumnSource(ComparativeColumnSource):
    def direct(self, query):
        packets, audit = super().direct(query)
        target = intent(normalize_lookup(query))
        if len(packets) != 1 or not packets[0].get("column_projection") or not target:
            return packets, audit
        p = packets[0]
        headers = [
            s["text"]
            for s in p["source_spans"]
            if re.search(
                r"consolidated.*(?:statements|balance sheets?)|years?\s+ended|fiscal year ended|in millions",
                s["text"],
                re.I,
            )
        ]
        scope = (
            "Annual reported fiscal period: FY" + target["year"]
            if target["kind"] == "annual"
            else "Balance-sheet date: " + target["date"]
        )
        rendered = (
            "Original statement/period/unit headers (verbatim):\n"
            + "\n\n".join(headers)
            + "\n\n"
            + scope
            + "\n"
            + p["text"]
        )
        return [dict(p, text=rendered, projection_headers_restored=True)], dict(
            audit, projection_headers_restored=True
        )
