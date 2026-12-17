"""G5 literal issuer alias and cumulative-quarter equivalence; no answers/Gold."""

import json
import re

from . import grounded_frontend_v4 as prior
from .chinese_frontend import constraints

WORDS = {
    "一": 1,
    "二": 2,
    "兩": 2,
    "两": 2,
    "三": 3,
    "四": 4,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
}
CUM = re.compile(
    r"前\s*([二兩两三四2-4])\s*(?:個|个)?\s*(?:財政|财政|財|财)?季(?:度)?|\bfirst\s+(two|three|four|[2-4])\s+(?:fiscal\s+)?quarters?\b",
    re.I,
)


def canonical_issuer_symbols(text):
    # All existing aliases already cover AMD/INTC/AVGO; NVDA was missing.
    return re.sub(r"\bNVDA\b", "NVIDIA", text, flags=re.I)


def cumulative_quarters(text):
    found = []
    for m in CUM.finditer(text):
        s = (m[1] or m[2]).lower()
        found.append(int(s) if s.isdigit() else WORDS[s])
    return sorted(set(found))


def validate(question, raw):
    try:
        payload = json.loads(raw)
    except (ValueError, TypeError):
        return prior.validate(question, raw)
    if not isinstance(payload, dict) or not isinstance(
        payload.get("english_query"), str
    ):
        return prior.validate(question, raw)
    english = canonical_issuer_symbols(payload["english_query"])
    canonical = canonical_issuer_symbols(question)
    result = prior.validate(
        canonical, json.dumps(dict(payload, english_query=english), ensure_ascii=False)
    )
    if not result.get("english_query"):
        return result
    a, b = cumulative_quarters(canonical), cumulative_quarters(english)
    errors = list(result["errors"])
    if a or b:
        if a != b:
            errors.append("cumulative_quarters_changed")
        elif (
            constraints(CUM.sub(" ", canonical))["quarters"]
            == constraints(CUM.sub(" ", english))["quarters"]
        ):
            errors = [e for e in errors if e != "quarters_changed"]
        else:
            errors.append("residual_quarters_changed")
    return dict(
        result,
        accepted=not errors,
        errors=errors,
        original_cumulative_quarters=a,
        translated_cumulative_quarters=b,
        issuer_alias_normalization={
            "original": question != canonical,
            "translation": payload["english_query"] != english,
        },
        pre_alias_english_query=payload["english_query"],
        semantic_certified=False,
    )


repair_prompt = prior.repair_prompt
