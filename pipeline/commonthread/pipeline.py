"""Runs the stages in the order declared in spec.py, for one hospital's packet of documents.

`run_packet` is the whole pipeline. Each block below is one stage; the stage id in the comment
matches spec.py and the Pipeline page in the team reference.
"""
from __future__ import annotations

import copy
import datetime as dt
from pathlib import Path

from . import __version__
from .ledger import Gateway
from .stages import anatomy, codebook_loop, coding, compliance, feedback, gaps, intake, linkage, outputs, prechecks, routing, schedule_h, second, textlayer, verify

# The optional parts of a run. settings["features"] overrides these; the server keeps them where a person can change them.
FEATURES = {
    "page_gate": False,            # a cheap first reading decides which pages have anything to classify
    "argue_against": False,        # the second reading is done by a stronger model that argues against the code
    "neighbour_pages": True,       # an unsure finding is read again with the part of the next page its section needs
    "stronger_pass": False,        # an unsure finding is read by the strongest model before a person sees it
    "verify_gaps": True,           # "no plan for this need" is checked against the strategy before it is reported
    "community_needs": "leave_out",   # a need the community voices and the hospital does not adopt: leave_out | own_category | priority
}


def run_packet(hospital: dict, files: list[dict], settings: dict, codebook: dict, cost_model: dict,
               decisions: dict | None = None, progress=None, examples: dict | None = None,
               thresholds: dict | None = None, gateway: Gateway | None = None,
               only_pages: dict | None = None, prior: list | None = None, audit_rates: dict | None = None) -> dict:
    """files: [{name, raw}] where raw is the document text with page markers. A file may carry "doc_type" (CHNA, IS
    or 990): it is then read as that, and the kind is not worked out again from its name or its first pages.
    decisions: reviewer decisions by finding id or key. When None, the simulated reviewer stands in
    (mock runs only) and the result says so.
    progress(stage, done, total): called as the run moves on. It may raise to stop the run.
    examples, thresholds: what earlier review taught: worked examples for the prompt and a bar per domain.
    only_pages: {doc_type: [page numbers]} to classify again; `prior` holds the earlier findings, which are
    kept for every other page. Used after a codebook change, so only the pages it touches are paid for.
    audit_rates: {domain: share} of accepted findings a person still sees, where review has moved it from the usual share."""
    layers = settings["layers"]
    features = {**FEATURES, **settings.get("features", {})}
    settings = {**settings, "features": features}
    review = settings["review"]
    gateway = gateway or Gateway(settings, cost_model)
    tell = progress or (lambda stage, done=0, total=0: None)
    tell("Sorting the files")

    # 1 intake -------------------------------------------------------------------------
    registry = intake.build_registry([
        {"name": f["name"], "data": f["raw"].encode("utf-8"), "first_text": f["raw"][:3000]} for f in files])
    doc_type_of = {l["file"]: l["as_type"] for l in registry["links"]}
    doc_type_of.update({f["name"]: f["doc_type"] for f in files if f.get("doc_type")})      # filed by a person or by the server: that decides

    documents = {}
    for f in files:
        doc_type = doc_type_of[f["name"]]
        # 2 text ------------------------------------------------------------------------
        pages = textlayer.read_pages_txt(f["raw"])
        texts = [p["text"] for p in pages]
        # 3 anatomy ---------------------------------------------------------------------
        shape = anatomy.anatomy(texts, doc_type) if layers["appendix_split"] and doc_type != "990" else \
            {"pages": len(pages), "core": {"start": 1, "end": len(pages)},
             "appendix": {"start": None, "method": "layer off" if doc_type != "990" else "not applicable", "label": ""},
             "appendix_pages": 0, "is_start": None}
        # 4 prechecks -------------------------------------------------------------------
        pages = prechecks.precheck(pages, shape["core"]["end"], layers["prechecks"], settings["prechecks"]["min_words"])
        documents[doc_type] = {"file": f["name"], "doc_type": doc_type, "pages": pages, "anatomy": shape}

    # One file saved as both the needs assessment and the strategy: read it once. Where the strategy
    # chapter can be found, each document keeps its own part. Where it cannot, the pages are classified
    # once, as the needs assessment, and the strategy is read from them only for its plans.
    combined = "none"
    if {"CHNA", "IS"} <= set(documents) and \
            [p["text"] for p in documents["CHNA"]["pages"]] == [p["text"] for p in documents["IS"]["pages"]]:
        split = anatomy.find_is_split([p["text"] for p in documents["CHNA"]["pages"]])
        start, cut = (split["page"], split["line"]) if split else (None, 0)
        combined = "split" if start else "one reading"
        for doc_type, mine, why in (("CHNA", lambda n: n < start, "strategy part of a combined file"),
                                    ("IS", lambda n: n >= start, "needs assessment part of a combined file")):
            if start:
                pages = []
                for p in documents[doc_type]["pages"]:
                    if cut and p["no"] == start:          # the strategy begins part-way down this page: each document keeps its own part
                        lines = p["text"].split("\n")
                        p = {**p, "text": "\n".join(lines[:cut] if doc_type == "CHNA" else lines[cut:]),
                             "part": "the part above the strategy heading" if doc_type == "CHNA" else "the part from the strategy heading down"}
                    elif not mine(p["no"]) and p["decision"] != "SKIP":
                        p = {**p, "decision": "SKIP", "reason": why}
                    pages.append(p)
                documents[doc_type]["pages"] = pages
            documents[doc_type]["anatomy"]["is_start"] = start

    findings, uncovered, facts, dropped, withdrawn, gated, turned_down = [], [], {}, [], [], 0, []
    for doc_type in ("CHNA", "IS"):
        if doc_type not in documents:
            continue
        doc = documents[doc_type]
        if combined == "one reading" and doc_type == "IS":
            tell("Reading the combined file for its plans")
            facts[doc_type] = coding.extract_facts(doc, gateway, as_type="IS")
            continue
        # 5 chna / 6 is -----------------------------------------------------------------
        # The document is read once as a whole for its own priorities, and every page is then
        # coded knowing them. A remark by a resident is no longer mistaken for a priority.
        tell(f"Reading the {doc_type} for its priorities")
        facts[doc_type] = coding.extract_facts(doc, gateway)
        again = None if only_pages is None else set(only_pages.get(doc_type, []))
        if features["page_gate"]:
            empty = set(coding.gate_pages(doc, gateway, codebook, progress=lambda done, total, d=doc_type: tell(f"First reading of the {d}", done, total)))
            doc["pages"] = [{**p, "gated": True} if p["no"] in empty else p for p in doc["pages"]]
            gated += len(empty)
        coded = coding.code_document(doc, gateway, codebook, settings, examples=examples, only=again,
                                     context=coding.page_context(doc_type, facts),
                                     progress=lambda done, total, d=doc_type: tell(f"Classifying the {d}", done, total))
        uncovered += coded["uncovered"]
        dropped += coded["dropped"]
        # What the AI rated below the minimum it reports is kept, with its quote found on the page, for the blind check.
        low = [d for d in coded["dropped"] if d.get("quote") and d.get("domain") and d.get("mechanism")]
        if low and layers["verify"]:
            low = verify.verify_findings(low, doc["pages"], review["quote_word_limit"])
        turned_down += [{**d, "why": "low_score"} for d in low]
        if again is not None:              # keep what was found before on the pages that were not read again
            kept_before = [dict(f) for f in (prior or []) if f["doc_type"] == doc_type and f.get("page") not in again]
            coded["findings"] = kept_before + coded["findings"]
            for n, f in enumerate(coded["findings"], start=1):
                f["id"] = f"{doc_type}-p{f.get('page') or 0}-{n}"
        # 8 verify ----------------------------------------------------------------------
        checked = verify.verify_findings(coded["findings"], doc["pages"], review["quote_word_limit"]) \
            if layers["verify"] else [{**x, "check": "exact", "found_page": x["page"], "ocr": False, "flags": []} for x in coded["findings"]]
        if layers["verify"] and features["argue_against"]:
            tell(f"Arguing against the codes of the {doc_type}")
            by_id = {d["id"]: d for d in codebook["domains"]}
            checked, gone = second.argue(checked, gateway, codebook, doc["pages"], lambda f: verify.is_risky(f, by_id[f["domain"]]))
            withdrawn += gone
        elif layers["verify"]:
            tell(f"Second reading of the {doc_type}")
            checked = verify.meaning_check(checked, gateway, codebook, doc["pages"])
        findings += checked

    # 7 scheduleh ----------------------------------------------------------------------
    line7 = None
    if "990" in documents:
        line7 = schedule_h.read_all(documents["990"]["pages"]) or \
            {"page": None, "rows": [], "reconciles": False, "needs_review": True, "checks": [], "missing_rows": ["all"]}

    # 9 routing ------------------------------------------------------------------------
    default = review["auto_accept_threshold"] if layers["routing"] else 0.0
    own_needs = [n["label"] for n in facts.get("CHNA", {}).get("needs", [])]
    # A need the community voices and the hospital does not adopt. Left out of the codes, kept in a category of its
    # own, or counted as a priority, as the team has set. A need the hospital adopted is the hospital speaking.
    voiced_only = lambda f: (f.get("speaker") == "community" and f["mechanism"] == "priority"
                             and not any(linkage._same_need(f["quote"], need) for need in own_needs))
    community = [f for f in findings if voiced_only(f)]
    if features["community_needs"] == "leave_out":
        findings = [f for f in findings if not voiced_only(f)]
    elif features["community_needs"] == "own_category":
        findings = [{**f, "voiced": True} if voiced_only(f) else f for f in findings]
    for f in findings:                               # what a label sits under on its page, for the person who reviews it
        if routing.is_label(f["quote"]):
            page = next((p for p in documents[f["doc_type"]]["pages"] if p["no"] == (f.get("found_page") or f.get("page"))), None)
            f["above"] = routing.line_above(page["text"], f["quote"]) if page else ""
    allowed = {d["id"]: d["mechanisms"] for d in codebook["domains"] if d.get("mechanisms")}
    route = lambda rows, bars: routing.route(rows, bars, default, review["audit_sample_rate"], own_needs, audit_rates, allowed)
    routed = route(findings, thresholds or {})
    # 9b second look: what is headed for a person is read once more, where there is something new to read it with
    if layers["routing"] and (features["neighbour_pages"] or features["stronger_pass"]):
        looked = second.second_look(routed, documents, gateway, codebook, features, own_needs,
                                    progress=lambda done, total: tell("Reading unsure passages again", done, total))
        if any("second_look" in f for f in looked):
            findings = [{k: v for k, v in f.items() if k not in ("score", "threshold", "route", "audit", "reasons", "label_only", "settled_by", "score_why")} for f in looked]
            routed = route(findings, thresholds or {})

    # 10 review ------------------------------------------------------------------------
    simulated = decisions is None
    decisions = feedback.simulated_reviewer(routed, codebook) if simulated else decisions
    history = feedback.record_decisions(routed, decisions, review["held_out_share"])

    # 11 learning ----------------------------------------------------------------------
    learning = None
    if layers["learning"]:
        thresholds = feedback.calibrate_thresholds(history, review["target_precision"], review["auto_accept_threshold"], min_reviewed=3)
        rerouted = route(findings, thresholds)
        learning = {
            "examples": feedback.example_bank(history),
            "thresholds": thresholds,
            "metrics": feedback.metrics(history),
            "review_before": sum(r["route"] == "review" for r in routed),
            "review_after": sum(r["route"] == "review" for r in rerouted),
        }

    # 12 codebook ----------------------------------------------------------------------
    candidates, next_codebook, recode = [], None, None
    if layers["codebook_loop"]:
        tell("Looking for subjects the codebook misses")
        candidates = codebook_loop.propose(uncovered, gateway, codebook)
        new = [c for c in candidates if c.get("kind", "new") == "new"]
        if new:
            top = max(new, key=lambda c: c["support"])
            cues = [w for w in top["name"].lower().split() if w not in ("access", "and")][:1]
            next_codebook = codebook_loop.approve(codebook, top, cues)
            all_kept = sum(p["decision"] == "KEEP" for d in documents.values() if d["doc_type"] != "990" for p in d["pages"])
            affected = {d["doc_type"]: codebook_loop.affected_pages(d["pages"], cues) for d in documents.values() if d["doc_type"] != "990"}
            recode = {"candidate": top["name"], "cues": cues, "pages": affected,
                      "pages_to_recode": sum(len(v) for v in affected.values()), "pages_kept": all_kept}

    # 13 linkage -----------------------------------------------------------------------
    threads = linkage.build_threads(facts.get("CHNA", {}).get("needs", []),
                                    facts.get("IS", {}).get("strategies", []),
                                    gaps.with_reason_types(facts.get("IS", {}).get("not_addressed", [])))
    if features["verify_gaps"]:                       # 13b: a gap is searched for before it is reported
        threads = gaps.verify_gaps(threads, documents.get("IS"), gateway, progress=lambda done, total: tell("Checking needs with no plan", done, total), codebook=codebook)
    # What the hospital says it did since its last assessment. In a file that holds both documents this evaluation can
    # sit after the strategy heading, so it is taken from both parts.
    later = []
    if combined == "split":                          # the strategy part, read once more as a needs assessment, only for the actions it reports
        tell("Reading the strategy part for actions since the last assessment")
        later = coding.extract_facts(documents["IS"], gateway, as_type="CHNA").get("prior_actions", [])
    done_before = gaps.prior_actions(facts.get("CHNA", {}).get("prior_actions", []) + later,
                                     documents.get("CHNA", {}).get("pages", []) or documents.get("IS", {}).get("pages", []),
                                     facts.get("CHNA", {}).get("needs", []))

    # 14 store -------------------------------------------------------------------------
    return {
        "hospital": hospital,
        "synthetic": bool(hospital.get("synthetic")),
        "documents": [{"file": d["file"], "doc_type": d["doc_type"], "anatomy": d["anatomy"],
                       "pages": [{"no": p["no"], "decision": p["decision"], "reason": p["reason"],
                                  "words": len(p["text"].split()), "text": p["text"], **({"part": p["part"]} if p.get("part") else {}),
                                  **({"gated": True} if p.get("gated") else {})} for p in d["pages"]]}
                      for d in documents.values()],
        "registry": {"issues": registry["issues"], "duplicates": len(registry["duplicates"])},
        # Findings the model rated below the minimum it was told to report. Left out; counted here.
        "dropped_low_confidence": len(dropped),
        # Pages the cheap first reading found nothing to classify on, and findings the first model withdrew when argued with.
        "gated_pages": gated,
        "withdrawn": [{k: f.get(k) for k in ("doc_type", "page", "domain", "mechanism", "quote", "argued")} for f in withdrawn],
        # Every passage the AI read and turned down, with its quote on the page. A random share goes to the blind check.
        "ai_rejected": [{**{k: f.get(k) for k in ("doc_type", "page", "found_page", "domain", "mechanism", "quote", "check", "confidence", "model")},
                         "why": f.get("why", "withdrawn"), "key": feedback.finding_key(f)}
                        for f in [*withdrawn, *turned_down] if f.get("check", "exact") != "not_found"],
        # Needs the community voiced that the hospital did not adopt, whatever the setting does with them.
        "community_voiced": [{k: f.get(k) for k in ("doc_type", "page", "domain", "quote", "check")} for f in community if f.get("check") != "not_found"],
        "prior_actions": done_before,
        "findings": history,
        # The findings as the model and the checks left them, before any person decided. Decisions are
        # re-applied to these, so a correction can be undone.
        "findings_before_review": [{**{k: v for k, v in f.items() if k not in ("final", "reviewed", "decision", "reviewer", "review_note", "held_out")},
                                    "key": feedback.finding_key(f)} for f in routed],
        "combined_file": combined,
        "named_in_documents": facts.get("CHNA", {}).get("hospital") or facts.get("IS", {}).get("hospital") or {},
        "uncovered": uncovered,
        "threads": threads,
        "thread_summary": linkage.summary(threads),
        "schedule_h": line7,
        "checklist": {"chna": compliance.chna_checklist(facts.get("CHNA", {}).get("elements", {})),
                      "is": compliance.is_checklist(threads)},
        "learning": learning,
        "codes_applied": outputs.codes_applied(history, codebook),
        "gaps_observed": outputs.gaps_observed(candidates),
        # The instructions the model would be given on the next run: definitions plus reviewed examples.
        "prompt": {"system": coding.build_system(codebook, learning and learning["examples"], review["quote_word_limit"], features["community_needs"]),
                   "quote_word_limit": review["quote_word_limit"]},
        "codebook": {"version": codebook["version"], "candidates": candidates,
                     "next_version": next_codebook and next_codebook["version"], "recode": recode},
        "ledger": gateway.summary(),
        "manifest": {
            "pipeline_version": __version__, "codebook_version": codebook["version"], "mode": settings["mode"],
            "layers": copy.deepcopy(layers), "routing": copy.deepcopy(settings["routing"]), "features": dict(features),
            "reviewer": "simulated (mock run)" if simulated else ("human" if decisions else "none yet"),
            "run_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ"),
        },
    }


def load_sample(folder: Path) -> list[dict]:
    return [{"name": p.name, "raw": p.read_text(encoding="utf-8")} for p in sorted(folder.glob("*.txt"))]


RIVERBEND = {"id": "9_901", "name": "Riverbend Community Hospital", "city": "Alder", "state": "MI",
             "stratum": "Rural, under 25 beds", "beds": 25, "synthetic": True}
