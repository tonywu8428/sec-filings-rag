"""G5 source lookup form normalization; original reader query/text untouched."""

import re

from .faceted_financial_source import FacetedFinancialSource
from .grounded_frontend_v5 import canonical_issuer_symbols


def normalize_lookup(query):
    query = canonical_issuer_symbols(query)
    return re.sub(
        r"^\s*(?:please\s+)?(?:list|show|provide|report)\s+(?:me\s+)?(?:the\s+)?",
        "What is ",
        query,
        flags=re.I,
    )


class QueryFormFinancialSource(FacetedFinancialSource):
    def direct(self, query):
        normalized = normalize_lookup(query)
        packets, audit = super().direct(normalized)
        return packets, dict(
            audit, lookup_form_normalized=normalized != query, lookup_query=normalized
        )

    def scoped_retriever(self, query):
        return super().scoped_retriever(normalize_lookup(query))

    def draft(self, query):
        return super().draft(normalize_lookup(query))

    def final(self, query, packets, draft):
        return super().final(normalize_lookup(query), packets, draft)
