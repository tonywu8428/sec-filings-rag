"""Conservative source-bound display units, with immutable model text retained.

Never selects an answer value. Only an already generated single literal that
exists in an actually supplied unique direct-statement row may gain its explicit
source scale/currency. Wrong numbers or explicitly stated units are not repaired.
No Gold, query ID, numeric tolerance, arithmetic or external knowledge.
"""

import re
from decimal import Decimal, InvalidOperation

from .financial_table_locator import METRICS, row_header
from .table_context_repair import cells

MONEY = {"cash", "inventory", "assets", "rd", "revenue"}


def decimal_literal(text):
    value = re.sub(r"[$,\s]", "", text)
    if value.startswith("(") and value.endswith(")"):
        value = "-" + value[1:-1]
    try:
        return Decimal(value)
    except InvalidOperation:
        return None


def bind_units(raw_output, packets, metric):
    result = {
        "raw_output": raw_output,
        "rendered_output": raw_output,
        "changed": False,
        "semantic_correctness_certified": False,
        "policy": "source_unit_binding_v1",
    }
    if len(packets) != 1 or metric not in MONEY | {"eps"}:
        return dict(result, reason="not_single_supported_metric_packet")
    p = packets[0]
    body = p.get("source_text", "")
    if not body:
        return dict(result, reason="no_actual_source_text")
    labels = [
        value
        for line in body.splitlines()
        for value in (cells(line) if line.lstrip().startswith("|") else [line.strip()])
    ]
    title = r"(?:condensed\s+)?consolidated\s+(?:condensed\s+)?(?:statements of (?:income|operations)|balance sheets?)(?: and other information)?(?:\s*[—–-]\s*unaudited)?"
    if not any(re.fullmatch(title, line, re.I) for line in labels):
        return dict(result, reason="no_literal_original_statement_title")
    matches = []
    headers_seen = []
    for match in re.finditer(r"^\|[^\n]*\|[^\S\n]*$", body, re.M):
        text = match[0]
        c = cells(text)
        if row_header(text):
            headers_seen.append(text)
            continue
        if not c or not re.search(METRICS[metric][1], c[0], re.I):
            continue
        if metric == "eps" and c[0].lower() == "diluted":
            if (
                not headers_seen
                or not re.search(r"per share", headers_seen[-1], re.I)
                or re.search(
                    r"shares (?:used|outstanding)|weighted.average",
                    headers_seen[-1],
                    re.I,
                )
            ):
                continue
        matches.append(match)
    if len(matches) != 1:
        return dict(result, reason="no_unique_literal_metric_row_in_supplied_source")
    selected = matches[0]
    row = selected[0]
    headers = body[: selected.start()]
    captions = list(
        re.finditer(r"[^\n]*(?:in millions|in thousands)[^\n]*", headers, re.I)
    )
    scales = {
        ("million" if re.search("millions", m[0], re.I) else "thousand")
        for m in captions
    }
    if len(scales) != 1 or "$" not in row:
        # Some target rows inherit $ only from the table, not their own row.
        # Fail closed rather than infer a currency or make an unsupported edit.
        return dict(result, reason="no_unique_literal_scale_and_currency")
    if metric == "eps" and not re.search(r"per share", headers, re.I):
        return dict(result, reason="eps_unit_not_explicit")
    if metric in MONEY and re.search(
        r"million|billion|thousand|百萬|百万|十億|十亿|億|亿|萬|万", raw_output, re.I
    ):
        return dict(result, reason="explicit_scale_preserved_even_if_wrong")
    if metric == "eps" and re.search(r"\$|\bUSD\b|美元", raw_output, re.I):
        return dict(result, reason="eps_currency_already_explicit")
    values = {decimal_literal(c) for c in row.strip().strip("|").split("|")}
    values.discard(None)
    masked = raw_output
    # Keep character offsets unchanged while excluding citations and scope dates.
    for pattern in [
        r"\[[^\]\n]+\]",
        r"20\d{2}\s*[-/]\s*\d{1,2}\s*[-/]\s*\d{1,2}",
        r"20\d{2}\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日",
        r"\b(?:FY\s*)?20\d{2}\b",
        r"第\s*[1-4]\s*季",
        r"\bQ[1-4]\b",
    ]:
        masked = re.sub(pattern, lambda m: " " * len(m[0]), masked, flags=re.I)
    numbers = list(re.finditer(r"(?<![\d.])[+-]?\d[\d,]*(?:\.\d+)?", masked))
    if len(numbers) != 1 or decimal_literal(numbers[0][0]) not in values:
        return dict(result, reason="not_one_generated_literal_matching_source_row")
    n = numbers[0]
    start, end = n.span()
    literal = raw_output[start:end]
    has_dollar = bool(re.search(r"\$\s*$", raw_output[:start]))
    if metric == "eps":
        replacement = ("$" if not has_dollar else "") + literal
        if not re.search(r"每股|per share|\bEPS\b", raw_output, re.I):
            replacement += " per share"
    else:
        replacement = (
            ("$" if not has_dollar else "") + literal + " " + next(iter(scales))
        )
    rendered = raw_output[:start] + replacement + raw_output[end:]
    return dict(
        result,
        rendered_output=rendered,
        changed=rendered != raw_output,
        reason="literal_value_unchanged_source_unit_bound",
        receipt={
            "document_id": p["document_id"],
            "generated_literal": literal,
            "source_row": row,
            "literal_unit_caption": captions[0][0],
            "original_numeric_char_span": [start, end],
            "numeric_value_selected_by_program": False,
            "explicit_source_unit_added": replacement.replace(
                literal, "{unchanged value}"
            ),
        },
    )
