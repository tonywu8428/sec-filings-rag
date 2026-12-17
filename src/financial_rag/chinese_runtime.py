"""Pinned local Ollama requests with optional schema; no model/provider fallback.

Ordinary requests match the preserved runtime's payload. Structured translation
adds only format. Request receipts are scoped to one invocation.
"""

import json
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter

from .local_runtime import immutable_json, sha


class ChineseRuntime:
    def __init__(self, config, out, tokenizer):
        self.config, self.out, self.tokenizer = config, Path(out), tokenizer

    def request(self, prompt, schema=None):
        c = self.config
        expected = (
            len(self.tokenizer.encode(prompt, add_special_tokens=False).ids)
            + c["wrapper_tokens"]
        )
        if expected + c["final_output_cap"] > c["num_ctx"]:
            raise ValueError("unsafe_prompt_budget")
        body = {
            "model": c["model"],
            "prompt": prompt,
            "stream": False,
            "think": c["think"],
            "keep_alive": "5m",
            "options": {
                "temperature": c["temperature"],
                "seed": c["seed"],
                "num_ctx": c["num_ctx"],
                "num_predict": c["final_output_cap"],
            },
        }
        if schema is not None:
            body["format"] = schema
        return body, expected

    def call(self, prompt, schema=None):
        c = self.config
        request, expected = self.request(prompt, schema)
        key = sha(
            json.dumps(
                {"request": request, "model_digest": c["expected_digest"]},
                sort_keys=True,
            )
        )
        path = self.out / "calls" / f"{key}.json"
        if path.exists():
            saved = json.loads(path.read_text())
            if not (
                saved["request"] == request
                and saved["model_digest"] == c["expected_digest"]
            ):
                raise ValueError("chinese_runtime integrity check failed")
            if saved["success"] and not saved["actual_token_count_verified"]:
                raise RuntimeError("cached_unsafe_response")
            if saved["success"] and (
                saved["expected_prompt_tokens"] != expected
                or saved["full_response"]["prompt_eval_count"] != expected
            ):
                raise RuntimeError("cached_token_count_mismatch")
            return saved
        start = perf_counter()
        verified_model = False
        saved = {
            "key": key,
            "request": request,
            "model_digest": c["expected_digest"],
            "created_at_utc": datetime.now(timezone.utc).isoformat(),
            "expected_prompt_tokens": expected,
        }
        try:
            with urllib.request.urlopen(
                "http://127.0.0.1:11434/api/tags", timeout=30
            ) as h:
                models = json.load(h)["models"]
            model = next((m for m in models if m["name"] == c["model"]), None)
            if model is None or model["digest"] != c["expected_digest"]:
                raise ValueError("checkpoint_missing_or_changed")
            verified_model = True
            req = urllib.request.Request(
                "http://127.0.0.1:11434/api/generate",
                data=json.dumps(request).encode(),
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=600) as h:
                response = json.load(h)
            actual = response.get("prompt_eval_count")
            saved.update(
                success=True,
                full_response=response,
                raw_output=response["response"],
                actual_token_count_verified=actual == expected
                and actual + response.get("eval_count", 0) <= c["num_ctx"],
            )
        except urllib.error.HTTPError as e:
            try:
                body = e.read().decode(errors="replace")
            finally:
                e.close()
            saved.update(
                success=False,
                status=e.code,
                raw_error_body=body,
                raw_output=None,
                actual_token_count_verified=False,
            )
        except (OSError, ValueError, KeyError, TypeError) as e:
            saved.update(
                success=False,
                error_type=type(e).__name__,
                error_message=str(e),
                raw_output=None,
                actual_token_count_verified=False,
            )
        saved["generation_latency_ms"] = (perf_counter() - start) * 1000
        immutable_json(path, saved)
        if verified_model:
            unload = urllib.request.Request(
                "http://127.0.0.1:11434/api/generate",
                data=json.dumps({"model": c["model"], "keep_alive": 0}).encode(),
                headers={"Content-Type": "application/json"},
            )
            start = perf_counter()
            try:
                with urllib.request.urlopen(unload, timeout=90) as h:
                    lifecycle = {"response": json.load(h)}
            except (OSError, ValueError) as e:
                lifecycle = {"error_type": type(e).__name__, "error_message": str(e)}
            lifecycle.update(
                unload_latency_ms=(perf_counter() - start) * 1000,
                included_in_generation_latency=False,
            )
            immutable_json(self.out / "lifecycle" / f"{key}.json", lifecycle)
        if saved["success"] and not saved["actual_token_count_verified"]:
            raise RuntimeError("actual_token_mismatch_preserved")
        if not saved["success"]:
            raise RuntimeError(
                saved.get("error_message") or f"Ollama HTTP {saved.get('status')}"
            )
        return saved
