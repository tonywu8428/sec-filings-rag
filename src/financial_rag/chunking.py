from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass

from .corpus import CorpusDocument

WORD_RE = re.compile(r"\S+")
SECTION_RE = re.compile(
    r"(?im)^(?:#{1,6}\s+.+|PART\s+[IVX]+\b.*|ITEM\s+\d+[A-Z]?\.?\s+.*)$"
)


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    document_id: str
    ticker: str
    text: str
    start_char: int
    end_char: int
    word_count: int
    estimated_tokens: int

    def to_dict(self) -> dict:
        return asdict(self)


def _make_chunk(document: CorpusDocument, start: int, end: int, text: str) -> Chunk:
    key = f"{document.document_id}:{document.body_sha256}:{start}:{end}".encode()
    return Chunk(
        chunk_id=f"{document.document_id}-{hashlib.sha256(key).hexdigest()[:16]}",
        document_id=document.document_id,
        ticker=document.ticker,
        text=text,
        start_char=start,
        end_char=end,
        word_count=len(WORD_RE.findall(text)),
        estimated_tokens=(len(text) + 3) // 4,
    )


def _fixed_region(
    document: CorpusDocument, start: int, end: int, size: int, overlap: int
) -> list[Chunk]:
    matches = list(WORD_RE.finditer(document.body, start, end))
    if not matches:
        return []
    chunks = []
    step = size - overlap
    for index in range(0, len(matches), step):
        window = matches[index : index + size]
        if not window:
            break
        char_start, char_end = window[0].start(), window[-1].end()
        chunks.append(
            _make_chunk(
                document, char_start, char_end, document.body[char_start:char_end]
            )
        )
        if index + size >= len(matches):
            break
    return chunks


def chunk_document(
    document: CorpusDocument, strategy: str, chunk_size: int, overlap: int
) -> list[Chunk]:
    if strategy == "fixed":
        return _fixed_region(document, 0, len(document.body), chunk_size, overlap)
    if strategy != "section_aware":
        raise ValueError(f"unknown strategy: {strategy}")
    boundaries = (
        [0]
        + [m.start() for m in SECTION_RE.finditer(document.body)]
        + [len(document.body)]
    )
    boundaries = sorted(set(boundaries))
    chunks = []
    for start, end in zip(boundaries, boundaries[1:]):
        chunks.extend(_fixed_region(document, start, end, chunk_size, overlap))
    return chunks


def chunk_corpus(documents: dict[str, CorpusDocument], config: dict) -> list[Chunk]:
    return [
        chunk
        for document in documents.values()
        for chunk in chunk_document(
            document, config["strategy"], config["chunk_size"], config["overlap"]
        )
    ]
