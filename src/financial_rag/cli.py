"""Command line only. Keep the programmatic pipeline independent."""

import argparse
import json
import sys
from pathlib import Path
from time import perf_counter

from .assets import RES, prepare


def main():
    parser = argparse.ArgumentParser(prog="financial-rag")
    parser.add_argument(
        "--home", type=Path, default=Path(".rag"), help="Local asset directory"
    )
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("replay").add_argument(
        "--fast",
        action="store_true",
        help="Compare structured-fast with the archived final requests",
    )
    for name in ["score", "demo"]:
        sub.add_parser(name)
    sub.add_parser("prepare").add_argument("--from-dir", type=Path)
    ask = sub.add_parser("ask")
    ask.add_argument("question")
    ask.add_argument(
        "--method",
        choices=["bm25", "structured", "structured-fast", "g6h", "g6h-fast"],
        default="structured",
        metavar="{structured,structured-fast,bm25}",
        help="Default: structured",
    )
    ask.add_argument(
        "--timing", action="store_true", help="Include elapsed seconds and stage counts"
    )
    args = parser.parse_args()
    try:
        if args.action == "demo":
            print((RES / "demo.html").resolve().as_uri())
            return
        if args.action == "prepare":
            prepare(args.home, args.from_dir)
            print("Verified 20 filings and tokenizer")
            return
        if args.action == "ask":
            start = perf_counter()
            from .pipeline import Pipeline

            x = Pipeline(args.home, args.method).answer(args.question)
            data = dict(
                status=x["status"],
                answer=x["guarded_output"],
                raw=x["raw_output"],
                truncated=x.get("length_limited", False),
                context_sources={
                    p["document_id"]: p["source_url"] for p in x["context"]
                },
            )
            if args.timing:
                data["timing"] = dict(
                    elapsed_seconds=round(perf_counter() - start, 3),
                    method=args.method,
                    model_requests=len(x["call_keys"]),
                    draft_skipped=x.get("draft_skipped"),
                )
        else:
            from .evaluation import replay, summary

            data = (
                summary()
                if args.action == "score"
                else replay(args.home, fast=args.fast)
            )
            data = {
                key.replace("g6h", "structured"): value for key, value in data.items()
            }
        print(json.dumps(data, indent=2, ensure_ascii=False))
        return 0
    except BlockingIOError:
        print(
            "The data directory is busy. Retry when the other query finishes.",
            file=sys.stderr,
        )
        return 1
    except (OSError, ImportError, RuntimeError, ValueError, KeyError) as exc:
        print(f"{args.action} failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
