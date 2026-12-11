"""Stage 12. Codebook loop: from passages no domain covered, suggest changes to the codebook; a person decides.

The method follows concept induction (LLooM): set aside uncovered passages while coding, group
them into named candidates with a definition, and show the passages behind each. The AI is given
the complete codebook, so a theme an existing code already covers, or nearly covers, becomes a
suggested change to that code, not a duplicate code. Nothing enters the codebook until a person
approves it.
"""
from __future__ import annotations

import copy
import re

SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["candidates"],
    "properties": {"candidates": {"type": "array", "items": {
        "type": "object", "additionalProperties": False,
        "required": ["kind", "existing_domain", "name", "definition", "why_no_code_fits", "addition", "passage_ids"],
        "properties": {"kind": {"type": "string", "enum": ["change", "new"]},
                       "existing_domain": {"type": "string"},
                       "name": {"type": "string"}, "definition": {"type": "string"},
                       "why_no_code_fits": {"type": "string"},
                       "addition": {"type": "string"},
                       "passage_ids": {"type": "array", "items": {"type": "string"}}}}}},
}


def propose(uncovered: list[dict], gateway, codebook: dict) -> list[dict]:
    """uncovered: [{id, text, doc_type, page}] -> candidate domains with their supporting passages."""
    if not uncovered:
        return []
    system = ("Group these passages into themes for the codebook. The complete codebook is below: read every "
              "definition, and what counts and does not count, before you suggest anything.\n"
              "Give every theme a short name for its subject, whichever kind it is. For each theme decide one of two things.\n"
              "change: an existing domain covers the theme, or nearly does. Give its id as existing_domain, and in addition "
              "one sentence to add to what counts for that domain, so the passages would be coded there. Do not propose a new domain.\n"
              "new: no existing domain covers it. Give a name and a definition, say in why_no_code_fits why each close domain "
              "does not fit, and leave existing_domain and addition empty.\n"
              "Never suggest a domain whose meaning duplicates or is a part of an existing one.\n\nTHE CODEBOOK\n" + full_text(codebook))
    user = "\n".join(f"[{p['id']}] {p['text']}" for p in uncovered)
    response = gateway.call("concept_induction", system, user, SCHEMA, meta={"passages": uncovered, "codebook": codebook})
    by_id = {p["id"]: p for p in uncovered}
    ids = {d["id"] for d in codebook["domains"]}
    out = []
    for c in (response.data or {}).get("candidates", []):          # an answer cut off at its limit has none
        if c.get("kind") == "change" and c.get("existing_domain") not in ids:
            c = {**c, "kind": "new", "existing_domain": "", "addition": ""}      # a change to a code that does not exist is a new code
        if not (c.get("name") or "").strip():                                  # a suggestion is always named, so a person can tell them apart
            target = next((d["name"] for d in codebook["domains"] if d["id"] == c.get("existing_domain")), "")
            c = {**c, "name": f"Wider {target}" if target else " ".join((c.get("definition") or "Unnamed subject").split()[:4])}
        out.append({**c, "passages": [by_id[i] for i in c["passage_ids"] if i in by_id], "support": len(c["passage_ids"])})
    return out


def full_text(codebook: dict) -> str:
    """Every domain as the AI is given it when it suggests changes: id, name, definition, what counts, what does not."""
    return "\n".join(f"- {d['id']} | {d['name']}: {d.get('definition', '')} Counts: {d.get('include') or 'not written'}. "
                     f"Does not count: {d.get('exclude') or 'not written'}." for d in codebook["domains"])


def approve(codebook: dict, candidate: dict, cues: list[str]) -> dict:
    """Return a NEW codebook version with the candidate added. The old version is not changed."""
    new = copy.deepcopy(codebook)
    new["version"] = codebook["version"] + 1
    new["domains"].append({
        "id": re.sub(r"[^a-z]+", "_", candidate["name"].lower()).strip("_"),
        "name": candidate["name"], "definition": candidate["definition"],
        "include": "", "exclude": "", "cues": cues,     # a person writes include and exclude when approving
    })
    new["note"] = f"v{new['version']}: added '{candidate['name']}' from {candidate['support']} uncovered passages."
    return new


def affected_pages(pages: list[dict], cues: list[str]) -> list[int]:
    """Pages to re-code after a change: only those whose text mentions the changed domain."""
    return [p["no"] for p in pages if p.get("decision") == "KEEP" and any(c in p["text"].lower() for c in cues)]
