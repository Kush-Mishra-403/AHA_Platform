"""Stages 10 and 11. Human review and the learning loop.

What the team called the "RLHF" idea, stated plainly: reviewer decisions are fed back so the
next run needs less review. No model is retrained. Three things change:
  1. the example bank: decided findings become worked examples in the prompt, per domain;
  2. the thresholds: each domain's auto-accept bar moves to meet a target precision;
  3. the codebook wording: recurring confusions are written into the definitions by a person.
A fixed share of decisions is held out and never used for any of the three, so accuracy can be
reported honestly.
"""
from __future__ import annotations

import hashlib
from collections import defaultdict


def is_held_out(finding_id: str, share: float) -> bool:
    return int(hashlib.sha256(("holdout:" + finding_id).encode()).hexdigest(), 16) % 1000 < share * 1000


def finding_key(f: dict) -> str:
    """A name for a finding that survives a recompute: its document, page, code and words."""
    words = " ".join(f["quote"].lower().split())
    blob = "|".join([f["doc_type"], str(f.get("page")), f["domain"], f["mechanism"], words])
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


def record_decisions(findings: list[dict], decisions: dict[str, dict], held_out_share: float) -> list[dict]:
    """decisions: {finding id or finding key: {"decision": accept|edit|reject, "reviewer": str, "note": str, ...edits}}"""
    out = []
    for f in findings:
        f = {**f, "key": finding_key(f)}
        d = decisions.get(f["id"]) or decisions.get(f["key"])
        if d is None:
            final = "accepted" if f["route"] == "accept" else "pending"
            out.append({**f, "final": final, "reviewed": False})
            continue
        edited = {k: v for k, v in d.items() if k in ("domain", "mechanism", "quote")}
        final = {"accept": "accepted", "edit": "accepted", "reject": "rejected"}[d["decision"]]
        out.append({**f, **edited, "final": final, "reviewed": True, "decision": d["decision"],
                    "reviewer": d.get("reviewer", ""), "review_note": d.get("note", ""),
                    "held_out": is_held_out(f["id"], held_out_share),
                    # A decision made on an identical passage elsewhere and applied here. It counts in the results,
                    # and is left out of the examples and the bars so that one decision is not counted twice.
                    **({"copied": d["copied_from"]} if d.get("copied_from") else {}),
                    **({"via": d["via"]} if d.get("via") else {})})
    return out


def example_bank(history: list[dict], per_domain: int = 3) -> dict[str, list[dict]]:
    """Worked examples for the prompt, from reviewed findings that are NOT held out.
    Rejected findings are kept too: a clear wrong example teaches as much as a right one."""
    bank: dict[str, list[dict]] = defaultdict(list)
    usable = [h for h in history if h.get("reviewed") and not h.get("held_out") and not h.get("copied") and h["check"] != "not_found"]
    for h in sorted(usable, key=lambda h: (h["final"] != "rejected", -h["score"])):   # wrong examples first
        if len(bank[h["domain"]]) < per_domain:
            bank[h["domain"]].append({"quote": h["quote"], "mechanism": h["mechanism"],
                                      "accepted": h["final"] == "accepted", "note": h.get("review_note", "")})
    return dict(bank)


def calibrate_thresholds(history: list[dict], target_precision: float, default: float, min_reviewed: int = 5) -> dict[str, float]:
    """For each domain, the lowest score bar at which reviewed findings above it meet the target
    precision. Domains with too little history keep the default."""
    by_domain: dict[str, list[dict]] = defaultdict(list)
    for h in history:
        if h.get("reviewed") and not h.get("held_out") and not h.get("copied"):
            by_domain[h["domain"]].append(h)
    out = {}
    for domain, rows in by_domain.items():
        if len(rows) < min_reviewed:
            out[domain] = default
            continue
        best = 1.01                                    # nothing auto-accepted unless a bar qualifies
        for bar in sorted({r["score"] for r in rows}, reverse=True):
            above = [r for r in rows if r["score"] >= bar]
            if sum(r["final"] == "accepted" for r in above) / len(above) >= target_precision:
                best = bar
            else:
                break
        out[domain] = round(min(best, 1.0), 3) if best <= 1 else 1.0
    return out


def metrics(history: list[dict]) -> dict:
    """Accuracy on the held-out reviewed findings, and how much went to review."""
    held = [h for h in history if h.get("reviewed") and h.get("held_out")]
    reviewed = [h for h in history if h.get("reviewed")]
    by_domain = defaultdict(lambda: {"reviewed": 0, "accepted": 0})
    for h in reviewed:
        by_domain[h["domain"]]["reviewed"] += 1
        by_domain[h["domain"]]["accepted"] += h["final"] == "accepted"
    return {
        "findings": len(history),
        "sent_to_review": sum(h["route"] == "review" for h in history),
        "review_rate": round(sum(h["route"] == "review" for h in history) / max(1, len(history)), 3),
        "reviewed": len(reviewed),
        "held_out": len(held),
        "held_out_precision": round(sum(h["final"] == "accepted" for h in held) / len(held), 3) if held else None,
        "by_domain": {k: {**v, "precision": round(v["accepted"] / v["reviewed"], 3)} for k, v in by_domain.items()},
    }


def simulated_reviewer(findings: list[dict], codebook: dict) -> dict[str, dict]:
    """FOR THE MOCK RUN ONLY. Stands in for a person so the loop can be demonstrated offline:
    rejects quotes that are not in the document, accepts quotes that name the domain."""
    cues = {d["id"]: d["cues"] for d in codebook["domains"]}
    out = {}
    for f in findings:
        if f["route"] != "review" and not f["audit"]:
            continue
        if f["check"] == "not_found":
            out[f["id"]] = {"decision": "reject", "reviewer": "simulated", "note": "Quote is not on the page."}
        elif f["speaker"] == "resource_list":
            out[f["id"]] = {"decision": "reject", "reviewer": "simulated",
                            "note": "A directory of organisations is not a hospital action or a stated priority."}
        elif f["speaker"] == "community" and f["mechanism"] != "priority":
            out[f["id"]] = {"decision": "edit", "mechanism": "priority", "reviewer": "simulated",
                            "note": "A resident describing a problem is need, not hospital action."}
        elif any(c in f["quote"].lower() for c in cues[f["domain"]]):
            out[f["id"]] = {"decision": "accept", "reviewer": "simulated", "note": ""}
        else:
            out[f["id"]] = {"decision": "reject", "reviewer": "simulated", "note": "Quote does not support the domain."}
    return out
