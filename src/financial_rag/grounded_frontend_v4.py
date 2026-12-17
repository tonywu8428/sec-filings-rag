"""G4: bounded shared-year Chinese date association; G3 preserved unchanged."""

import re
from datetime import date

from . import grounded_frontend_v3 as prior

# Only a contiguous, forward-order Chinese date list shares the explicit year.
# Never infer a year across sentences, different explicit years or a year boundary.
START = re.compile(r"(20\d{2})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日")
NEXT = re.compile(r"\s*(?:及|和|與|与|、|以及|到|至)\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日")


def date_associations(text):
    result = prior.date_associations(text)
    full = set(result["full_dates"])
    months = set(result["month_years"])
    for m in START.finditer(text):
        year = int(m[1])
        last = date(year, int(m[2]), int(m[3]))
        pos = m.end()
        while (n := NEXT.match(text, pos)) is not None:
            current = date(year, int(n[1]), int(n[2]))
            if current < last:
                break
            full.add(current.isoformat())
            months.add(current.isoformat()[:7])
            last = current
            pos = n.end()
    return {"full_dates": sorted(full), "month_years": sorted(months)}


def validate(question, raw):
    result = prior.validate(question, raw)
    english = result.get("english_query")
    if not english:
        return result
    try:
        a, b = date_associations(question), date_associations(english)
    except ValueError:
        return dict(
            result,
            accepted=False,
            errors=list(dict.fromkeys(result["errors"] + ["invalid_literal_date"])),
        )
    errors = [
        e
        for e in result["errors"]
        if e
        not in ["full_dates_association_changed", "month_years_association_changed"]
    ]
    for field in ["full_dates", "month_years"]:
        if a[field] and a[field] != b[field]:
            errors.append(field + "_association_changed")
    return dict(
        result,
        accepted=not errors,
        errors=errors,
        original_date_associations=a,
        translated_date_associations=b,
        date_parser_version="contiguous_shared_year_v1",
    )


repair_prompt = prior.repair_prompt
