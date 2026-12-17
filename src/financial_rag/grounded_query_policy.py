"""Query/corpus-only ambiguity witness; no Gold or answer-value lookup."""

import re

from .chinese_frontend import constraints, explicit_ambiguity


def ambiguity(question, documents):
    explicit = explicit_ambiguity(question)
    if explicit:
        return dict(explicit, policy="existing_explicit_ambiguity")
    c = constraints(question)
    if c["basis_mentions"]:
        return None
    if re.search(r"同時|同时|兩種|两种|兩者|两者|both", question, re.I):
        return None
    metric = None
    for name, pat in [
        ("gross_margin", r"毛利率|gross margin"),
        ("net_income", r"淨利|净利|net income|net profit"),
        ("eps", r"每股盈餘|每股盈余|每股虧損|每股亏损|\bEPS\b|earnings per share"),
    ]:
        if re.search(pat, question, re.I):
            metric = name
    if metric is None:
        return None
    if not re.search(r"多少|數字|数字|\bwhat\b|\bhow much\b", question, re.I):
        return None
    if (
        len(c["companies"]) != 1
        or len(c["fiscal_years"]) != 1
        or len(c["quarters"]) != 1
    ):
        return None
    issuer, year, quarter = c["companies"][0], c["fiscal_years"][0], c["quarters"][0]
    needle = {
        "gross_margin": r"gross margin",
        "net_income": r"net (?:income|earnings|profit)",
        "eps": r"earnings per share|diluted EPS",
    }[metric]
    witnesses = []
    for d in documents.values():
        if d.ticker != issuer or d.metadata["document_type"] != "earnings_release":
            continue
        if not re.search(
            r"\bFY" + year + r"\s+Q" + quarter + r"\b", d.metadata["fiscal_period"]
        ):
            continue
        if (
            re.search(needle, d.body, re.I)
            and re.search(r"\bnon[- ]?GAAP\b", d.body, re.I)
            and re.search(r"\bGAAP\b", d.body)
        ):
            witnesses.append(
                {"document_id": d.document_id, "source_url": d.metadata["source_url"]}
            )
    if not witnesses:
        return None
    return {
        "policy": "source_witnessed_accounting_basis_ambiguity",
        "dimensions": ["accounting_basis"],
        "response": "您要查 GAAP 還是 non-GAAP 口徑？該期官方財報同時呈現兩種口徑，請指定；也可以要求兩者並列。",
        "witnesses": witnesses,
        "numerical_answer_generated": False,
    }
