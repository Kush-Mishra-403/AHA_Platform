"""Stage 14, the sheets a person reads. Two tables in the layout of the team's pilot workbook:

  Codes applied    one line per document, domain and mechanism, merged from the accepted findings
  Gaps observed    one line per suggested domain

Documents stay separate, so what the needs assessment names can be compared with what the
strategy says will be done.
"""
from __future__ import annotations

CODES_COLUMNS = ["Hospital ID", "Hospital", "Document", "Domain", "Mechanism",
                 "Evidence (quote / paraphrase)", "Location", "Confidence", "Notes", "Activity type"]
VOICED = "voiced"       # the line for a need the community voiced and the hospital did not adopt, when the team keeps those apart
VOICED_NAME = "Voiced by the community"
GAPS_COLUMNS = ["Theme in source text", "Evidence", "Why no current code fits", "Suggested addition"]


def page_ranges(pages: list[int]) -> str:
    """[4, 5, 20, 21, 23] -> '4-5, 20-21, 23'"""
    out, run = [], []
    for p in sorted(set(pages)):
        if run and p == run[-1] + 1:
            run.append(p)
        else:
            if run:
                out.append(run)
            run = [p]
    if run:
        out.append(run)
    return ", ".join(str(r[0]) if len(r) == 1 else f"{r[0]}-{r[-1]}" for r in out)


def confidence_label(scores: list[float]) -> str:
    """The line is as strong as its weakest accepted finding."""
    low = min(scores)
    return "High" if low >= 0.85 else "Medium" if low >= 0.7 else "Low"


def codes_applied(findings: list[dict], codebook: dict) -> list[dict]:
    """Merge accepted findings into one line per document, domain and mechanism."""
    domains = {d["id"]: i for i, d in enumerate(codebook["domains"])}
    mechanisms = {m["id"]: i for i, m in enumerate(codebook["mechanisms"])}
    order = [a["id"] for a in codebook.get("activities", [])]
    groups: dict[tuple, list[dict]] = {}
    for f in findings:
        if f.get("final") == "accepted":
            groups.setdefault((f["doc_type"], f["domain"], VOICED if f.get("voiced") else f["mechanism"]), []).append(f)
    rows = []
    for (doc, domain, mechanism), items in groups.items():
        items = sorted(items, key=lambda f: (f.get("found_page") or f.get("page") or 0, f["id"]))
        notes = []
        reviewed = sum(1 for f in items if f.get("reviewed"))
        if reviewed:
            notes.append(f"{reviewed} of {len(items)} decided by a reviewer")
        if any(f.get("inferred") for f in items):
            notes.append("mechanism inferred, not stated")
        if any(f.get("speaker") == "community" for f in items):
            notes.append("reported by residents")
        rows.append({
            "doc_type": doc, "domain": domain, "mechanism": mechanism,
            "evidence": [f["quote"] for f in items],
            "pages": sorted({f.get("found_page") or f["page"] for f in items if (f.get("found_page") or f.get("page"))}),
            "location": f"{doc} p.{page_ranges([f.get('found_page') or f['page'] for f in items if (f.get('found_page') or f.get('page'))])}",
            "confidence": confidence_label([f["score"] for f in items]),
            "findings": len(items), "notes": "; ".join(notes),
            "activities": sorted({f["activity"] for f in items if f.get("activity") not in (None, "", "none")},
                                 key=lambda a: order.index(a) if a in order else 99),
        })
    return sorted(rows, key=lambda r: (r["doc_type"], domains.get(r["domain"], 99), mechanisms.get(r["mechanism"], 99)))


def gaps_observed(candidates: list[dict]) -> list[dict]:
    """The suggested domains, in the columns of the pilot's gaps sheet."""
    return [{
        "theme": c["name"],
        "evidence": [f"{p['text']} ({p['doc_type']} p.{p['page']})" for p in c["passages"]],
        "why": c["why_no_code_fits"],
        "suggestion": f"Add \"{c['name']}\" as a domain: {c['definition']}",
    } for c in candidates]
