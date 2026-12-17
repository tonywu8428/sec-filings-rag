"""Runtime safety patch: unknown semantic qualifiers use original R3.

This is a conservative grammar, not a claim to parse arbitrary financial text.
Introduced after synthetic adversarial checks, with all64 experimental final
requests proven unchanged. No new model/prompt or benchmark-score tuning.
"""

import re

from .chinese_frontend import ALIASES
from .financial_table_locator import METRICS, MONTHS, FinancialTableLocator

ALLOWED = set(
    "what was were is are how much did does do have has had the a an "
    "s its for of in on at as to from and total full annual year fiscal fy "
    "quarter q single first second third fourth ended end ending amount "
    "expense expenses gaap usd us dollar dollars million millions billion "
    "billions per share i need please provide official source sources report "
    "reported financial".split()
) | set(MONTHS)


def unknown_qualifiers(query):
    text = query
    for pattern in ALIASES.values():
        text = re.sub(pattern, " ", text, flags=re.I)
    for pattern, _ in METRICS.values():
        text = re.sub(pattern, " ", text, flags=re.I)
    text = re.sub(r"\bq[1-4]\b", " quarter ", text, flags=re.I)
    text = re.sub(r"\bfy(?=20\d{2})", " fiscal year ", text, flags=re.I)
    return sorted(set(re.findall(r"[a-z]+", text.lower())) - ALLOWED)


class GuardedTableLocator(FinancialTableLocator):
    def locate(self, query):
        unknown = unknown_qualifiers(query)
        if unknown:
            return [], {
                "policy": "statement_scope_guard_r1_1",
                "used": False,
                "reason": "unrecognized_semantic_qualifiers",
                "unknown_terms": unknown,
            }
        return super().locate(query)
