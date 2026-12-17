"""Shared entry for live inference and deterministic request replay."""

from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Protocol

from .assets import settings, tokenizer
from .chinese_runtime import ChineseRuntime
from .factory import build_app, render_guarded

METHODS = {"structured": "g6h", "structured-fast": "g6h-fast", "bm25": "bm25"}


def resolve_method(name: str) -> str:
    """Keep the recorded method identifiers stable across public renames."""
    method = METHODS.get(name, name)
    if method not in METHODS.values():
        raise ValueError(f"Unknown method: {name}")
    return method


class Runtime(Protocol):
    tokenizer: object
    out: Path

    def call(self, prompt: str, schema: dict | None = None) -> dict: ...


class Pipeline:
    def __init__(
        self, home: Path, method: str = "structured", runtime: Runtime | None = None
    ):
        method = resolve_method(method)
        self.home = home
        if not (home / "metadata/documents.jsonl").is_file():
            raise ValueError(
                f"Data missing in {home}. Run financial-rag prepare first."
            )
        config = settings()
        if (home / "metadata/documents.jsonl").read_bytes() != (
            Path(__file__).parent / "resources/documents.jsonl"
        ).read_bytes():
            raise ValueError("Unexpected corpus manifest")
        engine = (
            runtime
            if runtime is not None
            else ChineseRuntime(config, home, tokenizer(home))
        )
        self.app = build_app(home, config, engine, method)

    def answer(self, question: str) -> dict:
        with TemporaryDirectory(dir=self.home) as folder:
            return render_guarded(self.app.answer(question, Path(folder)))
