"""The report: for one hospital, or for all of them (optionally one state or setting), built from the stored results.

Every number comes from the accepted passages and the checks on them. The narrative is written by the AI from these
numbers only, and is kept with the date it was written, so the report can be read, printed or exported without asking
again. The structure follows the sample AHA report (a cover with key findings, an executive summary, numbered sections,
limitations, discussion and appendices), adapted to what the documents can show.
"""
from __future__ import annotations

import json
import statistics
import time
from collections import Counter, defaultdict

from . import config, features, insights, jobs

STATUS_TEXT = {"connected": "Named, planned and resourced", "no_resources": "Planned, no resources stated",
               "not_addressed_reason": "Not addressed, reason given", "not_addressed_no_reason": "Not addressed, no reason given",
               "no_strategy": "No plan found"}
DOC_TEXT = {"CHNA": "Community health needs assessment", "IS": "Implementation strategy", "990": "Form 990, Schedule H"}


def scope_of(db, hospital_id: str = "", state: str = "", setting: str = "") -> tuple[set[str], dict]:
    """The hospitals a report covers, and how to describe them."""
    run = {r["hospital_id"] for r in db.all("SELECT hospital_id FROM records WHERE kind = 'main'")}
    meta = {h["id"]: h for h in db.all("SELECT * FROM hospitals")}
    if hospital_id:
        return ({hospital_id} & run), {"kind": "hospital", "hospital_id": hospital_id, "title": meta.get(hospital_id, {}).get("name", hospital_id)}
    only = {h for h in run if (not state or meta.get(h, {}).get("state") == state) and (not setting or meta.get(h, {}).get("setting") == setting)}
    where = " ".join(x for x in (setting.lower() if setting else "", f"hospitals in {state}" if state else "") if x) or "all hospitals run so far"
    return only, {"kind": "all", "state": state, "setting": setting, "title": f"Community benefit across {len(only)} hospitals ({where})"}


def key_of(hospital_id: str = "", state: str = "", setting: str = "") -> str:
    return f"report:{hospital_id or 'all'}:{state}:{setting}"


def build(db, hospital_id: str = "", state: str = "", setting: str = "") -> dict:
    only, scope = scope_of(db, hospital_id, state, setting)
    book = db.codebook()
    dn, mn = features.names(book)
    recs = [jobs.schedule_h_again(db, r["hospital"]["id"], r) for r in features.records(db, only)]     # Parts II and III, read once if missing
    meta = {h["id"]: h for h in db.all("SELECT * FROM hospitals")}
    if not recs:
        return {"scope": scope, "empty": True}
    across = features.across(db, only)
    measures = insights.measures(db, only)
    n = len(recs)

    # the sample: hospitals, settings, documents
    docs = Counter(d["doc_type"] for r in recs for d in r["documents"])
    pages = sum(len(d["pages"]) for r in recs for d in r["documents"])
    read = sum(1 for r in recs for d in r["documents"] for p in d["pages"] if p["decision"] == "KEEP")
    sample = {"hospitals": n, "states": dict(Counter(meta.get(r["hospital"]["id"], {}).get("state") or "Not recorded" for r in recs)),
              "settings": dict(Counter(meta.get(r["hospital"]["id"], {}).get("setting") or "Not recorded" for r in recs)),
              "documents": {DOC_TEXT[k]: docs.get(k, 0) for k in ("CHNA", "IS", "990")}, "pages": pages, "pages_read": read,
              "list": [{"id": r["hospital"]["id"], "name": meta.get(r["hospital"]["id"], {}).get("name", r["hospital"]["name"]),
                        "state": meta.get(r["hospital"]["id"], {}).get("state", ""), "setting": meta.get(r["hospital"]["id"], {}).get("setting", ""),
                        "documents": sorted(d["doc_type"] for d in r["documents"])} for r in recs]}

    # headline table: each domain, named as a need and planned for
    domains = sorted(({"name": d["name"], "named": d["named"], "planned": d["planned"], "gap": d["gap"], "mechanisms": d["mechanisms"],
                       "named_share": d["named_share"], "planned_share": d["planned_share"]} for d in across["domains"] if d["named"] or d["planned"]),
                     key=lambda d: -(d["named"] + d["planned"]))
    status = {STATUS_TEXT.get(k, k): v for k, v in across["thread_status"].items()}
    # Lists and their counts, made here, so the text never has to count anything itself.
    named_not_planned = [d["name"] for d in domains if d["named"] and not d["planned"]]
    planned_not_named = [d["name"] for d in domains if d["planned"] and not d["named"]]
    needs = sum(across["thread_status"].values())

    # activity types and partners, from accepted passages that say what the hospital does
    kept = [f for r in recs for f in r["findings"] if f["final"] == "accepted" and not f.get("voiced")]
    acts = {a["id"]: a["name"] for a in book.get("activities", [])}
    activities = Counter(acts.get(f.get("activity"), "") for f in kept if f.get("activity") and f.get("activity") != "none")
    activities.pop("", None)
    mechanisms = Counter(mn.get(f["mechanism"], f["mechanism"]) for f in kept if f["mechanism"] != "priority")

    # Schedule H, Part I, line 7: each category across the hospitals that filed one
    lines = defaultdict(list)
    for r in recs:
        for x in (r.get("schedule_h") or {}).get("rows", []):
            if not x.get("blank") and isinstance(x.get("net_expense"), (int, float)):
                lines[(x["line"], x["label"])].append(x["net_expense"])
    spending = [{"line": l, "category": label, "hospitals": len(v), "total": round(sum(v)), "median": round(statistics.median(v))}
                for (l, label), v in sorted(lines.items())]
    # Part II (community building) and Part III (bad debt, Medicare), where the reader found them
    building, other = defaultdict(list), defaultdict(list)
    for r in recs:
        sh = r.get("schedule_h") or {}
        for x in (sh.get("part2") or {}).get("rows", []):
            if not x.get("blank") and isinstance(x.get("net_expense"), (int, float)) and x["line"] != "10":
                building[x["label"]].append(x["net_expense"])
        for x in (sh.get("part3") or {}).get("lines", []):
            other[x["label"]].append(x["amount"])
    community_building = [{"category": k, "hospitals": len(v), "total": round(sum(v))} for k, v in building.items() if any(v)]
    full = defaultdict(lambda: {"filings": 0, "total": 0.0, "offset": 0.0, "net": 0.0, "shares": []})
    for r in recs:
        for x in (r.get("schedule_h") or {}).get("rows", []):
            if x.get("blank"):
                continue
            row = full[(x["line"], x["label"])]
            row["filings"] += 1
            row["total"] += x.get("total_expense") or 0
            row["offset"] += x.get("offsetting_revenue") or 0
            row["net"] += x.get("net_expense") or 0
            if isinstance(x.get("percent"), (int, float)):
                row["shares"].append(x["percent"])
    line7 = [{"line": l, "label": label, "filings": v["filings"], "total": round(v["total"]), "offset": round(v["offset"]), "net": round(v["net"]),
              "share_median": round(statistics.median(v["shares"]), 2) if v["shares"] else None} for (l, label), v in sorted(full.items())]
    meta_names = {h: (meta.get(h) or {}).get("name", h) for h in only}
    examples = {}
    for r in recs:
        for f in r["findings"]:
            if f["final"] == "accepted" and not f.get("voiced") and len(examples.setdefault(dn.get(f["domain"], f["domain"]), [])) < 2 and len(f["quote"]) > 40:
                examples[dn.get(f["domain"], f["domain"])].append({"quote": f["quote"], "hospital": meta_names.get(r["hospital"]["id"], r["hospital"]["name"]),
                                                                    "document": DOC_TEXT.get(f["doc_type"], f["doc_type"]), "page": f.get("found_page") or f.get("page"),
                                                                    "mechanism": mn.get(f["mechanism"], f["mechanism"])})
    bad_debt_medicare = [{"item": k, "hospitals": len(v), "total": round(sum(v)), "median": round(statistics.median(v))} for k, v in other.items()]

    # how reliable: what the checks and the people found
    found = [f for r in recs for f in r["findings"]]
    blind = insights.blind_check(db)
    agree = features.reviewer_agreement(db)
    reliability = {"passages": len(found), "automatic": sum(f["route"] == "accept" for f in found), "to_a_person": sum(f["route"] == "review" for f in found),
                   "reviewed": sum(1 for f in found if f.get("reviewed")), "waiting": sum(f["final"] == "pending" for f in found),
                   "quote_not_found": sum(f.get("check") == "not_found" for f in found), "accepted": len(kept),
                   "blind": {"accepted": blind["accepted"], "rejected": blind["rejected"]},
                   "agreement": {"both": agree["both"], "agree_share": agree["agree_share"], "kappa": agree["kappa"]}}

    # what the documents could not show
    missing = [{"hospital": s["name"], "missing": [DOC_TEXT[k] for k in ("CHNA", "IS", "990") if k not in s["documents"]]} for s in sample["list"]]
    limits = {"missing": [m for m in missing if m["missing"]], "scanned_pages": sum(1 for r in recs for d in r["documents"] for p in d["pages"] if (d.get("page_info") or {}).get(str(p["no"]), {}).get("ocr")),
              "waiting": reliability["waiting"], "hospitals": n}

    out = {"scope": scope, "made": time.time(), "sample": sample, "domains": domains, "status": status, "needs": needs,
           "counts": {"domains_found": len(domains), "domains_named": sum(1 for d in domains if d["named"]), "domains_planned": sum(1 for d in domains if d["planned"]),
                      "named_not_planned": {"count": len(named_not_planned), "domains": named_not_planned},
                      "planned_not_named": {"count": len(planned_not_named), "domains": planned_not_named}},
           "connected": across["thread_status"].get("connected", 0), "mechanisms": dict(mechanisms.most_common()), "activities": dict(activities.most_common()),
           "declined": measures["declined"], "prior": {k: measures["prior"][k] for k in ("reporting", "actions", "measured")},
           "voiced": measures["voiced"], "gaps": measures["gaps"], "spending": spending,
           "community_building": community_building, "bad_debt_medicare": bad_debt_medicare, "line7": line7, "examples": examples, "reliability": reliability, "limits": limits,
           "codebook": {"version": book["version"], "domains": [{"name": d["name"], "definition": d["definition"]} for d in book["domains"]],
                        "mechanisms": [{"name": m["name"], "definition": m["definition"]} for m in book["mechanisms"]]}}
    if scope["kind"] == "hospital":
        out["hospital"] = one_hospital(recs[0], meta.get(recs[0]["hospital"]["id"], {}), dn, mn, db)
    return out


def one_hospital(r: dict, h: dict, dn: dict, mn: dict, db) -> dict:
    """What a one-hospital report adds: each need followed to its plan, with the words and pages, and how it compares."""
    threads = [{"rank": t["rank"], "need": t["label"], "status": STATUS_TEXT.get(t["status"], t["status"]),
                "named": {"page": (t.get("named") or {}).get("page"), "quote": (t.get("named") or {}).get("quote", "")},
                "planned": {"page": t["planned"].get("page"), "actions": t["planned"].get("actions", [])[:3], "partners": t["planned"].get("partners", [])} if t.get("planned") else None,
                "resourced": {"page": t["resourced"].get("page"), "amount": t["resourced"].get("amount", ""), "quote": t["resourced"].get("quote", "")} if t.get("resourced") else None,
                "declined": (t.get("declined") or {}).get("reason", "") if isinstance(t.get("declined"), dict) else (t.get("declined") or "")} for t in r["threads"]]
    passages = [{"document": f["doc_type"], "page": f.get("found_page") or f.get("page"), "domain": dn.get(f["domain"], f["domain"]),
                 "mechanism": mn.get(f["mechanism"], f["mechanism"]), "quote": f["quote"], "checked_by": "a person" if f.get("reviewed") else "the checks"}
                for f in r["findings"] if f["final"] == "accepted"]
    mine = {p["domain"] for p in passages}
    acts = {a["id"]: a["name"] for a in (db.codebook().get("activities") or [])}
    codes = [{"document": DOC_TEXT.get(c["doc_type"], c["doc_type"]), "domain": dn.get(c["domain"], c["domain"]), "mechanism": mn.get(c["mechanism"], c["mechanism"]),
              "location": c.get("location", ""), "confidence": c.get("confidence", ""), "passages": c.get("findings", 1),
              "activities": ", ".join(acts.get(a, a) for a in c.get("activities") or []), "evidence": (c.get("evidence") or [""])[0]} for c in r.get("codes_applied", [])]
    by_domain = defaultdict(lambda: {"CHNA": 0, "IS": 0, "mechanisms": set()})
    for f in r["findings"]:
        if f["final"] == "accepted" and not f.get("voiced"):
            d = by_domain[dn.get(f["domain"], f["domain"])]
            d[f["doc_type"]] = d.get(f["doc_type"], 0) + 1
            if f["mechanism"] != "priority":
                d["mechanisms"].add(mn.get(f["mechanism"], f["mechanism"]))
    domain_table = sorted(({"domain": k, "chna": v["CHNA"], "is": v["IS"], "mechanisms": ", ".join(sorted(v["mechanisms"]))} for k, v in by_domain.items()),
                          key=lambda x: -(x["chna"] + x["is"]))
    partners = sorted({p for t in r["threads"] for p in ((t.get("planned") or {}).get("partners") or [])})
    docs = [{"document": DOC_TEXT.get(d["doc_type"], d["doc_type"]), "pages": len(d["pages"]), "read": sum(p["decision"] == "KEEP" for p in d["pages"])} for d in r["documents"]]
    sh = r.get("schedule_h") or {}
    everyone = features.across(db)
    compare = [{"domain": d["name"], "here": d["name"] in mine, "share_of_hospitals": round((d["named"] + d["planned"]) / 2 / max(1, len(everyone["hospitals"])), 3)}
               for d in everyone["domains"] if d["named"] or d["planned"]]
    return {"name": h.get("name", r["hospital"]["name"]), "state": h.get("state", ""), "setting": h.get("setting", ""), "beds": h.get("beds", 0),
            "threads": threads, "prior_actions": [{"action": a.get("action", ""), "page": a.get("page"), "measured": bool(a.get("measured"))} for a in r.get("prior_actions", [])][:25],
            "voiced": [{"domain": dn.get(v["domain"], v["domain"]), "quote": v["quote"], "page": v.get("page")} for v in r.get("community_voiced", [])],
            "schedule_h": [x for x in (r.get("schedule_h") or {}).get("rows", []) if not x.get("blank")], "passages": passages, "compare": compare,
            "codes": codes, "domain_table": domain_table, "partners": partners, "documents": docs,
            "schedule_h_reconciles": bool(sh.get("reconciles")), "part2": [x for x in (sh.get("part2") or {}).get("rows", []) if not x.get("blank")],
            "part3": (sh.get("part3") or {}).get("lines", [])}


# ---------------------------------------------------------------------------------------------------
# The narrative, written by the AI from the numbers above and nothing else
# ---------------------------------------------------------------------------------------------------
SECTIONS = ("introduction", "needs", "plans", "actions", "spending", "variation", "reliability", "limitations", "discussion")
SYSTEM = ("You write the text of a research report for the American Hospital Association about what nonprofit hospitals say in their "
          "community health needs assessments, implementation strategies and Form 990 Schedule H. You are given the report's data as JSON. "
          "Write only from that data: every number you state must be in it, and say plainly when the data is too small to generalise. "
          "Counts and lists are given ready-made in the data (for example counts.named_not_planned): use them exactly as given and never "
          "count or list items yourself. "
          "Do not name a source that is not in the data, and do not invent hospitals, programmes or figures. Plain, formal English, short "
          "sentences, no bullet points inside paragraphs. key_findings: five sentences, each with a number from the data. executive_summary: "
          "one paragraph of 120 to 180 words. Each section: one or two paragraphs. A section with no data says so in one sentence.")
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["key_findings", "executive_summary", "sections"],
          "properties": {"key_findings": {"type": "array", "items": {"type": "string"}}, "executive_summary": {"type": "string"},
                         "sections": {"type": "object", "additionalProperties": False, "required": list(SECTIONS),
                                      "properties": {s: {"type": "string"} for s in SECTIONS}}}}


def compact(data: dict) -> dict:
    """The data the AI is given: the report without the long lists it does not need to write the text."""
    out = {k: v for k, v in data.items() if k not in ("codebook", "made", "examples")}
    out["sample"] = {k: v for k, v in data["sample"].items() if k != "list"}
    out["codebook_version"] = data["codebook"]["version"]
    if "hospital" in data:
        h = data["hospital"]
        out["hospital"] = {**{k: h[k] for k in ("name", "state", "setting", "beds", "threads", "voiced", "schedule_h", "compare", "domain_table", "partners", "documents", "part2", "part3")},
                           "prior_actions": h["prior_actions"][:10], "passages": len(h["passages"])}
    return out


def write(db, hospital_id: str = "", state: str = "", setting: str = "", user: dict | None = None) -> dict:
    data = build(db, hospital_id, state, setting)
    if data.get("empty"):
        return {"error": "No hospital in this report has been run yet."}
    gateway, _, spent = features._gateway(db)
    text = gateway.call("report", SYSTEM, "REPORT DATA\n" + json.dumps(compact(data), ensure_ascii=False), SCHEMA,
                        meta={"data": compact(data)}).data
    saved = {**text, "at": time.time(), "usd": round(sum(spent), 4), "by": (user or {}).get("name", ""), "model": "stand-in" if config.MOCK else "claude"}
    db.set_setting(key_of(hospital_id, state, setting), saved)
    db.log(user, "report written", hospital_id or "", state=state, setting=setting, usd=saved["usd"])
    return saved


def stored(db, hospital_id: str = "", state: str = "", setting: str = "") -> dict | None:
    return db.setting(key_of(hospital_id, state, setting))
