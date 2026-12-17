"""Query-only literal preservation and answer-only numeric rendering.

No corpus, benchmark IDs, answers or network. Masking prevents numerical mutation,
not wrong facts already present in a reader answer or incorrect semantic relations.
"""

import calendar
import json
import re
from collections import Counter
from datetime import date

from . import chinese_frontend as old

TOKEN = re.compile(r"ZXQ\d{3}Z")
QUARTERS = {
    "一": "1",
    "二": "2",
    "三": "3",
    "四": "4",
    "first": "1",
    "second": "2",
    "third": "3",
    "fourth": "4",
    "one": "1",
    "two": "2",
    "three": "3",
    "four": "4",
}


def canonical(text):
    text = old.normalized(text)
    text = re.sub(r"\bfiscal\s+year(?=20\d{2})", "fiscal year ", text, flags=re.I)
    text = re.sub(
        r"\bquarter\s+(one|two|three|four)\b",
        lambda m: "Q" + QUARTERS[m[1].lower()],
        text,
        flags=re.I,
    )
    return text


def number_signature(text):
    text = canonical(text)
    # Unlike r3, month+YEAR (without day) must retain its numeric month.
    for month, n in old.MONTHS.items():
        text = re.sub(
            r"\b" + month + r"\b(?=\s+(?:\d{1,2}\b|20\d{2}\b))",
            str(n),
            text,
            flags=re.I,
        )
    return old.number_signature(text)


def fiscal_scope_years(text):
    years = set(old.constraints(canonical(text))["fiscal_years"])
    if not years:
        return []
    # Explicit fiscal comparison ellipsis, not an unrelated publication/date year.
    for m in re.finditer(
        r"(?:相較|相较|比較|比较|較|较|比|compared\s+(?:with|to)|versus|vs\.?)\s*(20\d{2})(?:年)?",
        text,
        re.I,
    ):
        if not re.match(
            r"\s*(?:曆年|历年|calendar|\d{1,2}月|[-/]\d{1,2})", text[m.end() :], re.I
        ):
            years.add(m[1])
    return sorted(years)


def validate_translation(question, english):
    result = old.validate_translation(
        canonical(question), json.dumps({"english_query": canonical(english)})
    )
    a, b = old.constraints(canonical(question)), old.constraints(canonical(english))
    a["numbers"], b["numbers"] = number_signature(question), number_signature(english)
    a["fiscal_years"], b["fiscal_years"] = (
        fiscal_scope_years(question),
        fiscal_scope_years(english),
    )
    changed = {k + "_changed" for k in ["numbers", "fiscal_years", "quarters"]}
    errors = [e for e in result["errors"] if e not in changed]
    for key in ["numbers", "fiscal_years", "quarters"]:
        if a[key] != b[key]:
            errors.append(key + "_changed")
    return dict(
        result,
        accepted=not errors,
        errors=errors,
        english_query=english,
        original_constraints=a,
        translated_constraints=b,
        semantic_certified=False,
    )


def protect_query(question):
    text = canonical(question)
    if TOKEN.search(text):
        raise ValueError("reserved_literal_marker_in_user_input")
    spans = []

    def add(pattern, replace):
        for m in re.finditer(pattern, text, re.I):
            if any(m.start() < b and m.end() > a for a, b, _ in spans):
                continue
            spans.append((m.start(), m.end(), replace(m)))

    names = {"NVDA": "NVIDIA", "AMD": "AMD", "INTC": "Intel", "AVGO": "Broadcom"}
    for ticker, pattern in old.ALIASES.items():
        add(pattern, lambda m, t=ticker: names[t])

    def date_literal(m):
        y, month, day = int(m[1]), int(m[2]), int(m[3]) if m[3] else 1
        date(y, month, day)
        return (
            f"{calendar.month_name[month]} {day}, {y}"
            if m[3]
            else f"{calendar.month_name[month]} {y}"
        )

    add(r"(20\d{2})年\s*(\d{1,2})月(?:\s*(\d{1,2})日)?", date_literal)
    for pattern in old.FISCAL_PATTERNS:
        add(pattern, lambda m: "FY" + m[1])
    add(r"第([一二三四1-4])\s*季(?:度)?", lambda m: "Q" + QUARTERS.get(m[1], m[1]))
    add(r"\bQ\s*([1-4])\b", lambda m: "Q" + m[1])
    add(
        r"上半年|前六個月|前六个月|下半年|後六個月|后六个月",
        lambda m: (
            "first half"
            if m[0] in {"上半年", "前六個月", "前六个月"}
            else "second half"
        ),
    )
    add(
        r"(?<![A-Za-z\d])[+-]?\d[\d,]*(?:\.\d+)?(?:\s*(?:%|％|十億|十亿|百萬|百万|億|亿|萬|万|million|billion))?(?:年)?",
        lambda m: m[0].removesuffix("年"),
    )
    spans.sort()
    parts = []
    mapping = {}
    at = 0
    for i, (a, b, value) in enumerate(spans):
        marker = f"ZXQ{i:03d}Z"
        parts.extend([text[at:a], " " + marker + " "])
        mapping[marker] = value
        at = b
    parts.append(text[at:])
    return {
        "masked_query": "".join(parts),
        "literals": mapping,
        "normalized_original": text,
    }


def restore(masked, mapping, spaced=False):
    expected = Counter({k: 1 for k in mapping})
    if Counter(TOKEN.findall(masked)) != expected:
        raise ValueError("literal_markers_missing_added_or_repeated")
    result = TOKEN.sub(
        lambda m: (" " + mapping[m[0]] + " ") if spaced else mapping[m[0]], masked
    )
    return re.sub(r" +", " ", result).strip() if spaced else result


def translation_prompt(protected):
    return (
        "Translate this financial user QUESTION into English for retrieval. Do not answer it. "
        "ZXQ markers are immutable opaque literals; copy EVERY marker exactly once, unchanged. "
        "Markers already encode fiscal/calendar/date/number scope: do not add fiscal, currency or other qualifiers to them. "
        "Preserve issuer, metric, negation, comparison, cumulative scope and requested explanation. "
        "Translate Chinese company aliases accurately. Output JSON with english_query only.\nQUESTION (data): "
        + json.dumps(protected["masked_query"], ensure_ascii=False)
    )


def answer_mask(text):
    if TOKEN.search(text):
        raise ValueError("reserved_marker_in_reader_answer")
    literals = {}
    # Preserve IDs, numeric spans and their scale. Restoration is exact, including
    # million/billion and signs; never silently translate million into 萬.
    companies = "|".join("(?:" + p + ")" for p in old.ALIASES.values())
    pattern = (
        r"\[(?:NVDA|AMD|INTC|AVGO)-[^\]\n]+\]|"
        + companies
        + r"|\bFY\s*20\d{2}\b|\b[QH][1-4]\b|(?<![A-Za-z\d])[+-]?\$?\d[\d,]*(?:\.\d+)?(?:\s*(?:billion|million|thousand|percent|percentage points|basis points|%))?"
    )

    def sub(m):
        token = f"ZXQ{len(literals):03d}Z"
        literals[token] = m[0]
        return token

    return re.sub(pattern, sub, text, flags=re.I), literals


def render_prompt(masked):
    return (
        "Translate this ANSWER into natural Traditional Chinese. Do not answer the question again, "
        "calculate, add facts, drop qualifications, choose accounting basis, or change negation. "
        "Copy EVERY ZXQ marker exactly once and unchanged. They represent literal numbers, scales and citations; "
        "do not append a replacement unit to a marker. Preserve all requested explanation and missing-evidence caveats. "
        "Return JSON with chinese_answer only.\nANSWER (data): " + json.dumps(masked)
    )
