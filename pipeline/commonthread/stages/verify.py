"""Stage 8. Verify: check every quote against its page. Plain code, free, and model-independent.

This is the guard against a model making things up: a quote either appears in the document or
the finding is flagged, whatever confidence the model claimed.
"""
from __future__ import annotations

import re
from difflib import SequenceMatcher


def _collapse(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("-\n", "")).strip()


def _loose(text: str) -> str:
    """Lower case, punctuation and spacing evened out."""
    text = _collapse(text).lower()
    text = re.sub(r"[‘’']", "'", text)
    text = re.sub(r"[“”\"]", '"', text)
    text = re.sub(r"[–—-]+", "-", text)
    return re.sub(r"\s*([,.;:])\s*", r"\1 ", text).strip()


def _bare(text: str) -> str:
    """Letters and digits only, in order. Every letter of the quote must still be there, in sequence."""
    return re.sub(r"[^a-z0-9]+", "", text.lower())


def _fuzzy(quote: str, page: str) -> float:
    """Best similarity of the quote against a same-length window of the page (for OCR text)."""
    q, p = _loose(quote), _loose(page)
    if not q or len(p) < len(q):
        return 0.0
    step = max(1, len(q) // 8)
    return max(SequenceMatcher(None, q, p[i:i + len(q)]).ratio() for i in range(0, len(p) - len(q) + 1, step))


def check_quote(quote: str, page_no: int | None, pages: dict[int, dict]) -> dict:
    """pages: {page_no: {"text": str, "ocr": bool}}.
    status: exact | normalised | tolerant | wrong_page | not_found"""
    def on(no: int) -> str | None:
        page = pages[no]
        if _collapse(quote) in _collapse(page["text"]):
            return "exact"
        if _loose(quote) in _loose(page["text"]):
            return "normalised"
        if len(_bare(quote)) >= 20 and _bare(quote) in _bare(page["text"]):
            return "normalised"                   # same letters in the same order; only breaks, bars or hyphens differ
        if page.get("ocr") and _fuzzy(quote, page["text"]) >= 0.9:
            return "tolerant"
        return None

    if page_no in pages:
        status = on(page_no)
        if status:
            return {"status": status, "found_page": page_no}
    for no in pages:
        if no != page_no and on(no):
            # In document mode there is no claimed page, so finding the page is the expected result.
            return {"status": "wrong_page" if page_no else on(no), "found_page": no}
    return {"status": "not_found", "found_page": None}


def verify_findings(findings: list[dict], pages: list[dict], word_limit: int = 40) -> list[dict]:
    by_no = {p["no"]: p for p in pages}
    seen: set[tuple] = set()
    out = []
    for f in findings:
        check = check_quote(f["quote"], f.get("page"), by_no)
        flags = []
        if len(f["quote"].split()) > word_limit:
            flags.append("quote over the word limit")
        key = (f["doc_type"], f["domain"], f["mechanism"], _loose(f["quote"]))
        if key in seen:
            continue                              # the same quote for the same code: kept once, no person needed
        seen.add(key)
        page = f.get("page") or check["found_page"]
        out.append({**f, "page": page, "check": check["status"], "found_page": check["found_page"],
                    "ocr": from_picture(f["quote"], by_no.get(page, {})), "flags": flags})
    return out


PICTURE_MARK, TABLE_MARK = "[Read from the page image]", "[Table, row by row]"


def from_picture(quote: str, page: dict) -> bool:
    """True when the quoted words were read from the page's picture. A page with a chart is read both ways: its own
    text, and what the vision model saw. A quote that is in the page's own text carries no reading risk."""
    if not page.get("ocr"):
        return False
    before, mark, rest = page.get("text", "").partition(PICTURE_MARK)
    if not mark:
        return True                                   # a scan: every word came from the picture
    own = before + rest.partition(TABLE_MARK)[2]      # the text layer, and the tables written out from it
    return not (len(_bare(quote)) >= 4 and _bare(quote) in _bare(own))


JUDGEMENT = 0.8         # below this the first model itself calls the finding a judgement call (rule 8 of its instructions)
COMMON = {"health", "access", "care", "services", "assistance", "community", "clinics", "and", "the", "for"}


def own_words(domain: dict) -> list[str]:
    """The words a code is known by: its signal words, the codebook's search terms, and the words of its name."""
    name = [w for w in re.findall(r"[a-z]{4,}", domain["name"].lower()) if w not in COMMON]
    return sorted({w.lower() for w in [*domain.get("cues", []), *domain.get("search_terms", []), *name] if len(w) > 2})


def grounded(quote: str, domain: dict) -> bool:
    """True when the quote uses at least one of the code's own words. A quote that uses none of them may still be
    right, but it leans on the rest of the page, so it is never accepted without a second reading."""
    low = " ".join(quote.lower().replace("health care", "healthcare").split())
    return any(w.replace("health care", "healthcare") in low for w in own_words(domain))


def is_risky(finding: dict, domain: dict | None = None) -> bool:
    """Rows that get a second opinion from the cheaper model: the mechanism was inferred or is a partnership or a
    grant, the quote was not found word for word, the words were read from a picture, the first model itself rated
    the finding as a judgement call, or the quote uses none of the code's own words."""
    return (finding["inferred"] or finding["mechanism"] in ("partnership", "grant") or finding["check"] != "exact"
            or bool(finding.get("ocr"))           # words read from an image always get a second reading
            or float(finding.get("confidence", 1)) < JUDGEMENT
            or (domain is not None and not grounded(finding["quote"], domain)))


MEANING_SYSTEM = ("A coder read one page of a hospital's community benefit document and assigned a quote from it to "
                  "a domain and a mechanism. You are the second reader. Read the page and the quote. supported is true "
                  "if a careful human coder would agree that the quote, read in the context of its page, is about that "
                  "domain and that the mechanism is a fair reading. It is false if the quote is about something else, "
                  "or the domain's own rules exclude it. "
                  "The quote must carry the evidence. A heading or a list item that itself names the need or the activity "
                  "does carry it: 'Priority 3: Transportation' names transportation as a priority. A quote that names "
                  "nothing does not: a sentence that only announces a list ('the following areas') or only points "
                  "elsewhere ('this need', 'these sessions') is not supported, even when the rest of the page is "
                  "about the domain. A general statement of the hospital's mission or values does not name a priority. "
                  "For the mechanism that says the hospital names a priority: it is enough that the hospital names the need "
                  "as its priority, goal or focus. That the same page also describes programmes for it is not a reason to "
                  "say no. Give the reason in one short sentence. JSON only.")


def meaning_check(findings: list[dict], gateway, codebook: dict, pages: list[dict] | None = None) -> list[dict]:
    text_of = {p["no"]: p["text"] for p in pages or []}
    out = []
    for f in findings:
        domain = next(d for d in codebook["domains"] if d["id"] == f["domain"])
        if f["check"] != "not_found" and is_risky(f, domain):
            mechanism = next(m for m in codebook["mechanisms"] if m["id"] == f["mechanism"])
            counts = f" Counts: {domain['include']}" if domain.get("include") else ""
            excluded = f" Does not count: {domain['exclude']}" if domain.get("exclude") else ""
            user = (f"Domain: {domain['name']}. {domain['definition']}{counts}{excluded}\n"
                    f"Mechanism: {mechanism['name']}. {mechanism['definition']}\n"
                    f"Quote: {f['quote']}\n\nPage:\n{text_of.get(f.get('found_page') or f.get('page'), '(page text not available)')}")
            r = gateway.call("meaning_check", MEANING_SYSTEM, user,
                             {"type": "object", "additionalProperties": False, "required": ["supported", "reason"],
                              "properties": {"supported": {"type": "boolean"}, "reason": {"type": "string"}}},
                             meta={"row": f, "codebook": codebook})
            f = {**f, "meaning_supported": r.data.get("supported"), "meaning_reason": r.data.get("reason", "")}
        out.append(f)
    return out
