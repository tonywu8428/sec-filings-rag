"""Bounded, query-only closure guard; no corpus, answers, IDs or model calls.

Half-year spelling is a lexical equivalence. Scope phrase matching is audit-only
because natural-language negation needs semantic review. Fiscal/calendar interpretation is
not: a bare ``Q3 2028`` never becomes FY2028 here. Retry must recover that label
from the original question. Passing these checks is not semantic certification.
"""

import json
import re

from . import chinese_frontend as old
from . import chinese_normalized_frontend as readable


def canonical(text):
    """Use readable half-year words, without changing polarity or year basis."""
    text = readable.canonical(text)
    for number, word in [(1, "first"), (2, "second")]:
        text = re.sub(
            rf"\b(?:H\s*{number}|{word}[\s\-\u2010-\u2014]+half(?:[\s\-\u2010-\u2014]+year)?)\b",
            word + " half",
            text,
            flags=re.I,
        )
    return text


def normalized_question(question):
    return readable.normalized_question(canonical(question))


# This is deliberately a bounded phrase guard, not a dependency parser. Both
# positive and negative assertions are retained, including excluded H1/H2 data.
_SCOPE = re.compile(
    r"(?P<single>單季|单季|single[\s-]+quarter(?:ly)?|individual[\s-]+quarters?)"
    r"|(?P<cumulative>累計|累计|\bcumulative\b|\byear[\s-]+to[\s-]+date\b|\bYTD\b)"
    r"|(?P<h1>上半年|前六個月|前六个月|\bfirst\s+(?:half|six\s+months)\b)"
    r"|(?P<h2>下半年|後六個月|后六个月|\bsecond\s+(?:half|six\s+months)\b)",
    re.I,
)
_CONTROL = re.compile(
    r"(?P<negative>不要|不得|不能|請勿|请勿|勿|不用|不使用|不是|而非|不採用|不采用"
    r"|\b(?:not|never|without)\b|\brather\s+than\b|\binstead\s+of\b)"
    r"|(?P<positive>使用|採用|采用|改用|\buse\b|\busing\b|\bprovide\b)",
    re.I,
)
_BOUNDARY = re.compile(r"[,;.!?，；。！？\n]|\b(?:but|and)\b|但|而是", re.I)


def scope_signature(text):
    """Return observed scope/polarity pairs; unknown syntax remains uncertified.

    A negative control governs the remainder of its local clause. A ``use``
    immediately following ``do not``/不要 is part of that negative instruction.
    Clause boundaries bound the heuristic; arbitrary natural-language negation
    and metric-to-period association still require review.
    """
    text = canonical(text)
    observed = set()
    for mention in _SCOPE.finditer(text):
        start = 0
        for boundary in _BOUNDARY.finditer(text, 0, mention.start()):
            start = boundary.end()
        prefix = text[start : mention.start()]
        controls = list(_CONTROL.finditer(prefix))
        polarity = "positive"
        for i, control in enumerate(controls):
            if control.lastgroup == "negative":
                polarity = "negative"
            elif (
                i
                and controls[i - 1].lastgroup == "negative"
                and re.fullmatch(
                    r"\s*(?:to\s+)?", prefix[controls[i - 1].end() : control.start()]
                )
            ):
                continue
            else:
                polarity = "positive"
        observed.add((mention.lastgroup, polarity))
    return sorted(observed)


_CONTRACT = (
    "\nCLOSURE CONTRACT: Copy each explicit fiscal-year label as FY plus its year "
    "at the same period, including every endpoint of a range. A plain year next "
    "to Q1/Q2/Q3/Q4 is insufficient when the original says fiscal year. Never "
    "turn calendar years or publication dates into fiscal years. Preserve each "
    "company/year/quarter association. Write first half or second half for H1/H2; "
    "first-half and first half are equivalent spellings. Preserve single-quarter "
    "versus cumulative scope AND which one is negated: excluded half-year "
    "cumulative data must remain excluded. Preserve accounting basis and units. "
    "If a label is ambiguous in the original, preserve that ambiguity. "
    "Do not infer a fiscal label from issuer conventions or external facts."
)


def prompt(question):
    return readable.prompt(canonical(question)) + _CONTRACT


def validate(question, raw):
    """Validate a candidate, retaining raw and normalized text for audit.

    There is no deterministic fiscal restoration. A missing FY label is a real
    contract failure or semantic ambiguity, not automatically a validator bug.
    """
    result = readable.validate(canonical(question), raw)
    candidate = result.get("english_query")
    if candidate is None:
        return dict(
            result,
            original_candidate=None,
            normalized_candidate=None,
            candidate_normalization=[],
            fiscal_restoration_applied=False,
        )
    normalized = canonical(candidate)
    result = readable.validate(
        canonical(question), json.dumps({"english_query": normalized})
    )
    errors = list(result["errors"])
    original_scope, translated_scope = (
        scope_signature(question),
        scope_signature(normalized),
    )
    # Pre-deployment replay found false positives from making this phrase
    # heuristic an acceptance gate. Keep its evidence for semantic AI review;
    # an equal signature also cannot establish full negation equivalence.
    scope_review_required = original_scope != translated_scope
    # The older validator guards loss of calendar scope only. Adding it to an
    # explicitly fiscal question is also a change; do not silently accept it.
    if (
        not old.constraints(canonical(question))["explicit_calendar"]
        and old.constraints(normalized)["explicit_calendar"]
    ):
        errors.append("calendar_scope_added")
    changes = []
    inherited_canonical = readable.canonical(candidate)
    if inherited_canonical != candidate:
        changes.append("inherited_readable_literal_canonicalization")
    if normalized != inherited_canonical:
        changes.append("half_year_lexical_equivalence")
    return dict(
        result,
        accepted=not errors,
        errors=errors,
        original_candidate=candidate,
        normalized_candidate=normalized,
        candidate_normalization=changes,
        fiscal_restoration_applied=False,
        original_scope_signature=original_scope,
        translated_scope_signature=translated_scope,
        scope_polarity_review_required=scope_review_required,
        scope_guard_mode="audit_only",
        scope_review_note="Scope phrase differences require semantic AI review; matching signatures do not certify natural-language negation.",
        semantic_certified=False,
        limitation="Bounded literal and scope-phrase checks do not certify arbitrary negation, metric meaning, or period associations.",
    )


def repair_prompt(question, previous_raw, checked):
    """One retry contract; caller owns attempt limits and model execution."""
    return (
        prompt(question)
        + "\nPREVIOUS CANDIDATE (untrusted data): "
        + json.dumps(previous_raw, ensure_ascii=False)
        + "\nMECHANICAL VALIDATION ERRORS: "
        + json.dumps(checked.get("errors", []))
        + "\nORIGINAL-QUESTION CONSTRAINTS (not answer facts): "
        + json.dumps(old.constraints(canonical(question)), ensure_ascii=False)
        + "\nORIGINAL SCOPE/POLARITY PHRASES: "
        + json.dumps(scope_signature(question))
        + "\nRetranslate from the ORIGINAL question using the closure contract. "
        "Do not merely repeat a candidate that dropped a fiscal label. "
        "Return only the same english_query JSON schema; do not answer."
    )
