"""Stage 9. Confidence and routing: which findings a person must look at.

The score starts from the model's stated confidence and is then pulled down by evidence the
model cannot fake: the quote check, the inferred flag, OCR text, the meaning check. Research on
model confidence finds stated confidence alone is overconfident, so it is never used alone.
"""
from __future__ import annotations

import hashlib
import re

from .linkage import _same_need

LABEL_WORDS = 7         # a quote shorter than this that is not a sentence is a label: a list item, a heading, a table cell


def is_label(quote: str) -> bool:
    """A few words with no sentence end: "Mental Health", "weight loss surgery and programs"."""
    text = " ".join(quote.split())
    return len(text.split()) < LABEL_WORDS and not text.endswith((".", "!", "?"))


def names_own_priority(finding: dict, needs: list[str]) -> bool:
    """A label is enough evidence for one thing only: that the hospital names a priority, when the label's words
    match a need the hospital itself prioritised."""
    return finding["mechanism"] == "priority" and any(_same_need(finding["quote"], need) for need in needs)


def line_above(page_text: str, quote: str) -> str:
    """What a label sits under on its page: the nearest line above it that ends with a colon, which is how the
    heading of a list is written. Empty when there is none close by, when the label cannot be found on a line of
    its own, or when the quote already carries its heading."""
    bare = lambda t: re.sub(r"[^a-z0-9]+", "", t.lower())
    lines = [l.strip() for l in page_text.splitlines() if l.strip()]
    own = [l.strip() for l in quote.splitlines() if l.strip()]
    if not own or (len(own) > 1 and own[0].endswith(":")):
        return ""
    first = bare(own[0])
    at = next((i for i, l in enumerate(lines) if first and (bare(l).startswith(first) or first.startswith(bare(l)) and len(bare(l)) > 3)), None)
    if not at:
        return ""
    for back in range(at - 1, max(at - 9, -1), -1):
        if lines[back].endswith(":"):
            return lines[back]
    return ""

CHECK_WEIGHT = {"exact": 1.0, "normalised": 0.97, "tolerant": 0.85, "wrong_page": 0.6, "not_found": 0.0}


LOOK_CAP = 0.9          # the most a second look by the ordinary checker can count for; the strongest model's own figure is used as given
LABEL_LOOK = 0.8        # a label is cleared by a second look only at or above this confidence


def score(finding: dict, with_look: bool = True) -> float:
    """One number from the model's confidence and the checks. A second look, when there was one, is the reading made
    with the most context: where it supports the code its confidence is used and an earlier objection is set aside;
    where it does not, it counts as a failed second reading."""
    look = finding.get("second_look") if with_look else None
    confidence = float(finding.get("confidence", 0.5))
    if look and look["supported"]:
        confidence = look["confidence"] if look["strong"] else min(max(confidence, look["confidence"]), LOOK_CAP)
    s = confidence * CHECK_WEIGHT[finding["check"]]
    if finding.get("inferred"):
        s *= 0.9          # an inferred mechanism lowers the score a little; it does not by itself force review
    if finding.get("ocr"):
        s *= 0.9
    if (look and not look["supported"]) or (finding.get("meaning_supported") is False and not look):
        s *= 0.5
    if finding.get("flags"):
        s *= 0.9
    return round(s, 3)


CHECK_WORDS = {"normalised": "quote matched once spacing and punctuation were tidied", "tolerant": "quote matched only loosely",
               "wrong_page": "quote found on another page", "not_found": "quote not in the document"}


def score_steps(finding: dict, s: float, threshold: float, accept: bool) -> str:
    """How the score was reached, step by step, in words: the AI's confidence, each check that changed it, and the
    outcome against the bar. It follows score() exactly, so the figures always agree with it."""
    look = finding.get("second_look")
    first = float(finding.get("confidence", 0.5))
    steps = [f"AI's confidence {first:.2f}"]
    if look and look["supported"]:
        used = look["confidence"] if look["strong"] else min(max(first, look["confidence"]), LOOK_CAP)
        if used != first:
            steps.append(f"{used:.2f} after the {'stronger model' if look['strong'] else 'second reading with the neighbouring page'}")
    if CHECK_WEIGHT[finding["check"]] != 1.0:
        steps.append(f"x {CHECK_WEIGHT[finding['check']]:g} {CHECK_WORDS[finding['check']]}")
    if finding.get("inferred"):
        steps.append("x 0.9 mechanism inferred, not stated")
    if finding.get("ocr"):
        steps.append("x 0.9 page text read from a picture")
    if (look and not look["supported"]) or (finding.get("meaning_supported") is False and not look):
        steps.append("x 0.5 a second reader did not support the code")
    if finding.get("flags"):
        steps.append("x 0.9 flagged: " + ", ".join(finding["flags"]))
    if s >= threshold and not accept:
        end = "sent to a person for the reason shown"
    else:
        end = "accepted automatically" if accept else "below the bar, so sent to a person"
    return "; ".join(steps) + f" = score {s:.2f}, bar {threshold:.2f}: {end}."


def reasons(finding: dict) -> list[str]:
    out = []
    if finding["check"] == "not_found":
        out.append("Quote is not in the document")
    elif finding["check"] == "wrong_page":
        out.append(f"Quote found on page {finding['found_page']}, not the page given")
    elif finding["check"] == "tolerant":
        out.append("Quote matched only loosely (text read from a picture)")
    if finding.get("inferred"):
        out.append("Mechanism inferred, not stated")
    look = finding.get("second_look")
    if finding.get("meaning_supported") is False and not (look and look["supported"]):
        out.append("Second model: quote does not support the code")
    if finding.get("ocr"):
        out.append("Page text came from OCR")
    out += [f.capitalize() for f in finding.get("flags", [])]
    return out


def look_reason(look: dict, accepted: bool) -> str:
    """What the second look added, in words that are the same for every finding so they can be counted."""
    who = "Also checked by a stronger model" if look["strong"] else "Read again with the neighbouring page"
    if not look["supported"]:
        return f"{who}: it does not support the code"
    return f"{who}: it supports the code" + ("" if accepted else ", score still below the bar")


def _in_sample(finding_id: str, rate: float) -> bool:
    """Deterministic random sample, so a re-run audits the same rows."""
    return int(hashlib.sha256(finding_id.encode()).hexdigest(), 16) % 10_000 < rate * 10_000


def audit_rates(history: list[dict], base: float, low: float = 0.02, high: float = 0.25, enough: int = 5) -> dict[str, float]:
    """The share of automatically accepted findings a person still sees, for each domain. A domain whose audits keep
    coming back clean is sampled at half the usual share, down to `low`. A domain where an audit found an error is
    sampled at twice the share for each error, up to `high`. Domains with fewer than `enough` audits keep the base."""
    seen: dict[str, list[bool]] = {}
    for h in history:
        if h.get("audit") and h.get("reviewed") and not h.get("copied"):
            seen.setdefault(h["domain"], []).append(h.get("decision") == "accept")
    out = {}
    for domain, clean in seen.items():
        errors = clean.count(False)
        if errors:
            out[domain] = round(min(high, base * 2 ** errors), 4)
        elif len(clean) >= enough:
            out[domain] = round(max(low, base / 2), 4)
    return out


def route(findings: list[dict], thresholds: dict[str, float], default: float, audit_rate: float,
          needs: list[str] | None = None, audit_by_domain: dict[str, float] | None = None, allowed: dict | None = None) -> list[dict]:
    """Add score, route (accept | review) and audit (True for sampled accepted rows).
    `needs` are the names of the needs the hospital prioritised, for the label rule.
    `audit_by_domain` replaces the audit share for the domains it names.
    `allowed` lists, for the domains that do not have every mechanism, the mechanisms they do have."""
    out = []
    for f in findings:
        f = {k: v for k, v in f.items() if k != "settled_by"}
        s = score(f)
        look = f.get("second_look")
        threshold = thresholds.get(f["domain"], default)
        accept = s >= threshold and f["check"] != "not_found"
        why = reasons(f)
        label = bool(f.get("quote")) and is_label(f["quote"])
        if label and not names_own_priority(f, needs or []):
            cleared = bool(look and look["supported"] and look["confidence"] >= LABEL_LOOK and (look["strong"] or look.get("heading")))
            if not cleared:
                accept = False                       # thin evidence: a person decides
                why.append("Label only: a few words, not a sentence")
        if allowed and f["domain"] in allowed and f["mechanism"] not in allowed[f["domain"]]:
            accept = False
            why.append("The codebook has no code for this domain in this mechanism")
        settled = ""
        if look:
            first = score(f, with_look=False)
            if accept and (first < threshold or (label and not names_own_priority(f, needs or [])) or f.get("meaning_supported") is False):
                settled = "a stronger model" if look["strong"] else "the neighbouring page"
            else:
                why.append(look_reason(look, accept))
        rate = (audit_by_domain or {}).get(f["domain"], audit_rate)
        out.append({**f, "score": s, "threshold": threshold, "route": "accept" if accept else "review",
                    "audit": accept and _in_sample(f["id"], rate), "reasons": why, "label_only": label,
                    "score_why": score_steps(f, s, threshold, accept),
                    **({"settled_by": settled} if settled else {})})
    return audit_agreement(out)


def audit_agreement(routed: list[dict]) -> list[dict]:
    """Where a second model agreed with the first and the finding was accepted, a person still sees at least one, so
    the agreement of two models is itself audited. Where the two disagree the finding goes to a person anyway."""
    agreed = [f for f in routed if f["route"] == "accept" and f.get("meaning_supported") is True]
    if agreed and not any(f["audit"] for f in agreed):
        pick = min(agreed, key=lambda f: hashlib.sha256(("agree:" + f["id"]).encode()).hexdigest())
        routed = [{**f, "audit": True} if f is pick else f for f in routed]
    return routed
