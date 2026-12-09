"""Stage 13b. Three things read from the documents as wholes, after the threads are built.

  verify_gaps     "The hospital named this need and has no plan for it" rests on something not being found. Before the
                  record says so, the strategy is searched for that one need: by a script first, and by the model only
                  on the pages the script points at.
  prior_actions   What the needs assessment says the hospital did since the last one, each action checked on its page.
  reason types    Why a need is not addressed, sorted into a few kinds.
"""
from __future__ import annotations

import re

from . import verify
from .linkage import _same_need, _tokens

GAP_PAGES = 3           # at most this many pages of the strategy are shown to the model for one need

GAP_SYSTEM = ("You are checking one thing in a U.S. nonprofit hospital's implementation strategy. A first reading found no "
              "plan for one of the needs the hospital prioritised. You are given that need and the pages of the strategy "
              "that mention its words. found is plan if these pages say what the hospital will do about this need, declined "
              "if they say the hospital will not address it, and none if they do neither. For plan: page is the page, quote "
              "is one sentence that says what the hospital will do, copied exactly, actions are up to three such sentences "
              "copied exactly, partners are the outside organisations named for it, resources is what the hospital commits "
              "in the document's own words or an empty string, and resources_quote is the sentence that states them or an "
              "empty string. For declined: page, quote (the sentence that says so, copied exactly) and reason (copied "
              "exactly, or empty). The strategy may call the need by another name (behavioral health for mental health, food "
              "security for hunger): a plan for the same need under another name counts. A different need that only shares a "
              "word with this one does not. JSON only.")
_S = {"type": "string"}
GAP_SCHEMA = {"type": "object", "additionalProperties": False,
              "required": ["found", "page", "quote", "actions", "partners", "resources", "resources_quote", "reason"],
              "properties": {"found": {"type": "string", "enum": ["plan", "declined", "none"]}, "page": {"type": "integer"}, "quote": _S,
                             "actions": {"type": "array", "items": _S}, "partners": {"type": "array", "items": _S},
                             "resources": _S, "resources_quote": _S, "reason": _S}}


def _stems(label: str) -> list[str]:
    return sorted({w[:6] for w in _tokens(label) if len(w) > 2})


def other_names(label: str, codebook: dict | None) -> list[str]:
    """The codebook's words for a need: the signal words of every domain the need's name belongs to. A strategy
    often renames a need ("Mental Health" becomes "Behavioral Health"), and the codebook knows both names."""
    if not codebook:
        return []
    low, mine = label.lower(), _tokens(label)
    out = []
    for d in codebook["domains"]:
        words = [c.lower() for c in d.get("cues", [])]
        if any(c in low for c in words) or (mine & _tokens(d["name"])):
            out += [c for c in words if len(c) > 3]
    return sorted(set(out))


def pages_mentioning(pages: list[dict], label: str, also: list[str] | None = None) -> list[dict]:
    """The pages of the strategy that use the need's own words, or the codebook's words for it, most mentions first.
    The need's own words count double. Every page with text counts, whether or not it was classified, so a plan in
    an appendix or a table is not missed."""
    stems = _stems(label)
    scored = []
    for p in pages:
        low = p["text"].lower()
        hits = 2 * sum(low.count(s) for s in stems) + sum(low.count(w) for w in also or [])
        if hits and len(low.split()) >= 8:
            scored.append((hits, p))
    scored.sort(key=lambda x: (-x[0], x[1]["no"]))
    return [p for _, p in scored[:GAP_PAGES]]


def verify_gaps(threads: list[dict], strategy: dict | None, gateway, progress=None, codebook: dict | None = None) -> list[dict]:
    """strategy: the implementation strategy document ({"pages": [...]}) or None. Returns the threads, each gap marked
    with how it was checked, and filled in where the plan was there after all."""
    gaps = [t for t in threads if t["status"] == "no_strategy"]
    out, n = [], 0
    for t in threads:
        if t["status"] != "no_strategy":
            out.append(t)
            continue
        if progress:
            progress(n, len(gaps))
        n += 1
        if not strategy:
            out.append({**t, "gap_check": {"result": "no_document"}})
            continue
        pages = pages_mentioning(strategy["pages"], t["label"], other_names(t["label"], codebook))
        if not pages:
            out.append({**t, "gap_check": {"result": "confirmed", "how": "script", "pages": [],
                                           "searched": sum(1 for p in strategy["pages"] if p["text"].strip())}})
            continue
        user = f"Need: {t['label']}\n\n" + "\n\n".join(f"[page {p['no']}]\n{p['text']}" for p in pages)
        r = gateway.call("gap_check", GAP_SYSTEM, user, GAP_SCHEMA, meta={"need": t["label"], "pages": [(p["no"], p["text"]) for p in pages],
                                                                             "also": other_names(t["label"], codebook)})
        by_no = {p["no"]: p for p in pages}
        data, checked = r.data, [p["no"] for p in pages]
        quote_ok = bool(data.get("quote")) and verify.check_quote(data["quote"], data.get("page"), by_no)["status"] != "not_found"
        if data.get("found") == "plan" and quote_ok:
            page = verify.check_quote(data["quote"], data.get("page"), by_no)["found_page"]
            resourced = {"amount": data["resources"], "quote": data.get("resources_quote", ""), "page": page} if data.get("resources") else None
            out.append({**t, "planned": {"page": page, "actions": [a for a in data.get("actions", []) if a][:3] or [data["quote"]],
                                         "partners": data.get("partners", [])},
                        "resourced": resourced, "status": "connected" if resourced else "no_resources",
                        "gap_check": {"result": "found", "how": "model", "pages": checked, "quote": data["quote"]}})
        elif data.get("found") == "declined" and quote_ok:
            page = verify.check_quote(data["quote"], data.get("page"), by_no)["found_page"]
            reason = data.get("reason", "")
            out.append({**t, "declined": {"page": page, "reason": reason, "reason_type": reason_type(reason)},
                        "status": "not_addressed_reason" if reason else "not_addressed_no_reason",
                        "gap_check": {"result": "declined_found", "how": "model", "pages": checked, "quote": data["quote"]}})
        else:
            out.append({**t, "gap_check": {"result": "confirmed", "how": "model", "pages": checked,
                                           "searched": sum(1 for p in strategy["pages"] if p["text"].strip())}})
    return out


# ---------------------------------------------------------------------------------------------------
# Why a need is not addressed
# ---------------------------------------------------------------------------------------------------
_REASONS = [
    ("others", r"already (?:being )?address|other (?:organi[sz]ations?|agenc|provider|entit)|better (?:positioned|suited|equipped)|led by|is addressing|are addressing"),
    ("resources", r"limited resources|lack(?:s|ing)? (?:of )?(?:the )?(?:resources|funding|staff|capacity)|resource constraints|insufficient|no (?:dental|\w+) staff|budget"),
    ("mission", r"mission|expertise|outside (?:the|our) (?:scope|purview)|not (?:within|part of)|core competenc"),
    ("lower_priority", r"lower priority|ranked lower|not (?:rank|select|priorit)|higher priorit|other needs"),
]


def reason_type(reason: str, given: str | None = None) -> str:
    """The kind of reason. The model's own answer is kept when it gave one; the patterns are the fallback."""
    if not (reason or "").strip():
        return "none"
    if given and given not in ("", "none"):
        return given
    low = reason.lower()
    return next((kind for kind, pattern in _REASONS if re.search(pattern, low)), "other")


def with_reason_types(not_addressed: list[dict]) -> list[dict]:
    return [{**d, "reason_type": reason_type(d.get("reason", ""), d.get("reason_type"))} for d in not_addressed]


# ---------------------------------------------------------------------------------------------------
# What the hospital says it did since the last assessment
# ---------------------------------------------------------------------------------------------------
FIGURE = re.compile(r"\b\d[\d,.]*")
YEAR = re.compile(r"^(?:19|20)\d\d$")
CODE_BEFORE = re.compile(r"\b[A-Z]{2,4}[ -]?$")       # "AB 2176", "HB-12": the number of a law or a form


def has_figure(text: str) -> bool:
    """True when a result gives a count or an amount: "42 units", "served 1,240 households", "87.8%". A year, or the
    number of a law or a form ("AB 2176", "2022"), is not a figure."""
    text = text or ""
    for m in FIGURE.finditer(text):
        number = m.group(0).rstrip(".,")
        if not number or YEAR.match(number) or CODE_BEFORE.search(text[:m.start()]):
            continue
        return True
    return False


def prior_actions(items: list[dict], pages: list[dict], needs: list[dict]) -> list[dict]:
    """Keep the reported actions whose words are on the page, and say whether each earlier need is still a priority."""
    by_no = {p["no"]: p for p in pages}
    out, seen = [], set()
    for item in items or []:
        action = (item.get("action") or "").strip()
        if not action:
            continue
        check = verify.check_quote(action, item.get("page"), by_no)
        key = verify._loose(action)
        if check["status"] == "not_found" or key in seen:
            continue
        seen.add(key)
        result = (item.get("result") or "").strip()
        if result and verify.check_quote(result, check["found_page"], by_no)["status"] == "not_found":
            result = ""                               # a result that is not on the page is not reported
        still = next((n["label"] for n in needs if _same_need(item.get("need") or "", n["label"])), "")
        out.append({"need": (item.get("need") or "").strip(), "action": action, "result": result, "page": check["found_page"],
                    "measured": has_figure(result), "still_priority": still})
    return out
