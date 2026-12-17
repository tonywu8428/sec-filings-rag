#!/usr/bin/env python3
"""Normalize SEC HTML and retain table rows."""

from __future__ import annotations

import html
import re
from html.parser import HTMLParser


def norm_space(value: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(value).replace("\u00a0", " ")).strip()


class FilingHTMLCleaner(HTMLParser):
    """Conservative source-text extraction with headings and table rows retained."""

    SKIP = {
        "script",
        "style",
        "noscript",
        "svg",
        "canvas",
        "template",
        "ix:hidden",
        "ix:header",
    }
    BLOCK = {
        "address",
        "article",
        "aside",
        "blockquote",
        "br",
        "caption",
        "dd",
        "div",
        "dl",
        "dt",
        "fieldset",
        "figcaption",
        "figure",
        "footer",
        "form",
        "header",
        "hr",
        "li",
        "main",
        "nav",
        "ol",
        "p",
        "pre",
        "section",
        "summary",
        "ul",
    }

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip_depth = 0
        self.heading: int | None = None
        self.in_table = 0
        self.in_cell = False
        self.cell_parts: list[str] = []
        self.row: list[str] = []
        self.table_rows = 0

    def handle_starttag(self, tag: str, attrs) -> None:
        tag = tag.lower()
        if self.skip_depth:
            self.skip_depth += 1
            return
        if tag in self.SKIP:
            self.skip_depth = 1
            return
        if tag == "table":
            self.in_table += 1
            self.parts.append("\n")
        elif tag == "tr":
            self.row = []
        elif tag in {"td", "th"}:
            self.in_cell = True
            self.cell_parts = []
        elif re.fullmatch(r"h[1-6]", tag):
            self.heading = int(tag[1])
            self.parts.append("\n" + "#" * self.heading + " ")
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if self.skip_depth:
            self.skip_depth -= 1
            return
        if tag in {"td", "th"} and self.in_cell:
            self.row.append(norm_space(" ".join(self.cell_parts)))
            self.in_cell = False
            self.cell_parts = []
        elif tag == "tr":
            cells = [c.replace("|", "\\|") for c in self.row]
            if any(cells):
                self.parts.append("\n| " + " | ".join(cells) + " |\n")
                self.table_rows += 1
            self.row = []
        elif tag == "table":
            self.in_table = max(0, self.in_table - 1)
            self.parts.append("\n")
        elif re.fullmatch(r"h[1-6]", tag):
            self.heading = None
            self.parts.append("\n")
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self.skip_depth:
            return
        text = norm_space(data)
        if not text:
            return
        if self.in_cell:
            self.cell_parts.append(text)
        else:
            self.parts.append(text + " ")

    def markdown(self) -> str:
        text = "".join(self.parts).replace("\r", "\n")
        lines: list[str] = []
        blank = False
        for raw in text.splitlines():
            line = norm_space(raw)
            if not line:
                if lines and not blank:
                    lines.append("")
                blank = True
                continue
            lines.append(line)
            blank = False
        return "\n".join(lines).strip() + "\n"


def clean_html(raw: str) -> tuple[str, int]:
    parser = FilingHTMLCleaner()
    parser.feed(raw)
    parser.close()
    return parser.markdown(), parser.table_rows
