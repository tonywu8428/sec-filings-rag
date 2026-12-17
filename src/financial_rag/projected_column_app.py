"""Optional source-receipted missing-unit display; immutable Qwen raw output."""

import re
from pathlib import Path

from .chinese_pipeline import save_result
from .source_unit_binding import decimal_literal


def bind_projected_unit(raw, packets):
    out = {
        "raw_output": raw,
        "rendered_output": raw,
        "changed": False,
        "policy": "projected_source_unit_v1",
        "numeric_value_changed": False,
    }
    if len(packets) != 1 or not packets[0].get("column_projection"):
        return out
    p = packets[0]
    r = p["column_projection"]
    cell = r["selected_cell"]
    spans = p["source_spans"]
    if not any(
        s["start_char"] <= cell["start_char"]
        and s["end_char"] >= cell["end_char"]
        and s["text"][
            cell["start_char"] - s["start_char"] : cell["end_char"] - s["start_char"]
        ]
        == cell["text"]
        for s in spans
    ):
        return out
    if (
        r["literal_unit_caption"] not in spans
        or r["currency_witness"] not in spans
        or "$" not in r["currency_witness"]["text"]
    ):
        return out
    if re.search(
        r"million|billion|thousand|百萬|百万|十億|十亿|億|亿|萬|万|EUR|歐元|欧元|日圓|日元",
        raw,
        re.I,
    ):
        return out
    masked = raw
    for pattern in [
        r"\[[^\]\n]+\]",
        r"20\d{2}\s*[-/]\s*\d{1,2}\s*[-/]\s*\d{1,2}",
        r"20\d{2}\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日",
        r"\b(?:FY\s*)?20\d{2}\b",
    ]:
        masked = re.sub(pattern, lambda m: " " * len(m[0]), masked, flags=re.I)
    ns = list(re.finditer(r"(?<![\d.])[+-]?\d[\d,]*(?:\.\d+)?", masked))
    if len(ns) != 1 or decimal_literal(ns[0][0]) != decimal_literal(cell["text"]):
        return out
    a, b = ns[0].span()
    literal = raw[a:b]
    dollar = "" if re.search(r"\$\s*$", raw[:a]) else "$"
    return dict(
        out,
        rendered_output=raw[:a] + dollar + literal + " million" + raw[b:],
        changed=True,
        receipt=r,
    )


class ProjectedColumnApp:
    def __init__(self, inner):
        self.inner = inner

    def answer(self, question, out):
        result = self.inner.answer(question, Path(out) / "base")
        bound = bind_projected_unit(result["raw_output"], result["context"])
        if bound["changed"]:
            result = dict(
                result,
                rendered_output=bound["rendered_output"],
                projected_unit_binding=bound,
                output_origin="source_bound_formatting",
                raw_model_output_preserved=True,
            )
        return save_result(out, result)
