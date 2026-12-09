"""Stage 3. Document anatomy: core report, appendices, CHNA / IS split, per-hospital sections.

The appendix detector is the method used on the project's 419 CHNA files on 30 Nov 2026
(appendices found in 299 of them; total CHNA pages 40,120 -> 27,485). This version works on
page text alone so it can be tested without PDFs; pass `bookmarks` when the PDF has them.
"""
from __future__ import annotations

import re
from collections import Counter

APPENDIX = re.compile(
    r"^\s*(?:(?:[IVXLC]+|\d{1,2}|[A-Z])[\.\):\-]?\s+|section\s+\w+[\.:\-]?\s*|part\s+\w+[\.:\-]?\s*|chapter\s+\w+[\.:\-]?\s*)?"
    r"(appendix|appendices|attachments?)\b", re.I)
CROSS_REFERENCE = re.compile(
    r"\s*(?:[A-Z]|[IVX]+|\d+)?\s*(?:\(p\.?\s*\d+\))?\s+(for|of|in|see|includes?|provides?|contains?|shows?|lists?)\b", re.I)
TOC_LINE = re.compile(r"(\.{3,}|\s\d{1,3})\s*$")
IS_HEADING = re.compile(r"^\s*(?:\d+[\.\)]?\s+)?(implementation (?:strategy|plan)|community health improvement plan)\b", re.I)


def _lines(text: str) -> list[str]:
    return [l.strip() for l in text.splitlines() if l.strip()]


def _norm(line: str) -> str:
    return re.sub(r"\d+", "#", line.strip().lower())


def _min_page(n: int) -> int:
    """Never look for an appendix on the cover or contents pages, and never start later than page 12."""
    return max(4, min(int(n * 0.15), 12))


def _is_contents(lines: list[str]) -> bool:
    return sum(1 for l in lines if TOC_LINE.search(l)) >= 8 and "contents" in " ".join(lines[:6]).lower()


def _running_lines(pages: list[list[str]], min_page: int) -> set[str]:
    """Headers, footers and navigation menus: on more than a quarter of pages AND already present
    before min_page. A heading repeated on every appendix page first appears late, so it is not
    treated as running."""
    n = len(pages)
    count, first = Counter(), {}
    for i, lines in enumerate(pages, start=1):
        for l in {_norm(x) for x in lines[:15] + lines[-4:]}:
            count[l] += 1
            first.setdefault(l, i)
    return {k for k, v in count.items() if n >= 8 and v > 0.25 * n and first[k] < min_page}


def _is_heading(line: str) -> bool:
    m = APPENDIX.match(line)
    return bool(
        m and len(line) <= 90 and m.group(1)[0].isupper()
        and not line.rstrip().endswith((".", ",", ";"))
        and not CROSS_REFERENCE.match(line[m.end():])
    )


def find_appendix_start(page_texts: list[str], bookmarks: list[tuple[str, int]] | None = None) -> dict:
    """Return {"start": page or None, "method": bookmark|heading|none found, "label": str}."""
    n = len(page_texts)
    min_page = _min_page(n)
    pages = [_lines(t) for t in page_texts]
    candidates = []
    for title, page in bookmarks or []:
        if page >= min_page and APPENDIX.match(title or ""):
            candidates.append((page, "bookmark", title.strip()))
    running = _running_lines(pages, min_page)
    for i, lines in enumerate(pages, start=1):
        if i < min_page or _is_contents(lines):
            continue
        head = [l for l in lines if _norm(l) not in running and not re.fullmatch(r"[\d\s\-|]+", l)][:6]
        hit = next((l for l in head if _is_heading(l)), None)
        if hit:
            candidates.append((i, "heading", hit))
            break
    if not candidates:
        return {"start": None, "method": "none found", "label": ""}
    start, method, label = min(candidates)
    return {"start": start, "method": method, "label": label[:90]}


HEADING_WORDS = 9       # a heading is short; a line of running text that happens to begin with the same words is longer


def is_strategy_heading(line: str) -> bool:
    """A line that opens the implementation strategy: "Implementation Plan for Priority Needs", "IMPLEMENTATION
    STRATEGY 2026-2028". It begins with a capital letter, is a few words long and is not a sentence. A sentence that
    wraps so that a line starts with "implementation strategy for meeting the community health needs identified in
    the" is running text, not a heading."""
    line = line.strip()
    letter = next((ch for ch in line if ch.isalpha()), "")
    return bool(IS_HEADING.match(line)) and letter.isupper() and len(line) <= 80 and len(line.split()) <= HEADING_WORDS \
        and not line.endswith((".", ",", ";"))


def find_is_start(page_texts: list[str]) -> int | None:
    """In a combined CHNA + IS file, the page where the implementation strategy begins."""
    for i, text in enumerate(page_texts, start=1):
        lines = _lines(text)
        if i < 3 or _is_contents(lines):
            continue
        if any(is_strategy_heading(l) for l in lines[:3]):
            return i
    return None


def find_is_split(page_texts: list[str]) -> dict | None:
    """In a combined CHNA + IS file, where the implementation strategy begins: {"page", "line"}.
    line 0 means the strategy starts at the top of the page. Otherwise the heading sits part-way down, and
    `line` is its place among the page's lines, so the page can be cut there."""
    top = find_is_start(page_texts)
    for i, text in enumerate(page_texts, start=1):
        if top and i >= top:
            break
        if i < 2 or _is_contents(_lines(text)):
            continue
        for k, raw in enumerate(text.split("\n")):
            line = raw.strip()
            if is_strategy_heading(line):
                above = [l for l in text.split("\n")[:k] if l.strip()]
                return {"page": i, "line": k if len(above) > 2 else 0}      # a heading under a running title is the top of the page
    return {"page": top, "line": 0} if top else None


def facility_sections(page_texts: list[str], hospital_names: list[str]) -> dict:
    """For a system-wide document: where each named hospital's own section starts and ends.
    Pages before the first section are the shared part that applies to every hospital."""
    starts = []
    for name in hospital_names:
        for i, text in enumerate(page_texts, start=1):
            if i >= 3 and any(name.lower() in l.lower() and len(l) <= 90 for l in _lines(text)[:5]) \
                    and not _is_contents(_lines(text)):
                starts.append((i, name))
                break
    starts.sort()
    sections = {}
    for (page, name), nxt in zip(starts, starts[1:] + [(len(page_texts) + 1, None)]):
        sections[name] = {"start": page, "end": nxt[0] - 1}
    shared_end = starts[0][0] - 1 if starts else len(page_texts)
    return {"shared": {"start": 1, "end": shared_end}, "sections": sections}


def anatomy(page_texts: list[str], doc_type: str, bookmarks=None, combined: bool = False) -> dict:
    """Everything the later stages need to know about the shape of one document."""
    n = len(page_texts)
    appendix = find_appendix_start(page_texts, bookmarks)
    core_end = (appendix["start"] - 1) if appendix["start"] else n
    out = {"pages": n, "core": {"start": 1, "end": core_end}, "appendix": appendix,
           "appendix_pages": n - core_end, "is_start": None}
    if combined or doc_type == "CHNA":
        is_start = find_is_start(page_texts[:core_end])
        if combined and is_start:
            out["is_start"] = is_start
    return out
