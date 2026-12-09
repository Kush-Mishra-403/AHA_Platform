"""Stage 4. Page prechecks: keep or skip each page, with a reason. No model is involved."""
from __future__ import annotations

import re

TOC_LINE = re.compile(r"(\.{3,}|\s\d{1,3})\s*$")


def classify_page(text: str, page_no: int, min_words: int = 25) -> tuple[str, str]:
    """Return ("KEEP", "") or ("SKIP", reason). When unsure, keep."""
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    words = len(text.split())
    if words == 0:
        return "SKIP", "blank page"
    if "contents" in " ".join(lines[:4]).lower() and sum(1 for l in lines if TOC_LINE.search(l)) >= 4:
        return "SKIP", "contents page"
    if words < min_words:
        return "SKIP", "cover, divider or photo page (almost no text)" if page_no > 1 else "cover page"
    return "KEEP", ""


def precheck(pages: list[dict], core_end: int, enabled: bool = True, min_words: int = 25) -> list[dict]:
    """Annotate every page. Pages after `core_end` are appendix pages and are skipped."""
    out = []
    for p in pages:
        if p["no"] > core_end:
            decision, reason = "SKIP", "appendix"
        elif not enabled:
            decision, reason = "KEEP", ""
        else:
            decision, reason = classify_page(p["text"], p["no"], min_words)
        out.append({**p, "decision": decision, "reason": reason})
    return out
