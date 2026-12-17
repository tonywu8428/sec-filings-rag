"""Metadata-only scope resolution around the frozen Chinese QA core.

No question IDs, answer facts, Gold, external data or model-selection decisions.
Latest means latest retained reporting period, never latest in the real world.
"""

import re

from .chinese_frontend import constraints, normalized


def resolve_scope(question, documents):
    text = normalized(question)
    c = constraints(text)
    latest = re.search(
        r"最新(?:一)?季(?:度)?|最近(?:一)?季(?:度)?|\b(?:latest|most recent)\s+quarter\b",
        text,
        re.I,
    )
    if latest:
        c = constraints(text[: latest.start()] + text[latest.end() :])
    relative = re.search(
        r"今年|去年|本季|上季|這季|这季|上一季|\b(?:this year|last year|this quarter|last quarter)\b",
        text,
        re.I,
    )
    if relative and not c["fiscal_years"] and not re.search(r"20\d{2}", text):
        return {
            "action": "clarify",
            "response": "請指定公司與財年／曆年、季度；「今年／上季」無法直接對應各公司的財年。也可以明確問「資料集最新一季」。",
            "reason": "unanchored_relative_period",
        }
    if not c["companies"] and re.search(
        r"他們|他们|它們|它们|該公司|该公司|這家公司|这家公司|這份文件|这份文件", text
    ):
        return {
            "action": "clarify",
            "response": "請指出公司及報告期間，或指定要查的文件；本介面不會猜測前一句指的是哪家公司。",
            "reason": "unanchored_reference_stateless_interface",
        }
    if not latest:
        return {
            "action": "forward",
            "resolved_query": question,
            "reason": "no_relative_scope_rewrite",
        }
    if c["quarters"]:
        return {
            "action": "forward",
            "resolved_query": question,
            "reason": "explicit_quarter_retained",
        }
    issuers = c["companies"]
    if not issuers and re.search(
        r"四家公司|四家|所有公司|全部公司|all companies|four companies", text, re.I
    ):
        issuers = sorted({d.ticker for d in documents.values()})
    if not issuers:
        return {
            "action": "clarify",
            "response": "您要查哪家公司的最新一季？本資料集包含 NVIDIA、AMD、Intel 與 Broadcom。",
            "reason": "latest_issuer_missing",
        }
    if len(c["fiscal_years"]) > 1 or (
        re.search(r"20\d{2}", text) and not c["fiscal_years"]
    ):
        return {
            "action": "clarify",
            "response": "請確認「最新」是指資料集最新報告期間，還是指定曆年／截至日以前的資料；兩者可能不同。",
            "reason": "latest_as_of_scope_not_assumed",
        }
    selected = []
    for ticker in issuers:
        eligible = []
        for d in documents.values():
            m = re.search(
                r"FY(20\d{2})\s+Q([1-4]).*?(20\d{2}-\d{2}-\d{2})",
                d.metadata["fiscal_period"],
            )
            if d.ticker != ticker or not m:
                continue
            if c["fiscal_years"] and m[1] not in c["fiscal_years"]:
                continue
            eligible.append((m[3], d.metadata["filing_or_publication_date"], d, m))
        if not eligible:
            return {
                "action": "clarify",
                "response": "本資料集中沒有可確認的指定公司／財年季度資料。請指定已保留的報告期間。",
                "reason": "no_retained_quarter_for_scope",
            }
        end, published, d, m = max(
            eligible, key=lambda x: (x[0], x[1], x[2].document_id)
        )
        selected.append(
            {
                "ticker": ticker,
                "company": d.company,
                "fiscal_year": m[1],
                "quarter": m[2],
                "period_end": end,
                "published": published,
                "document_id": d.document_id,
                "source_url": d.metadata["source_url"],
            }
        )
    label = "；".join(
        f"{x['company']} FY{x['fiscal_year']} Q{x['quarter']}" for x in selected
    )
    resolved = text[: latest.start()] + label + text[latest.end() :]
    return {
        "action": "resolve_latest_retained",
        "resolved_query": resolved,
        "selected_periods": selected,
        "reason": "latest_retained_reporting_period_not_real_time",
        "notice": "「最新」僅指本資料集已保留的最新報告期間，並非即時財報。",
    }
