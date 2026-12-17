"""Literal note facets and annual comparative columns, not answer selection.

Extends R2 source preparation only. One policy applies to all questions; no
benchmark IDs/Gold/numeric values are used to choose or synthesize evidence.
"""

import hashlib
import re

from .answer_contract_v4 import render_packets
from .chinese_frontend import constraints
from .financial_table_locator import dates, intent
from .retrieval_v3 import canonical_query
from .scoped_financial_source import PeriodPlannedRetriever, ScopedFinancialSource
from .statement_scope_guard import unknown_qualifiers


def facet(query):
    if re.search(r"inventory", query, re.I) and re.search(
        r"write[ -]?downs?|provisions?", query, re.I
    ):
        if not re.search(r"excess|purchase obligations?|gross margin", query, re.I):
            return "inventory_provisions_only"
    if re.search(r"architectur|product", query, re.I) and re.search(
        r"transition|introductions?", query, re.I
    ):
        return "architecture_transition_risk"
    return None


def annual_endpoint_years(query):
    found = []
    pat = (
        r"end(?:ing)?\s+of\s+(?:FY\s*|fiscal\s+year\s+)?(20\d{2})"
        r"|(?:FY\s*|fiscal\s+year\s+)(20\d{2})\s*(?:year[- ]end|end)"
    )
    for m in re.finditer(pat, query, re.I):
        found.append(m[1] or m[2])
    return sorted(set(found))


class EndpointPlannedRetriever(PeriodPlannedRetriever):
    def plan(self, query):
        plan = super().plan(query)
        # Legacy month/day regex can read 'March 2032' as March20. Only
        # complete literal dates may become calendar-date routing constraints.
        full = dates(query)
        if not full and any(
            re.fullmatch(r"20\d{2}-\d{2}-\d{2}", t) for t in plan["targets"]
        ):
            plan["targets"] = sorted(
                set(re.findall(r"\bq[1-4]\b", canonical_query(query), re.I))
            )
            if re.search(r"guidance|outlook|forecast", query, re.I):
                plan["targets"] = []
        annual = annual_endpoint_years(query)
        if annual and len(constraints(query)["fiscal_years"]) >= 2:
            plan["targets"] = ["FY" + y for y in annual] + plan["targets"]
            plan["annual_endpoints"] = annual
        return plan


class FacetedFinancialSource(ScopedFinancialSource):
    def scoped_retriever(self, query):
        scope_query = query
        if re.search(r"remaining performance obligations?", query, re.I):
            scope_query = re.sub(r"\bexpect(?:ed)?\b", "", query, flags=re.I)
        base = super().scoped_retriever(scope_query)
        key = ("endpoints",) + tuple(sorted(base.documents))
        if key not in self.scoped_cache:
            self.scoped_cache[key] = EndpointPlannedRetriever(
                [c for c in self.chunks if c["document_id"] in base.documents],
                base.documents,
            )
        return self.scoped_cache[key]

    def comparative_annual(self, query):
        target = intent(query)
        if not target or target["kind"] != "annual" or unknown_qualifiers(query):
            return [], {}
        if set(re.findall(r"\b20\d{2}\b", query)) != {target["year"]}:
            return [], {}
        found = []
        for doc in self.documents.values():
            if doc.ticker != target["ticker"] or doc.metadata["form_type"] != "10-K":
                continue
            year = re.search(r"\bFY(20\d{2})\b", doc.metadata["fiscal_period"])
            end = re.search(
                r"ended\s+(20\d{2})-\d{2}-\d{2}", doc.metadata["fiscal_period"]
            )
            if not year or not end or int(target["year"]) >= int(year[1]):
                continue
            # Locate the same genuine annual statement; keep original metadata.
            current_query = re.sub(target["year"], year[1], query)
            packets, audit = self.locator.locate(current_query)
            if len(packets) != 1 or packets[0]["document_id"] != doc.document_id:
                continue
            calendar_year = int(end[1]) - (int(year[1]) - int(target["year"]))
            source_dates = dates(packets[0]["source_text"])
            if not any(d.startswith(str(calendar_year) + "-") for d in source_dates):
                continue
            p = packets[0]
            p = dict(
                p,
                text=f"Requested reported fiscal year: FY{target['year']} (comparative column; original table unchanged)\n"
                + p["text"],
                reported_comparative_fiscal_year=target["year"],
            )
            found.append(p)
        if len(found) != 1:
            return [], {
                "used": False,
                "reason": "comparative_year_not_uniquely_supported",
            }
        self.verify(found)
        return found, {
            "used": True,
            "policy": "original_annual_comparative_column",
            "requested_fiscal_year": target["year"],
        }

    def note_facets(self, query):
        concept = facet(query)
        if concept is None:
            return [], {}
        c = constraints(query)
        issuers = c["companies"]
        years = c["fiscal_years"]
        if len(issuers) != 1 or len(years) != 1:
            return [], {}
        quarters = sorted(
            set(re.findall(r"\bq([1-4])\b", canonical_query(query), re.I))
        )
        desired = quarters or [None]
        selected = []
        for quarter in desired:
            matches = []
            for doc in self.documents.values():
                meta = doc.metadata
                if doc.ticker != issuers[0] or not re.search(
                    r"\bFY" + years[0] + r"\b", meta["fiscal_period"]
                ):
                    continue
                if quarter:
                    if meta["form_type"] != "10-Q" or not re.search(
                        r"\bQ" + quarter + r"\b", meta["fiscal_period"]
                    ):
                        continue
                elif meta["form_type"] != "10-K":
                    continue
                for block in re.finditer(r"\S.*?(?=\n\s*\n|\Z)", doc.body, re.S):
                    text = block[0]
                    if concept == "inventory_provisions_only":
                        ok = bool(
                            re.search(r"\binventory provisions?\b", text, re.I)
                            and re.search(r"\$\s*\d", text)
                            and re.search(r"Cost of revenue", text, re.I)
                        )
                    else:
                        ok = bool(
                            re.search(r"architectur", text, re.I)
                            and re.search(r"transitions?", text, re.I)
                            and re.search(r"supply and demand", text, re.I)
                            and re.search(r"customers?", text, re.I)
                            and re.search(r"frequency|cadence", text, re.I)
                        )
                    if not ok or len(text) > 12000:
                        continue
                    span = {
                        "start_char": block.start(),
                        "end_char": block.end(),
                        "text": text,
                    }
                    matches.append(
                        {
                            "document_id": doc.document_id,
                            "ticker": doc.ticker,
                            "chunk_id": doc.document_id
                            + "-facet-"
                            + hashlib.sha256(text.encode()).hexdigest()[:16],
                            "text": text,
                            "source_spans": [span],
                            "start_char": block.start(),
                            "end_char": block.end(),
                            "query_bucket": [
                                doc.ticker,
                                "q" + quarter if quarter else "annual",
                            ],
                            "retrieval_policy": "unique_literal_note_facet_" + concept,
                        }
                    )
            qualitative_group = (
                concept == "architecture_transition_risk"
                and 1 <= len(matches) <= 3
                and len({m["document_id"] for m in matches}) == 1
            )
            if len(matches) != 1 and not qualitative_group:
                return [], {
                    "used": False,
                    "reason": "note_facet_not_unique_per_requested_period",
                    "concept": concept,
                }
            selected.extend(matches)
        packets = render_packets(selected, self.documents)
        self.verify(packets)
        return packets, {
            "used": True,
            "policy": "literal_note_facets",
            "concept": concept,
            "period_buckets": desired,
        }

    def direct(self, query):
        lookup_query = re.sub(
            r"\b(?:on\s+a\s+)?GAAP\s+basis\b", "GAAP", query, flags=re.I
        )
        packets, audit = super().direct(lookup_query)
        if packets:
            return packets, audit
        packets, comparative = self.comparative_annual(query)
        if packets:
            return packets, comparative
        packets, notes = self.note_facets(query)
        if packets:
            return packets, notes
        return [], dict(audit, comparative_audit=comparative, note_audit=notes)
