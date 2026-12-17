from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class CorpusDocument:
    document_id: str
    ticker: str
    company: str
    body: str
    body_sha256: str
    metadata: dict


def clean_body(text: str) -> str:
    """Remove generated YAML front matter; offsets are relative to the returned body."""
    if not text.startswith("---\n"):
        return text
    end = text.find("\n---\n", 4)
    if end < 0:
        raise ValueError("unterminated front matter")
    return text[end + 5 :]


def load_documents(
    project_root: Path, metadata_path: str = "metadata/documents.jsonl"
) -> dict[str, CorpusDocument]:
    documents: dict[str, CorpusDocument] = {}
    path = project_root / metadata_path
    for line_number, line in enumerate(
        path.read_text(encoding="utf-8").splitlines(), 1
    ):
        if not line.strip():
            continue
        meta = json.loads(line)
        document_id = meta["document_id"]
        if document_id in documents:
            raise ValueError(
                f"duplicate document_id at {path}:{line_number}: {document_id}"
            )
        body = clean_body(
            (project_root / meta["clean_path"]).read_text(encoding="utf-8")
        )
        digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
        if digest != meta["sha256"]:
            raise ValueError(f"clean corpus hash mismatch for {document_id}")
        documents[document_id] = CorpusDocument(
            document_id=document_id,
            ticker=meta["ticker"],
            company=meta["company"],
            body=body,
            body_sha256=digest,
            metadata=meta,
        )
    return documents
