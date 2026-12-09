"""Stage 13. Link need to strategy to resources: follow each need and say where the thread stops.

Schedule H dollars are NOT attached to individual needs. The form reports community benefit by
IRS category for the whole filing organisation, so dollars are shown beside the threads, never
divided among them.
"""
from __future__ import annotations

import re

STOP = {"and", "of", "the", "to", "for", "in", "a", "access", "health", "care", "services", "community"}
# Needs are often written as goals ("Increase access to affordable healthcare"). The verb says nothing about which need it is.
GOAL = {"increase", "increased", "increasing", "improve", "improved", "improving", "reduce", "reducing", "promote", "promotion", "promoting",
        "continue", "continued", "expand", "expanding", "expansion", "address", "addressing", "support", "supporting", "enhance", "ensure", "within"}


def _tokens(label: str) -> set[str]:
    """The meaningful words of a need's name. "Healthcare" and "health care" are the same words, and a
    name made only of common words ("Access to Health Care") is compared on all of them."""
    words = set(re.findall(r"[a-z]+", label.lower().replace("healthcare", "health care"))) - GOAL
    return {w for w in words if w not in STOP and len(w) > 2} or words


LITTLE = {"and", "of", "the", "to", "for", "in", "a"}


def _words(label: str) -> set[str]:
    """Every word of a need's name but the little ones."""
    return {w for w in re.findall(r"[a-z]+", label.lower().replace("healthcare", "health care")) if w not in LITTLE and w not in GOAL}


def _same_need(a: str, b: str) -> bool:
    """Needs are often renamed between the CHNA and the IS; match on shared meaningful words. When one of the two
    names is made only of common words ("Access to Health Services"), both are compared on all their words, and
    then two shared words are asked for, or the whole of the shorter name."""
    da, db = _words(a) - STOP, _words(b) - STOP
    if da and db:
        ta, tb = _tokens(a), _tokens(b)
        return bool(ta & tb) and len(ta & tb) / min(len(ta), len(tb)) >= 0.5
    wa, wb = _words(a), _words(b)
    shared, short = wa & wb, min(len(wa), len(wb))
    return bool(shared) and (len(shared) >= 2 or len(shared) == short) and len(shared) / short >= 0.5


def closeness(a: str, b: str) -> float:
    """How well two names of a need fit: 0 when they are not the same need, up to 1 when every word is shared."""
    if not _same_need(a, b):
        return 0.0
    wa, wb = _words(a), _words(b)
    return len(wa & wb) / max(1, len(wa | wb))


def best(label: str, items: list[dict]) -> dict | None:
    """The item whose need is the same as this one and fits it best. The first one wins a tie."""
    scored = [(closeness(label, i["need"]), -n, i) for n, i in enumerate(items)]
    top = max(scored, key=lambda x: (x[0], x[1]), default=None)
    return top[2] if top and top[0] > 0 else None


def build_threads(needs: list[dict], strategies: list[dict], not_addressed: list[dict]) -> list[dict]:
    """One thread per prioritised need: named (CHNA) -> planned (IS) -> resourced (IS)."""
    threads = []
    for need in sorted(needs, key=lambda n: n["rank"]):
        plan = best(need["label"], strategies)
        declined = best(need["label"], not_addressed)
        resourced = None
        if plan and plan.get("resources"):
            resourced = {"amount": plan["resources"], "quote": plan["resources_quote"], "page": plan["page"]}
        if plan and resourced:
            status = "connected"
        elif plan:
            status = "no_resources"
        elif declined:
            status = "not_addressed_reason" if declined["reason"] else "not_addressed_no_reason"
        else:
            status = "no_strategy"
        threads.append({
            "rank": need["rank"], "label": need["label"],
            "named": {"page": need["page"], "quote": need["quote"]},
            "planned": plan and {"page": plan["page"], "actions": plan["actions"], "partners": plan["partners"]},
            "resourced": resourced,
            "declined": declined and {"page": declined["page"], "reason": declined["reason"], "reason_type": declined.get("reason_type", "")},
            "status": status,
        })
    return threads


STATUS_TEXT = {
    "connected": "Connected",
    "no_resources": "No resources stated",
    "not_addressed_reason": "Not addressed: reason given",
    "not_addressed_no_reason": "Not addressed: no reason",
    "no_strategy": "No strategy found",
}


def summary(threads: list[dict]) -> dict:
    counts = {k: sum(t["status"] == k for t in threads) for k in STATUS_TEXT}
    return {"needs": len(threads), **counts,
            "connected_share": round(counts["connected"] / len(threads), 3) if threads else None}
