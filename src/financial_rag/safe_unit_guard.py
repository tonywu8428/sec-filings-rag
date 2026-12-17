"""Versioned sidecar; no frozen source edits, value correction or scorer changes."""

import re

from .projected_column_app import bind_projected_unit as frozen_projected
from .source_unit_binding import bind_units as frozen_bind

VERSION = "unit_dimension_guard_v1"
FOREIGN = (
    r"(?<![A-Za-z])(?:CNY|RMB|TWD|JPY|EUR|GBP|HKD|CAD|AUD|SGD|KRW|CHF)(?![A-Za-z])"
    r"|(?:NT|HK|CA|AU|SG)\$|€|£|¥|￥|人民幣|人民币|歐元|欧元|英鎊|英镑|新臺幣|新台幣|新台币|港元|日圓|日元|加元|澳元|韓元|韩元"
    r"|\b(?:euros?|yen|yuan|pounds?)\b"
)


def incompatible_dimensions(raw, metric=None):
    reasons = []
    if re.search(
        r"%|％|\bpercent(?:age)?\b|百分|\bbasis\s+points?\b|基點|基点", raw, re.I
    ):
        reasons.append("explicit_ratio_not_monetary_amount")
    if re.search(FOREIGN, raw, re.I):
        reasons.append("explicit_non_USD_currency")
    if re.search(r"\d[\d,.]*\s*(?:股|shares?\b)", raw, re.I):
        reasons.append("explicit_share_count_not_monetary_amount")
    if metric != "eps" and re.search(r"\bper\s+share\b|每股", raw, re.I):
        reasons.append("per_share_dimension_for_non_EPS_metric")
    if re.search(r"\d[\d,.]*\s*元(?![A-Za-z])", raw):
        reasons.append("unqualified_currency_unit")
    return reasons


def guard_proposal(raw, proposal, metric=None):
    reasons = incompatible_dimensions(raw, metric)
    audit = {
        "policy": VERSION,
        "incompatible_dimensions": reasons,
        "vetoed": bool(reasons and proposal.get("changed")),
        "does_not_certify_answer_correctness": True,
    }
    if audit["vetoed"]:
        return dict(
            proposal,
            raw_output=raw,
            rendered_output=raw,
            changed=False,
            reason="explicit_dimension_formatting_veto",
            upstream_proposed_output=proposal["rendered_output"],
            formatting_guard=audit,
        )
    return dict(proposal, formatting_guard=audit)


def bind_units(raw, packets, metric):
    return guard_proposal(raw, frozen_bind(raw, packets, metric), metric)


def bind_projected_unit(raw, packets):
    metric = (
        packets[0].get("column_projection", {}).get("metric")
        if len(packets) == 1
        else None
    )
    return guard_proposal(raw, frozen_projected(raw, packets), metric)
