"""Literal association checks and unanchored retry; no corpus/Gold/answer data."""

import calendar
import json
import re
from datetime import date

from . import chinese_closure_frontend as prior
from . import chinese_normalized_frontend as readable
from .chinese_frontend import TRANSLATION_SCHEMA, constraints

MONTHS = {
    s.lower(): i
    for i in range(1, 13)
    for s in [calendar.month_name[i], calendar.month_abbr[i]]
}
M = r"(" + "|".join(sorted(MONTHS, key=len, reverse=True)) + r")\.?"


def date_associations(text):
    full = set()
    months = set()
    for p in [
        r"\b(20\d{2})\s*[-/]\s*(\d{1,2})\s*[-/]\s*(\d{1,2})\b",
        r"(20\d{2})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日",
    ]:
        for m in re.finditer(p, text):
            full.add(date(int(m[1]), int(m[2]), int(m[3])).isoformat())
    for m in re.finditer(r"\b" + M + r"\s+(\d{1,2}),?\s+(20\d{2})\b", text, re.I):
        full.add(date(int(m[3]), MONTHS[m[1].lower()], int(m[2])).isoformat())
    months |= {d[:7] for d in full}
    for m in re.finditer(r"(20\d{2})\s*年\s*(\d{1,2})\s*月", text):
        months.add(f"{int(m[1]):04d}-{int(m[2]):02d}")
    for m in re.finditer(r"\b" + M + r"\s+(20\d{2})\b", text, re.I):
        months.add(f"{int(m[2]):04d}-{MONTHS[m[1].lower()]:02d}")
    return {"full_dates": sorted(full), "month_years": sorted(months)}


def validate(question, raw):
    result = prior.validate(question, raw)
    english = result.get("english_query")
    if not english:
        return result
    errors = list(result["errors"])
    original = constraints(question)
    translated = constraints(english)
    # Single-issuer comparative ellipsis: '與2024年比較', not calendar/date scope.
    allowed = set(
        result.get("fiscal_scope_bounds", {}).get("allowed", original["fiscal_years"])
    )
    if len(original["companies"]) == 1 and original["fiscal_years"]:
        for m in re.finditer(
            r"(?:與|与)\s*(20\d{2})(?:年)?\s*(?:相比|比較|比较)", question
        ):
            if not re.search(r"曆年|历年|calendar", m[0], re.I):
                allowed.add(m[1])
    required = set(original["fiscal_years"])
    actual = set(translated["fiscal_years"])
    if required <= actual <= allowed:
        errors = [e for e in errors if e != "fiscal_years_changed"]
    try:
        a, b = date_associations(question), date_associations(english)
    except ValueError:
        return dict(result, accepted=False, errors=errors + ["invalid_literal_date"])
    for field in ["full_dates", "month_years"]:
        if a[field] and a[field] != b[field]:
            errors.append(field + "_association_changed")
    return dict(
        result,
        accepted=not errors,
        errors=errors,
        original_date_associations=a,
        translated_date_associations=b,
        fiscal_comparison_allowlist=sorted(allowed),
        semantic_certified=False,
    )


def repair_prompt(question, previous_raw, checked):
    # Do not repeat a bad candidate: it anchored USD date/scale mistakes in R2.
    canonical = readable.normalized_question(question)
    return (
        "Translate this user request faithfully into English for document retrieval only. "
        "Return only JSON with english_query. Do not answer or add a factual value. "
        "Canonical company/date/FY/Q literals already in the request must stay at their original semantic roles. "
        "A month-year is a date, never a currency amount. Do not add USD/dollars or thousand/million/billion "
        "unless explicitly present in the original constraints. A plain wafer count must remain wafers. "
        "Preserve negation, single-quarter versus cumulative scope, comparisons and requested explanations. "
        "Do not infer missing fiscal labels from company conventions. "
        "\nORIGINAL REQUEST: "
        + json.dumps(canonical, ensure_ascii=False)
        + "\nORIGINAL CONSTRAINTS: "
        + json.dumps(constraints(question), ensure_ascii=False)
        + "\nDATE ASSOCIATIONS: "
        + json.dumps(date_associations(question))
        + "\nSCHEMA: "
        + json.dumps(TRANSLATION_SCHEMA)
    )
