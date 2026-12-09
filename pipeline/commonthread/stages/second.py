"""Stage 8b. Later readings of a finding, each of them optional and each aimed at one cost.

  argue          A stronger model makes the best case that a code is wrong. Where it has one, the first model
                 answers: it changes the code, withdraws it, or keeps it, and only then does a person see it.
  second look    A finding that is about to go to a person is read once more: with the part of the neighbouring
                 page its section starts on or runs on to, and, when the setting is on, by the strongest model.

Both are sparing by design. Arguing runs only on the findings that already get a second reading. The second
look runs only on findings headed for a person, and the neighbouring text is cut to the section the quote sits in.
"""
from __future__ import annotations

import re

BARE = re.compile(r"[^a-z0-9]+")
MAX_BACK = 3            # pages to go back for the start of a section; the second and third only when the page between has no heading at all
BEFORE_WORDS, AFTER_WORDS = 320, 220


def _bare(text: str) -> str:
    return BARE.sub("", text.lower())


def is_heading(line: str) -> bool:
    """A line that opens a section: short, not a sentence, and written as a heading (ends with a colon, is numbered
    or labelled, is in capitals, or has most words capitalised)."""
    text = " ".join(line.split())
    words = text.split()
    if not words or len(words) > 12 or text.startswith("[") or " | " in text or text.endswith((".", ";", ",")):
        return False
    if not re.search(r"[A-Za-z]{3}", text):
        return False
    if text.endswith(":"):
        return True
    if re.match(r"(?i)^(priority|goal|strategy|need|objective|focus area|section|chapter|appendix)\b", text) and len(words) <= 9:
        return True
    letters = [w for w in words if re.search(r"[A-Za-z]", w)]
    if text.upper() == text and len(letters) >= 1 and len(text) >= 4:
        return True
    small = {"a", "an", "and", "the", "of", "to", "for", "in", "on", "with", "by", "or", "at", "from", "as"}
    big = [w for w in letters if w[0].isupper() or w.lower() in small]
    if len(letters) == 1:                             # one word: "Partners", "Introduction"
        return letters[0][0].isupper() and len(letters[0]) >= 4
    return len(big) == len(letters) and sum(w[0].isupper() for w in letters) >= max(2, len(letters) // 2)


def _lines(text: str) -> list[str]:
    return [l.strip() for l in text.splitlines() if l.strip()]


def _line_of(lines: list[str], quote: str) -> int | None:
    """The line the quote starts on, matched on letters and digits only."""
    start = _bare(quote)[:40]
    if len(start) < 4:
        return None
    joined, at = "", []
    for i, l in enumerate(lines):
        at.append(len(joined))
        joined += _bare(l)
    found = joined.find(start)
    if found < 0:
        return None
    return max(i for i, offset in enumerate(at) if offset <= found)


def _tail(text: str, words: int) -> str:
    parts = text.split()
    return text if len(parts) <= words else "... " + " ".join(parts[-words:])


def _head(text: str, words: int) -> str:
    parts = text.split()
    return text if len(parts) <= words else " ".join(parts[:words]) + " ..."


def context_for(pages: list[dict], page_no: int, quote: str) -> dict | None:
    """The text outside the page that the quote's section needs, or None when the page holds the whole section.

    Before: only when no heading stands above the quote on its own page, so the section began earlier. The page
    before is given from its last heading down. A second or third page back is added only when the page between
    has no heading at all, which is how a section that runs over several pages looks.
    After: only when the quote sits at the very end of its page and the page stops without ending the sentence
    or list. The next page is given up to its first heading."""
    by_no = {p["no"]: p for p in pages}
    page = by_no.get(page_no)
    if not page:
        return None
    lines = _lines(page["text"])
    at = _line_of(lines, quote)
    if at is None:
        return None
    out = {"before": "", "before_pages": [], "after": "", "after_page": None, "heading": ""}
    top = at
    if is_heading(lines[at]):                         # the quote is one item of a list: the items above it are not its heading
        while top > 0 and is_heading(lines[top - 1]) and not lines[top - 1].endswith(":"):
            top -= 1
    above = [l for l in lines[:top] if is_heading(l)]
    if above:
        out["heading"] = above[-1]
    else:
        chunks = []
        for back in range(1, MAX_BACK + 1):
            earlier = by_no.get(page_no - back)
            if not earlier or earlier.get("decision") == "SKIP" or not earlier["text"].strip():
                break
            its = _lines(earlier["text"])
            heads = [i for i, l in enumerate(its) if is_heading(l)]
            if heads:
                chunks.insert(0, _tail("\n".join(its[heads[-1]:]), BEFORE_WORDS))
                out["before_pages"].insert(0, earlier["no"])
                out["heading"] = its[heads[-1]]
                break
            chunks.insert(0, _tail("\n".join(its), BEFORE_WORDS))
            out["before_pages"].insert(0, earlier["no"])
        out["before"] = "\n".join(chunks)
    last = len(lines) - 1
    if at >= last - 1 and not any(l.endswith((".", "!", "?")) for l in lines[at:]):      # the quote's own sentence or list runs off the page
        nxt = by_no.get(page_no + 1)
        if nxt and nxt.get("decision") != "SKIP" and nxt["text"].strip():
            its = _lines(nxt["text"])
            stop = next((i for i, l in enumerate(its) if is_heading(l)), len(its))
            if stop > 0:
                out["after"], out["after_page"] = _head("\n".join(its[:stop]), AFTER_WORDS), nxt["no"]
    return out if out["before"] or out["after"] else None


LOOK_SYSTEM = ("A coder read one page of a U.S. nonprofit hospital's community benefit document and assigned a quote from it "
               "to a domain and a mechanism. A check then marked the finding for a person to decide. You are the last reader "
               "before that person. You are given the page and, where the quote's section starts on an earlier page or runs on "
               "to the next one, that text as well. supported is true if a careful human coder, reading the quote in this "
               "context, would agree with both the domain and the mechanism. confidence is your probability, from 0 to 1, "
               "that they would agree. Give the reason in one short sentence. Do not give the benefit of the doubt: a label "
               "or list item counts only if the text around it shows the hospital names it as its own priority or acts on it. "
               "For the mechanism that says the hospital names a priority, it is enough that the hospital names the need as its "
               "priority, goal or focus; that the same page also describes programmes for it is not a reason to say no. "
               "JSON only.")
LOOK_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["supported", "confidence", "reason"],
               "properties": {"supported": {"type": "boolean"}, "confidence": {"type": "number"}, "reason": {"type": "string"}}}


def _definitions(codebook: dict, f: dict) -> str:
    domain = next(d for d in codebook["domains"] if d["id"] == f["domain"])
    mechanism = next(m for m in codebook["mechanisms"] if m["id"] == f["mechanism"])
    counts = f" Counts: {domain['include']}" if domain.get("include") else ""
    excluded = f" Does not count: {domain['exclude']}" if domain.get("exclude") else ""
    return (f"Domain: {domain['name']}. {domain['definition']}{counts}{excluded}\n"
            f"Mechanism: {mechanism['name']}. {mechanism['definition']}")


def second_look(findings: list[dict], documents: dict, gateway, codebook: dict, features: dict, own_needs: list[str], progress=None) -> list[dict]:
    """findings: already routed. Each one headed for a person is read again when there is something new to read it
    with: text from a neighbouring page, or the strongest model. Returns the findings with `second_look` added."""
    strong, neighbours = bool(features.get("stronger_pass")), bool(features.get("neighbour_pages"))
    if not (strong or neighbours):
        return findings
    todo = [f for f in findings if f["route"] == "review" and f["check"] != "not_found"]
    out, n = [], 0
    for f in findings:
        if f not in todo:
            out.append(f)
            continue
        if progress:
            progress(n, len(todo))
        n += 1
        pages = documents[f["doc_type"]]["pages"]
        page_no = f.get("found_page") or f.get("page")
        text_of = {p["no"]: p["text"] for p in pages}
        context = context_for(pages, page_no, f["quote"]) if neighbours else None
        if not context and not strong:
            out.append(f)                             # the first readers saw everything there is: nothing new to read it with
            continue
        parts = [_definitions(codebook, f), f"Quote: {f['quote']}",
                 "Why it was marked: " + ("; ".join(f.get("reasons") or []) or "score below the bar")]
        if own_needs:
            parts.append("Needs this hospital prioritised: " + "; ".join(own_needs) + ".")
        if context and context["before"]:
            parts.append(f"\nText before the page (page {', '.join(map(str, context['before_pages']))}, from the heading the section starts under):\n{context['before']}")
        parts.append(f"\nThe page (page {page_no}):\n{text_of.get(page_no, '(page text not available)')}")
        if context and context["after"]:
            parts.append(f"\nText after the page (page {context['after_page']}, to the next heading):\n{context['after']}")
        r = gateway.call("strong_look" if strong else "second_look", LOOK_SYSTEM, "\n".join(parts), LOOK_SCHEMA,
                         meta={"row": f, "codebook": codebook, "context": context, "needs": own_needs})
        if getattr(r, "deferred", False) or "supported" not in r.data:
            out.append(f)
            continue
        out.append({**f, "second_look": {
            "model": r.model, "strong": strong, "supported": bool(r.data["supported"]),
            "confidence": max(0.0, min(1.0, float(r.data.get("confidence", 0.5)))), "reason": r.data.get("reason", ""),
            "pages_before": context["before_pages"] if context else [], "page_after": context["after_page"] if context else None,
            "heading": context["heading"] if context else ""}})
    return out


# ---------------------------------------------------------------------------------------------------
# Arguing against
# ---------------------------------------------------------------------------------------------------
ARGUE_SYSTEM = ("A coder read one page of a U.S. nonprofit hospital's community benefit document and assigned a quote from it "
                "to a domain and a mechanism. Your job is to argue against that code. Make the strongest honest case that a "
                "careful human coder would not accept it: the quote is about something else, the domain's own rules exclude "
                "it, another domain fits better, the mechanism is not what the text says, or someone other than the hospital "
                "is speaking. That a page describes programmes for a need is not a case against the hospital also naming that need "
                "as a priority. Then give your verdict. stands: the case against is weak and the code should stay. "
                "should_be: the passage is a finding but the domain or the mechanism should be different; give both, "
                "repeating the one that is right. wrong: it is not a finding at all. argument is your case in at most two "
                "sentences. Use none for domain and mechanism unless the verdict is should_be. JSON only.")


def argue_schema(codebook: dict) -> dict:
    return {"type": "object", "additionalProperties": False, "required": ["verdict", "argument", "domain", "mechanism"],
            "properties": {"verdict": {"type": "string", "enum": ["stands", "should_be", "wrong"]}, "argument": {"type": "string"},
                           "domain": {"type": "string", "enum": [d["id"] for d in codebook["domains"]] + ["none"]},
                           "mechanism": {"type": "string", "enum": [m["id"] for m in codebook["mechanisms"]] + ["none"]}}}


RECONSIDER_SYSTEM = ("You coded a quote from one page of a U.S. nonprofit hospital's community benefit document to a domain and a "
                     "mechanism. A second reader has argued against your code and may have proposed another. Read the page, "
                     "your code and the argument, and decide on the merits; do not defer to the reader and do not defend your "
                     "first answer. keep: your code is right as it is. change: give the domain and mechanism it should have. "
                     "withdraw: it is not a finding. Give the reason in one sentence. Use none for domain and mechanism "
                     "unless the decision is change. JSON only.")


def reconsider_schema(codebook: dict) -> dict:
    return {"type": "object", "additionalProperties": False, "required": ["decision", "reason", "domain", "mechanism"],
            "properties": {"decision": {"type": "string", "enum": ["keep", "change", "withdraw"]}, "reason": {"type": "string"},
                           "domain": {"type": "string", "enum": [d["id"] for d in codebook["domains"]] + ["none"]},
                           "mechanism": {"type": "string", "enum": [m["id"] for m in codebook["mechanisms"]] + ["none"]}}}


def argue(findings: list[dict], gateway, codebook: dict, pages: list[dict], is_risky) -> tuple[list[dict], list[dict]]:
    """The arguing check, in place of the plain second reading. Returns (findings, withdrawn)."""
    text_of = {p["no"]: p["text"] for p in pages}
    domains = {d["id"]: d["name"] for d in codebook["domains"]}
    mechanisms = {m["id"]: m["name"] for m in codebook["mechanisms"]}
    out, withdrawn = [], []
    for f in findings:
        if f["check"] == "not_found" or not is_risky(f):
            out.append(f)
            continue
        page = text_of.get(f.get("found_page") or f.get("page"), "(page text not available)")
        case = gateway.call("argue", ARGUE_SYSTEM, f"{_definitions(codebook, f)}\nQuote: {f['quote']}\n\nPage:\n{page}",
                            argue_schema(codebook), meta={"row": f, "codebook": codebook})
        verdict = case.data.get("verdict")
        if getattr(case, "deferred", False) or verdict is None:
            out.append(f)
            continue
        if verdict == "stands":
            out.append({**f, "meaning_supported": True, "meaning_reason": "", "argued": {"model": case.model, "verdict": "stands", "argument": case.data.get("argument", "")}})
            continue
        suggest = None
        if verdict == "should_be" and case.data.get("domain") in domains and case.data.get("mechanism") in mechanisms \
                and (case.data["domain"], case.data["mechanism"]) != (f["domain"], f["mechanism"]):
            suggest = {"domain": case.data["domain"], "mechanism": case.data["mechanism"]}
        proposal = f"The reader proposes: {domains[suggest['domain']]} as {mechanisms[suggest['mechanism']]}." if suggest else \
            "The reader says this is not a finding." if verdict == "wrong" else "The reader proposes no other code."
        reply = gateway.call("reconsider", RECONSIDER_SYSTEM,
                             f"Your code\n{_definitions(codebook, f)}\nQuote: {f['quote']}\n\nThe argument against it\n{case.data.get('argument', '')}\n{proposal}\n\nPage:\n{page}",
                             reconsider_schema(codebook), meta={"row": f, "codebook": codebook, "suggest": suggest, "verdict": verdict})
        decision = reply.data.get("decision", "keep")
        argued = {"model": case.model, "verdict": verdict, "argument": case.data.get("argument", ""), "suggest": suggest,
                  "reply": decision, "reply_reason": reply.data.get("reason", "")}
        if decision == "withdraw":
            withdrawn.append({**f, "argued": argued})
            continue
        if decision == "change" and reply.data.get("domain") in domains and reply.data.get("mechanism") in mechanisms:
            new = {"domain": reply.data["domain"], "mechanism": reply.data["mechanism"]}
            agreed = suggest == new
            out.append({**f, **new, "meaning_supported": True if agreed else None, "meaning_reason": "",
                        "argued": {**argued, "was": {"domain": f["domain"], "mechanism": f["mechanism"]}}})
            continue
        out.append({**f, "meaning_supported": False, "meaning_reason": case.data.get("argument", ""), "argued": argued})
    return out, withdrawn
