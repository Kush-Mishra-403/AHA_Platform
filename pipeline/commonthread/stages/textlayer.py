"""Stage 2. Text layer and OCR.

This module holds the page-marked text format every later stage reads. Real PDFs are read by
`pagereader.py`: text layer, tables, and a reading of the page image for scans and infographics.
A page whose text came from an image is marked ` ocr` on its marker line.
"""
from __future__ import annotations

import re

PAGE_MARK = re.compile(r"^=== PAGE (\d+) ===[ \t]*(ocr)?[ \t]*$", re.M)


def normalise(text: str) -> str:
    """Even out the characters that break searches in Form 990 text: non-breaking spaces,
    soft hyphens, curly quotes, long dashes and ligatures."""
    table = {" ": " ", "­": "", "‘": "'", "’": "'", "“": '"', "”": '"',
             "–": "-", "—": "-", "ﬁ": "fi", "ﬂ": "fl"}
    for old, new in table.items():
        text = text.replace(old, new)
    return text


def read_pages_txt(raw: str) -> list[dict]:
    """Sample documents are plain text with `=== PAGE n ===` markers."""
    parts = PAGE_MARK.split(raw)
    pages = []
    for i in range(1, len(parts), 3):
        pages.append({"no": int(parts[i]), "text": normalise(parts[i + 2]).strip("\n"), "ocr": parts[i + 1] == "ocr"})
    return pages


def read_pages_pdf(path: str) -> list[dict]:
    """Real PDFs: the text layer page by page. Pages with no text are marked for OCR."""
    import pymupdf  # optional dependency

    pages = []
    with pymupdf.open(path) as doc:
        for i, page in enumerate(doc, start=1):
            text = normalise(page.get_text("text"))
            pages.append({"no": i, "text": text, "ocr": False, "needs_ocr": len(text.split()) < 5})
    return pages


