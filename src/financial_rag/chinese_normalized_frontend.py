"""Readable canonical literals instead of opaque MT tokens; no corpus/Gold."""

import re

from . import chinese_frontend as old
from . import chinese_literals as lit


def canonical(text):
    # Demonstrative/relative one-quarter phrases are NOT named first quarters.
    text = re.sub(
        r"(這|这|該|该|每|前|上|最新|最近)一季(?:度)?", lambda m: m[1] + "季度", text
    )
    return lit.canonical(text)


def normalized_question(question):
    p = lit.protect_query(canonical(question))
    return lit.restore(p["masked_query"], p["literals"], spaced=True)


def prompt(question):
    return old.translation_prompt(normalized_question(question))


def validate(question, raw):
    result = old.validate_translation(canonical(question), raw)
    if not result.get("english_query"):
        return result
    english = result["english_query"]
    r = lit.validate_translation(canonical(question), english)
    explicit = set(old.constraints(canonical(question))["fiscal_years"])
    allowed = set(lit.fiscal_scope_years(canonical(question)))
    translated = set(old.constraints(lit.canonical(english))["fiscal_years"])
    # A shared comparison FY is allowed, not mandatory. Forcing both sides to
    # infer it identically introduced another false rejection in r4.
    errors = [e for e in r["errors"] if e != "fiscal_years_changed"]
    if not explicit <= translated <= allowed:
        errors.append("fiscal_years_changed")
    return dict(
        r,
        accepted=not errors,
        errors=errors,
        fiscal_scope_bounds={
            "required": sorted(explicit),
            "allowed": sorted(allowed),
            "translated": sorted(translated),
        },
        semantic_certified=False,
    )
