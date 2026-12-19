"""Unified goal-stage candidate: faithful frontend, scoped sources, unit receipts.

Single model and query-only API. Evidence generation and optional deterministic
formatting remain separately inspectable. No benchmark/Gold/answer keys.
"""

import fcntl
import hashlib
from pathlib import Path

from . import chinese_closure_frontend as frontend
from .chinese_app import resolve_scope
from .chinese_frontend import (
    TRANSLATION_SCHEMA,
    has_chinese,
    normalized,
    retrieval_intent,
    translation_prompt,
)
from .chinese_pipeline import chinese_prompt, save_result
from .financial_table_locator import intent
from .grounded_query_policy import ambiguity
from .local_runtime import immutable_json
from .scoped_financial_source import ScopedFinancialSource
from .source_unit_binding import bind_units
from .table_context_repair import REVISION_BUDGET


def has_draft_headroom(packing, output_cap):
    """Keep the historical path near the limit or after any evidence was dropped.

    Reserve one generation plus a second cap for retokenization uncertainty.
    This is a conservative heuristic, not an equivalence proof for new inputs.
    """
    return (
        packing.get("omitted_indexes") == []
        and packing["expected_prompt_tokens"] + 2 * output_cap <= REVISION_BUDGET
    )


class ConfiguredChineseRAG:
    def __init__(
        self,
        root,
        config,
        runtime,
        source=None,
        frontend_module=None,
        policy_version="configured_chinese_rag",
        allow_draft_skip=False,
    ):
        self.allow_draft_skip = allow_draft_skip
        self.frontend = frontend_module or frontend
        self.policy_version = policy_version
        self.root, self.config, self.runtime = Path(root), config, runtime
        self.source = source or ScopedFinancialSource(root, runtime.tokenizer)

    def answer(self, question, out):
        with (self.root / self.config["runtime_lock_path"]).open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return self._answer(question, Path(out))

    def _answer(self, question, out):
        if (
            not isinstance(question, str)
            or not question.strip()
            or len(question) > self.config["max_query_characters"]
        ):
            raise ValueError("invalid_or_oversized_question")
        original = question
        scope = resolve_scope(question, self.source.documents)
        result = {
            "original_query": original,
            "pipeline_version": self.policy_version,
            "context": [],
            "call_keys": [],
            "scope_resolution": scope,
            "gold_used": False,
        }
        immutable_json(
            out / "manifest.json",
            {
                "config": self.config,
                "original_query": original,
                "scope_resolution": scope,
                "corpus_sha256": {
                    k: d.body_sha256 for k, d in self.source.documents.items()
                },
                "code_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            },
        )

        def control(text, reason, status="clarification_required"):
            return save_result(
                out,
                dict(
                    result,
                    status=status,
                    raw_output=text,
                    rendered_output=text,
                    english_query=None,
                    output_origin="deterministic_query_policy",
                    reason=reason,
                ),
            )

        if scope["action"] == "clarify":
            return control(scope["response"], scope["reason"])
        question = scope["resolved_query"]
        result["resolved_query"] = question
        policy = ambiguity(question, self.source.documents)
        if policy:
            return control(policy["response"], policy)
        self.runtime.out = out
        en = question
        if has_chinese(question):
            candidate_prompt = translation_prompt(normalized(question))
            attempts = []
            accepted = False
            for index in range(2):
                call = self.runtime.call(candidate_prompt, TRANSLATION_SCHEMA)
                result["call_keys"].append(call["key"])
                if not call["success"]:
                    raise RuntimeError("Translation engine failure preserved")
                check = self.frontend.validate(question, call["raw_output"])
                attempts.append({"call_key": call["key"], "validation": check})
                if (
                    check["accepted"]
                    and call["full_response"].get("done_reason") != "length"
                ):
                    en = check["english_query"]
                    accepted = True
                    break
                candidate_prompt = self.frontend.repair_prompt(
                    question, call["raw_output"], check
                )
            result["translation_attempts"] = attempts
            if not accepted:
                return control(
                    "系統尚無法可靠保留問題條件，請核對公司、期間及口徑；本次不猜測答案。",
                    "translation_rejected",
                    status="translation_rejected",
                )
        result["english_query"] = en
        search = retrieval_intent(en)
        result["retrieval_query"] = search
        focused, audit = self.source.direct(search)
        result["source_policy_audit"] = audit
        if not focused and audit.get("used") and audit.get("retrieved") == 0:
            return control(
                "提供的文件中找不到相關段落。", "empty_retrieval", status="no_evidence"
            )
        if focused:
            packets = focused
            result["draft_skipped"] = (
                "fixed_direct_evidence_final_reader_does_not_consume_draft"
            )
        else:
            d = self.source.draft(search)
            if not d["context"]:
                return control(
                    "提供的文件中找不到相關段落。",
                    "empty_retrieval",
                    status="no_evidence",
                )
            immutable_json(out / "draft_input.json", d)
            # The draft only occupies space in the packing prompt. The reader
            # gets the actual evidence, never the draft text.
            f = None
            if self.allow_draft_skip:
                trial = self.source.final(search, d["context"], "")
                if has_draft_headroom(
                    trial["packing"], self.config["final_output_cap"]
                ):
                    f = trial
                    result["draft_skipped"] = "all_packets_fit_with_reserve"
            if f is None:
                draft = self.runtime.call(d["prompt"])
                result["call_keys"].append(draft["key"])
                if not draft["success"]:
                    raise RuntimeError("Draft failure preserved")
                f = self.source.final(search, d["context"], draft["raw_output"])
            final_path = out / "final_input.json"
            immutable_json(final_path, f)
            packets = f["context"]
            result["retrieval_plan"] = d["plan"]
        self.source.verify(packets)
        omitted = []
        budget = (
            self.config["num_ctx"]
            - self.config["wrapper_tokens"]
            - self.config["final_output_cap"]
        )
        while packets:
            prompt = chinese_prompt(question, en, packets)
            if (
                len(self.runtime.tokenizer.encode(prompt, add_special_tokens=False).ids)
                <= budget
            ):
                break
            omitted.append(packets.pop()["document_id"])
        else:
            return control(
                "沒有可放入回答的完整證據，請縮短問題或縮小範圍。",
                "empty_reader_context",
                status="no_evidence",
            )
        immutable_json(
            out / "reader_input.json",
            {"prompt": prompt, "context": packets, "omitted": omitted},
        )
        final = self.runtime.call(prompt)
        result["call_keys"].append(final["key"])
        if not final["success"]:
            raise RuntimeError("Final failure preserved")
        result.update(
            status="answered",
            context=packets,
            raw_output=final["raw_output"],
            reader_prompt=prompt,
            output_origin="qwen",
            length_limited=final["full_response"].get("done_reason") == "length",
        )
        target = intent(en) or {}
        binding = bind_units(final["raw_output"], packets, target.get("metric"))
        return save_result(
            out,
            dict(
                result, rendered_output=binding["rendered_output"], unit_binding=binding
            ),
        )
