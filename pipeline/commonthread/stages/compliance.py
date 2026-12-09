"""The federal content checklist: what 26 CFR 1.501(r)-3 says a CHNA report and an implementation
strategy must contain. The checklist reports what was FOUND IN THE TEXT, with a page. It is a
reading aid for the hospital and the reviewer, not a legal determination.
"""
from __future__ import annotations

# (b)(6)(i)(A)-(F): the six items a CHNA report must include.
CHNA_ELEMENTS = [
    {"id": "community", "cite": "(b)(6)(i)(A)", "label": "Community served is defined, and how it was determined",
     "patterns": [r"community served", r"service area", r"defined? (?:its|the|our) community"]},
    {"id": "process", "cite": "(b)(6)(i)(B)", "label": "Process and methods used to conduct the assessment",
     "patterns": [r"\bmethods?\b", r"methodology", r"data sources"]},
    {"id": "input", "cite": "(b)(6)(i)(C)", "label": "How community input was solicited and taken into account",
     "patterns": [r"public health department", r"focus groups?", r"key informant", r"community input"]},
    {"id": "needs", "cite": "(b)(6)(i)(D)", "label": "Prioritised significant health needs, with the criteria used",
     "patterns": [r"prioriti[sz]ed", r"ranked"]},
    {"id": "resources", "cite": "(b)(6)(i)(E)", "label": "Resources potentially available to address the needs",
     "patterns": [r"resources (?:potentially )?available", r"existing (?:community )?resources"]},
    {"id": "evaluation", "cite": "(b)(6)(i)(F)", "label": "Evaluation of the impact of actions since the previous CHNA",
     "patterns": [r"evaluation of (?:the )?impact", r"since the (?:last|previous|prior) (?:chna|assessment)", r"progress since"]},
]


def chna_checklist(elements_found: dict) -> list[dict]:
    return [{"id": e["id"], "cite": e["cite"], "label": e["label"],
             "found": e["id"] in elements_found, "page": elements_found.get(e["id"], {}).get("page")}
            for e in CHNA_ELEMENTS]


def is_checklist(threads: list[dict]) -> list[dict]:
    """(c)(1)-(c)(3): for each significant need, a plan or a stated reason; a plan names actions,
    resources and any collaboration."""
    n = len(threads)
    planned = [t for t in threads if t["planned"]]
    declined = [t for t in threads if t["status"].startswith("not_addressed")]
    return [
        {"id": "each_need", "cite": "(c)(1)", "label": "Every need has a plan or is identified as not addressed",
         "found": all(t["planned"] or t["status"].startswith("not_addressed") for t in threads),
         "detail": f"{len(planned)} planned, {len(declined)} not addressed, of {n}"},
        {"id": "reason", "cite": "(c)(3)", "label": "A reason is given for each need not addressed",
         "found": all(t["status"] != "not_addressed_no_reason" for t in threads),
         "detail": ", ".join(t["label"] for t in threads if t["status"] == "not_addressed_no_reason") or "all have a reason"},
        {"id": "resources", "cite": "(c)(2)(ii)", "label": "Resources the hospital plans to commit are identified",
         "found": bool(planned) and all(t["resourced"] for t in planned),
         "detail": ", ".join(t["label"] for t in planned if not t["resourced"]) or "stated for every plan"},
        {"id": "collaboration", "cite": "(c)(2)(iii)", "label": "Planned collaboration is described",
         "found": any(t["planned"] and t["planned"].get("partners") for t in threads),
         "detail": f"{sum(1 for t in planned if t['planned'].get('partners'))} of {len(planned)} plans name a partner"},
    ]
