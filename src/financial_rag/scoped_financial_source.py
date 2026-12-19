"""Explicit-period lexical search plus complete direct multi-period row evidence.

No Gold/IDs/answer values. Financial qualifiers not recognized by the narrow
direct grammar remain on the paragraph/footnote path, never company totals.
"""

import re

from .answer_contract_v4 import prompt_for_query, render_packets
from .chinese_frontend import ALIASES, constraints
from .chinese_pipeline import SourcePreparation
from .financial_table_locator import METRICS, dates
from .retrieval_v3 import PlannedRetriever, canonical_query
from .statement_scope_guard import ALLOWED, GuardedTableLocator
from .token_budget_v5 import select_safe_packets


class PeriodPlannedRetriever(PlannedRetriever):
    def plan(self, query):
        plan = super().plan(query)
        ds = dates(query)
        strict_forward = bool(
            re.search(r"\b(?:guidance|outlook|forecast)\b", query, re.I)
        )
        if ds and not strict_forward:
            plan["targets"] = ds
            plan["forward"] = False
        if not strict_forward and re.search(
            r"remaining performance obligations?", query, re.I
        ):
            plan["forward"] = False
            if not ds:
                qs = sorted(
                    set(re.findall(r"\bq[1-4]\b", canonical_query(query), re.I))
                )
                if qs:
                    plan["targets"] = [q.lower() for q in qs]
        return plan


def lexical_aliases(query):
    query = re.sub(r"\bR\s*&\s*D\b", "research and development", query, flags=re.I)
    query = re.sub(r"\binventory\b", "inventory inventories", query, flags=re.I)
    if re.search(
        r"inventory.*(?:write.down|provision)|(?:write.down|provision).*inventory",
        query,
        re.I,
    ):
        query += " inventory provisions provision charges write-down"
    return query


_MULTI_WORDS = set(
    "compare comparison change difference increase increased decreases decrease "
    "exceed exceeds exceeded latter former by how much based these two disclosed "
    "values balances amounts figures quarters quarterly separately list each respectively please specify "
    "use using single not dont do cumulative half first second six months "
    "what were between versus retain precision official published indicate "
    "which expense category included".split()
)


def direct_needs(query):
    """Two or more explicit stock dates or quarter needs, with no hidden scope.

    Deliberately rejects statement subcategories, write-downs and accounting notes.
    Only accepts negative cumulative scope when single-quarter is also explicit.
    """
    tickers = [k for k, p in ALIASES.items() if re.search(p, query, re.I)]
    metrics = [k for k, (p, _) in METRICS.items() if re.search(p, query, re.I)]
    if len(tickers) != 1 or len(metrics) != 1:
        return []
    metric = metrics[0]
    remainder = query
    for p in ALIASES.values():
        remainder = re.sub(p, " ", remainder, flags=re.I)
    remainder = re.sub(METRICS[metric][0], " ", remainder, flags=re.I)
    remainder = re.sub(r"\bU\.S\.", "US", remainder, flags=re.I)
    remainder = re.sub(r"\bexplain\s+(?=by how much)", "", remainder, flags=re.I)
    words = set(re.findall(r"[a-z]+", remainder.lower()))
    if words - (ALLOWED | _MULTI_WORDS):
        return []
    if re.search(r"non[- ]?gaap|guidance|outlook|forecast", query, re.I):
        return []
    ds = dates(query)
    ticker = tickers[0]
    if len(ds) >= 2 and metric in {"cash", "inventory", "assets"}:
        label = {
            "cash": "cash and cash equivalents",
            "inventory": "inventory",
            "assets": "total assets",
        }[metric]
        return [f"What was {ticker} {label} as of {d}?" for d in ds]
    years = constraints(query)["fiscal_years"]
    quarters = set(re.findall(r"\bq([1-4])\b", query, re.I))
    for word, n in [("first", "1"), ("second", "2"), ("third", "3"), ("fourth", "4")]:
        if re.search(r"\b" + word + r"\s+quarter", query, re.I):
            quarters.add(n)
    if re.search(r"first and second quarters?", query, re.I):
        quarters |= {"1", "2"}
    if len(years) == 1 and len(quarters) >= 2 and metric in {"revenue", "rd", "eps"}:
        if re.search(r"cumulative|half|six months", query, re.I):
            if not re.search(r"single.quarter|single quarter|quarterly", query, re.I):
                return []
            if not re.search(r"not|don.t|do not|rather than", query, re.I):
                return []
            if re.search(
                r"(?:do not|don.t|not)\s+(?:use\s+)?single[ -]quarter", query, re.I
            ):
                return []
            if not re.search(
                r"(?:not|rather than|instead of)(?:\s+\w+){0,3}\s+(?:cumulative|first half)",
                query,
                re.I,
            ):
                return []
        label = {
            "revenue": "total revenue",
            "rd": "research and development expense",
            "eps": "diluted earnings per share",
        }[metric]
        return [
            f"What was {ticker} GAAP {label} for Q{q} of fiscal year {years[0]}?"
            for q in sorted(quarters)
        ]
    return []


class ScopedFinancialSource(SourcePreparation):
    retriever_type = PeriodPlannedRetriever

    def __init__(self, root, tokenizer, documents=None):
        super().__init__(root, tokenizer, documents)
        self.locator = GuardedTableLocator(self.documents)
        self.chunks = list(self.retriever.extra.values())
        self.scoped_cache = {}

    def direct(self, query):
        packets, audit = self.locator.locate(query)
        if packets:
            return packets, audit
        needs = direct_needs(query)
        if not needs:
            return [], audit
        all_packets = []
        checks = []
        for need in needs:
            ps, check = self.locator.locate(need)
            checks.append({"query": need, "audit": check})
            if not ps:
                return [], {
                    "used": False,
                    "reason": "incomplete_direct_requirements",
                    "needs": checks,
                }
            all_packets.extend(ps)
        self.verify(all_packets)
        return all_packets, {
            "used": True,
            "policy": "complete_explicit_multiperiod_statement_rows",
            "needs": checks,
        }

    def scoped_retriever(self, query):
        years = constraints(query)["fiscal_years"]
        # Guidance can legitimately originate before the requested reporting FY.
        forward = bool(re.search(r"guidance|outlook|forecast", query, re.I)) or (
            bool(re.search(r"\bexpect", query, re.I)) and not dates(query)
        )
        restrict = bool(years) and not forward
        chosen = {
            k: d
            for k, d in self.documents.items()
            if not restrict
            or any(
                re.search(r"\bFY" + y + r"\b", d.metadata["fiscal_period"])
                for y in years
            )
        }
        if not chosen or len(chosen) == len(self.documents):
            return self.retriever
        key = tuple(sorted(chosen))
        if key not in self.scoped_cache:
            self.scoped_cache[key] = self.retriever_type(
                [c for c in self.chunks if c["document_id"] in chosen], chosen
            )
        return self.scoped_cache[key]

    def draft(self, english):
        query = lexical_aliases(english)
        retrieved, plan = self.scoped_retriever(english).search(
            query, 4000, 12, 100, True
        )
        packets, packing = select_safe_packets(
            english, render_packets(retrieved, self.documents), self.tokenizer, 7400, 8
        )
        self.verify(packets)
        return {
            "query": english,
            "plan": dict(
                plan,
                scope_years=constraints(english)["fiscal_years"],
                lexical_alias_query=query,
            ),
            "context": packets,
            "packing": packing,
            "prompt": prompt_for_query(english, packets)[0],
        }

    def final(self, english, packets, draft):
        focused, audit = self.direct(english)
        if focused:
            return {
                "context": focused,
                "packing": {"policy": "complete_direct_needs"},
                "repair_info": audit,
            }
        return super().final(english, packets, draft)
