"""Reconstruct pinned inputs without bundling SEC filings or model assets."""

import json
import os
import time
import urllib.request
from hashlib import sha256
from pathlib import Path

from .cleaner import clean_html

RES = Path(__file__).parent / "resources"


def settings():
    return json.loads((RES / "config.json").read_text(encoding="utf8"))


def checked(data: bytes, digest: str) -> bytes:
    if sha256(data).hexdigest() != digest:
        raise ValueError(f"Asset mismatch. Expected SHA-256 {digest}")
    return data


def prepare(home: Path, source: Path | None = None):
    """Use an existing raw snapshot or explicitly download the pinned files."""
    metadata = (RES / "documents.jsonl").read_bytes()
    agent = os.getenv("SEC_USER_AGENT", "")

    def fetch(target, url, digest):
        if target.exists():
            try:
                return checked(target.read_bytes(), digest)
            except ValueError as exc:
                raise ValueError(
                    f"Invalid cached asset {target}. Move it aside and retry."
                ) from exc
        if source:
            data = (source / target.relative_to(home)).read_bytes()
        else:
            if url.startswith("https://www.sec.gov/") and (
                "@" not in agent or "@example.com" in agent.lower()
            ):
                raise ValueError(
                    "Set SEC_USER_AGENT to your organization and actual contact email."
                )
            time.sleep(0.5)
            headers = (
                {"User-Agent": agent} if url.startswith("https://www.sec.gov/") else {}
            )
            try:
                with urllib.request.urlopen(
                    urllib.request.Request(url, headers=headers), timeout=90
                ) as resp:
                    data = resp.read()
            except OSError as exc:
                raise OSError(
                    f"Could not fetch {url}: {exc}. Rerun prepare to resume or use --from-dir."
                ) from exc
        checked(data, digest)
        target.parent.mkdir(exist_ok=True, parents=True)
        target.write_bytes(data)
        return data

    for line in metadata.splitlines():
        doc = json.loads(line)
        raw = fetch(home / doc["raw_path"], doc["source_url"], doc["raw_sha256"])
        body, _ = clean_html(raw.decode("utf8", errors="replace"))
        clean = checked(body.encode(), doc["sha256"])
        target = home / doc["clean_path"]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(clean)
    tok = json.loads((RES / "tokenizer-source.json").read_text())
    fetch(home / "tokenizer.json", tok["source_url"], tok["sha256"])
    (home / "metadata").mkdir(exist_ok=True)
    (home / "metadata/documents.jsonl").write_bytes(metadata)


def tokenizer(home: Path):
    from tokenizers import Tokenizer

    tok = json.loads((RES / "tokenizer-source.json").read_text())
    return Tokenizer.from_str(
        checked((home / "tokenizer.json").read_bytes(), tok["sha256"]).decode()
    )
