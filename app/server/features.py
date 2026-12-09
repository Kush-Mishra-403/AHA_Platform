"""Everything built on top of the stored runs: codebook tools, agreement, results across hospitals, search,
exports, questions, costs and model comparison. Functions here read the database; only four of them call a
model (suggest_wording, try_definition, ask, and the runs they queue), and each says so."""
from __future__ import annotations

import csv
import io
import json
import re
import time
from collections import Counter, defaultdict

from . import config
from commonthread.ledger import Gateway
from commonthread.stages import coding, codebook_loop, outputs


def records(db, only: set[str] | None = None) -> list[dict]:
    """The stored result of every hospital run, or of the hospitals in `only`."""
    out = [json.loads(r["record"]) for r in db.all("SELECT record FROM records WHERE kind = 'main' ORDER BY hospital_id")]
    return [r for r in out if only is None or r["hospital"]["id"] in only]


def names(codebook: dict) -> tuple[dict, dict]:
    return ({d["id"]: d["name"] for d in codebook["domains"]},
            {**{m["id"]: m["name"] for m in codebook["mechanisms"]}, outputs.VOICED: outputs.VOICED_NAME})


def activity_names(codebook: dict) -> dict:
    return {a["id"]: a["name"] for a in codebook.get("activities", [])}


def _gateway(db):
    settings, cost_model = config.pipeline_config(db)
    gateway = Gateway(settings, cost_model)
    spent = []

    def spend(usd, task):
        spent.append(usd)
        db.run("INSERT INTO spend (at, run_id, hospital_id, task, model, usd) VALUES (?, NULL, '', ?, ?, ?)",
               time.time(), task, config.billed_as(settings, task), usd)
    gateway.on_spend = spend
    return gateway, settings, spent


# ---------------------------------------------------------------------------------------------------
# L. Versions of the codebook, and what changed between two of them
# ---------------------------------------------------------------------------------------------------
FIELDS = ("name", "definition", "include", "exclude")


def diff(a: dict, b: dict) -> dict:
    """What changed from codebook a to codebook b."""
    da, dbb = {d["id"]: d for d in a["domains"]}, {d["id"]: d for d in b["domains"]}
    changed = []
    for i in da.keys() & dbb.keys():
        fields = [{"field": f, "before": da[i].get(f, ""), "after": dbb[i].get(f, "")} for f in FIELDS if da[i].get(f, "") != dbb[i].get(f, "")]
        if fields:
            changed.append({"id": i, "name": dbb[i]["name"], "fields": fields})
    ma, mb = {m["id"]: m for m in a["mechanisms"]}, {m["id"]: m for m in b["mechanisms"]}
    mech = [{"id": i, "name": mb[i]["name"], "fields": [{"field": f, "before": ma[i].get(f, ""), "after": mb[i].get(f, "")}
                                                         for f in ("name", "definition", "evidence", "not") if ma[i].get(f, "") != mb[i].get(f, "")]}
            for i in ma.keys() & mb.keys()]
    return {"from": a["version"], "to": b["version"],
            "added": [{"id": i, "name": dbb[i]["name"]} for i in dbb.keys() - da.keys()],
            "removed": [{"id": i, "name": da[i]["name"]} for i in da.keys() - dbb.keys()],
            "changed": sorted(changed, key=lambda c: c["name"]), "mechanisms": [m for m in mech if m["fields"]]}


def baseline(db) -> dict:
    """The codebook the team started from: version 1, or the latest version that replaced the list as a whole
    (more than eight codes added, changed or removed at once). Changes are counted from it."""
    rows = [r["version"] for r in db.all("SELECT version FROM codebook_versions ORDER BY version")]
    base = db.codebook(rows[0])
    for v in rows[1:]:
        book = db.codebook(v)
        change = diff(db.codebook(v - 1), book)
        if len(change["added"]) + len(change["changed"]) + len(change["removed"]) > 8:
            base = book
    return base


def versions(db) -> list[dict]:
    rows = db.all("SELECT v.version, v.note, v.at, u.name AS by FROM codebook_versions v LEFT JOIN users u ON u.id = v.by ORDER BY v.version DESC")
    coded = Counter(r["codebook_version"] for r in db.all("SELECT codebook_version FROM records WHERE kind = 'main'"))
    books = {r["version"]: db.codebook(r["version"]) for r in rows}
    for r in rows:
        r["hospitals"] = coded.get(r["version"], 0)
        r["domains"] = len(books[r["version"]]["domains"])
        before = books.get(r["version"] - 1)
        r["changes"] = diff(before, books[r["version"]]) if before else None
    return rows


# ---------------------------------------------------------------------------------------------------
# C. What a codebook change touches, and what re-coding it would cost
# ---------------------------------------------------------------------------------------------------
def _cues(domain: dict) -> list[str]:
    words = [c.lower() for c in domain.get("cues", [])]
    if not words:                                  # a domain written by hand has no keyword list yet: use its name
        words = [w for w in re.findall(r"[a-z]{4,}", domain["name"].lower()) if w not in ("access", "care", "health", "services", "assistance")]
    return words


def impact(db) -> dict:
    """For each hospital coded under an older codebook: the pages the newer definitions touch, and the cost."""
    current = db.codebook()
    per_page = db.one("SELECT SUM(usd) AS usd FROM spend WHERE task = 'coding'")["usd"] or 0.0
    pages_paid = sum(sum(1 for d in r["documents"] if d["doc_type"] != "990" for p in d["pages"] if p["decision"] == "KEEP") for r in records(db)) or 1
    rate = per_page / pages_paid if per_page else 0.006
    out = []
    for r in records(db):
        old = db.codebook(r["manifest"]["codebook_version"])
        if not old or old["version"] == current["version"]:
            continue
        change = diff(old, current)
        touched = [d for d in current["domains"] if d["id"] in {c["id"] for c in change["changed"]} | {c["id"] for c in change["added"]}]
        cues = sorted({c for d in touched for c in _cues(d)})
        pages = {d["doc_type"]: codebook_loop.affected_pages(d["pages"], cues) for d in r["documents"] if d["doc_type"] != "990"}
        count = sum(len(v) for v in pages.values())
        out.append({"hospital_id": r["hospital"]["id"], "hospital": r["hospital"]["name"], "coded_under": old["version"],
                    "domains": [d["name"] for d in touched], "pages": pages, "page_count": count,
                    "all_pages": sum(1 for d in r["documents"] if d["doc_type"] != "990" for p in d["pages"] if p["decision"] == "KEEP"),
                    "estimate_usd": round(count * rate + 0.03, 2)})
    return {"current": current["version"], "per_page_usd": round(rate, 4), "hospitals": out}


# ---------------------------------------------------------------------------------------------------
# A. A sharper definition, drafted from what reviewers rejected.  (One model call.)
# ---------------------------------------------------------------------------------------------------
WORDING_SYSTEM = """You help a research team keep a codebook for coding U.S. nonprofit hospitals' community benefit documents.
Reviewers have decided passages that a model coded to one domain. Some were accepted, some rejected, some moved to
another domain. Find the one mistake the rejected and moved passages have most in common, and write one sentence
that would have prevented it. Return JSON only.

- field: "exclude" if the sentence says what does not count (the usual case), "include" if it says what does count,
  "definition" only if the definition itself is wrong.
- draft: one plain sentence, in the style of the existing rule, that a person and a model would apply the same way.
  It must not contradict the accepted passages.
- reason: one sentence saying what the rejected passages share. Do not put ids in it.
- based_on: the ids of the passages the sentence comes from. Use only ids you were given.
If the rejected passages share nothing, or the current wording already covers them, return an empty draft."""
WORDING_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["field", "draft", "reason", "based_on"],
                  "properties": {"field": {"type": "string", "enum": ["exclude", "include", "definition"]}, "draft": {"type": "string"},
                                 "reason": {"type": "string"}, "based_on": {"type": "array", "items": {"type": "string"}}}}


def decided_in(db, domain_id: str) -> list[dict]:
    """Reviewed passages that the model coded to this domain, from every hospital."""
    out = []
    for r in records(db):
        before = {f["key"] if "key" in f else None: f for f in r["findings_before_review"]}
        for f in r["findings"]:
            if not f.get("reviewed"):
                continue
            was = before.get(f.get("key")) or f
            if was["domain"] == domain_id:
                out.append({"id": f"{r['hospital']['id']}:{f['key']}", "quote": f["quote"], "decision": f["decision"],
                            "moved_to": f["domain"] if f["domain"] != domain_id else "", "note": f.get("review_note", ""),
                            "hospital": r["hospital"]["name"], "doc_type": f["doc_type"], "page": f.get("page")})
    return out


DISAGREE_SYSTEM = WORDING_SYSTEM.replace(
    "Reviewers have decided passages that a model coded to one domain. Some were accepted, some rejected, some moved to\nanother domain. Find the one mistake the rejected and moved passages have most in common",
    "Two models read passages coded to one domain. On some the second model agreed with the first, and on some it\ndid not, which usually means the definition can be read two ways. Find the one doubt the disputed passages have most in common"
).replace("It must not contradict the accepted passages.", "It must settle the doubt one way, and not contradict the passages both models agreed on.")


def suggest_wording(db, domain_id: str, user: dict | None, origin: str = "review") -> dict:
    """origin "review": from what reviewers rejected. origin "disagreement": from the passages two models disagreed on."""
    codebook = db.codebook()
    domain = next(d for d in codebook["domains"] if d["id"] == domain_id)
    head = [f"Domain: {domain['name']}", f"Definition: {domain['definition']}", f"Counts: {domain.get('include', '')}",
            f"Does not count: {domain.get('exclude', '')}", ""]
    if origin == "disagreement":
        from . import insights
        wrong, agreed = insights.disagreements(db, domain_id)
        if len(wrong) < 2:
            return {"error": "Fewer than two passages in this domain were disputed by the second model. A suggestion needs at least two."}
        decided = wrong + agreed
        lines = head + ["Passages, and whether the second model agreed with the code:"]
        lines += [f"[{d['id']}] DISPUTED: \"{d['quote']}\"" + (f" (second model: {d['reason']})" if d["reason"] else "") for d in wrong[:40]]
        lines += [f"[{d['id']}] BOTH AGREED: \"{d['quote']}\"" for d in agreed[:20]]
        system = DISAGREE_SYSTEM
    else:
        decided = decided_in(db, domain_id)
        wrong = [d for d in decided if d["decision"] == "reject" or d["moved_to"]]
        if len(wrong) < 2:
            return {"error": f"Only {len(wrong)} rejected or moved passage{'s' if len(wrong) != 1 else ''} in this domain so far. A suggestion needs at least two."}
        lines = head + ["Passages and what the reviewer decided:"]
        for d in decided[:60]:
            verdict = "REJECTED" if d["decision"] == "reject" else f"MOVED to {d['moved_to']}" if d["moved_to"] else "ACCEPTED"
            lines.append(f"[{d['id']}] {verdict}: \"{d['quote']}\"" + (f" (reviewer: {d['note']})" if d["note"] else ""))
        system = WORDING_SYSTEM
    gateway, _, spent = _gateway(db)
    answer = gateway.call("wording", system, "\n".join(lines), WORDING_SCHEMA, meta={"domain": domain_id, "passages": wrong}).data
    if not answer.get("draft"):
        return {"error": "The passages share no single cause that the current wording misses.", "usd": sum(spent)}
    used = [d for d in decided if d["id"] in set(answer.get("based_on", []))] or wrong[:5]
    sid = db.run("INSERT INTO suggestions (domain, field, draft, reason, based_on, by, at, origin) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                 domain_id, answer["field"], answer["draft"], answer.get("reason", ""), json.dumps(used, ensure_ascii=False),
                 user and user["id"], time.time(), origin)
    db.log(user, "wording suggested", "", domain=domain_id, suggestion=sid, origin=origin)
    return {"id": sid, "usd": round(sum(spent), 4)}


def suggestions(db, status: str = "open") -> list[dict]:
    rows = db.all("SELECT * FROM suggestions WHERE status = ? ORDER BY at DESC", status)
    for r in rows:
        r["based_on"] = json.loads(r["based_on"])
    return rows


# ---------------------------------------------------------------------------------------------------
# M. Try a definition before saving it.  (One model call per sample page.)
# ---------------------------------------------------------------------------------------------------
def trial_pages(db, draft_domain: dict, count: int) -> list[dict]:
    """The pages most likely to be touched by the draft: those that mention it, spread over the hospitals."""
    cues, pool = _cues(draft_domain), []
    for r in records(db):
        for d in r["documents"]:
            if d["doc_type"] == "990":
                continue
            for p in d["pages"]:
                if p["decision"] == "KEEP":
                    hits = sum(p["text"].lower().count(c) for c in cues)
                    if hits:
                        pool.append((hits, r["hospital"]["id"], d["doc_type"], p["no"]))
    pool.sort(reverse=True)
    seen, chosen = Counter(), []
    for hits, hospital, doc_type, no in pool:                   # at most half the sample from one hospital
        if seen[hospital] < max(1, count // 2) and len(chosen) < count:
            chosen.append({"hospital_id": hospital, "doc_type": doc_type, "page": no})
            seen[hospital] += 1
    return chosen


def try_definition(db, draft_domain: dict, count: int, user: dict | None) -> dict:
    """Classify a few pages with the draft in place of the saved definition, and show what changes for that domain."""
    current = db.codebook()
    trial = json.loads(json.dumps(current))
    trial["domains"] = [draft_domain if d["id"] == draft_domain["id"] else d for d in trial["domains"]]
    if draft_domain["id"] not in {d["id"] for d in current["domains"]}:
        trial["domains"].append(draft_domain)
    gateway, settings, spent = _gateway(db)
    system = coding.build_system(trial, None, settings["review"]["quote_word_limit"])
    schema = coding.coding_schema(trial)
    by_hospital = {r["hospital"]["id"]: r for r in records(db)}
    rows = []
    for pick in trial_pages(db, draft_domain, count):
        r = by_hospital[pick["hospital_id"]]
        page = next(p for d in r["documents"] if d["doc_type"] == pick["doc_type"] for p in d["pages"] if p["no"] == pick["page"])
        answer = gateway.call("coding", system, page["text"], schema, meta={"codebook": trial, "quote_word_limit": 40, "doc_type": pick["doc_type"]}).data
        after = [x for x in answer.get("rows", []) if x["domain"] == draft_domain["id"] and x.get("confidence", 0) >= coding.MIN_CONFIDENCE]
        before = [f for f in r["findings_before_review"] if f["doc_type"] == pick["doc_type"] and f.get("page") == pick["page"] and f["domain"] == draft_domain["id"]]
        b, a = {" ".join(f["quote"].split()) for f in before}, {" ".join(x["quote"].split()) for x in after}
        rows.append({**pick, "hospital": r["hospital"]["name"], "before": sorted(b), "after": sorted(a),
                     "gained": sorted(a - b), "lost": sorted(b - a)})
    db.log(user, "definition tried", "", domain=draft_domain["id"], pages=len(rows), usd=round(sum(spent), 4))
    return {"pages": rows, "usd": round(sum(spent), 4), "gained": sum(len(r["gained"]) for r in rows), "lost": sum(len(r["lost"]) for r in rows)}


# ---------------------------------------------------------------------------------------------------
# B. Compare with a hand-coded sheet
# ---------------------------------------------------------------------------------------------------
def _plain(s: str) -> str:
    return re.sub(r"[^a-z]+", "", (s or "").lower().replace("&", "and").replace("sud", "substanceusedisorder"))


def read_sheet(data: bytes, filename: str) -> list[dict]:
    """Rows of a hand-coded sheet, from CSV or Excel. Column names are matched loosely."""
    if filename.lower().endswith((".xlsx", ".xlsm")):
        import openpyxl
        sheet = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True).worksheets[0]
        table = [[("" if c is None else str(c)) for c in row] for row in sheet.iter_rows(values_only=True)]
    else:
        text = data.decode("utf-8-sig", errors="replace")
        table = list(csv.reader(io.StringIO(text)))
    if not table:
        return []
    head = [_plain(h) for h in table[0]]
    col = lambda *keys: next((i for i, h in enumerate(head) if any(k in h for k in keys)), None)
    c = {"doc": col("document"), "domain": col("domain", "code"), "mechanism": col("mechanism", "role"),
         "evidence": col("evidence", "quote"), "location": col("location", "page"), "confidence": col("confidence")}
    if c["domain"] is None:
        raise ValueError("The sheet needs a column named Domain (or Code).")
    rows = []
    for line in table[1:]:
        get = lambda k: (line[c[k]].strip() if c[k] is not None and c[k] < len(line) else "")
        if get("domain"):
            rows.append({k: get(k) for k in c})
    return rows


def agreement_with_sheet(db, hospital_id: str) -> dict | None:
    stored = db.one("SELECT * FROM human_codes WHERE hospital_id = ?", hospital_id)
    record = db.record(hospital_id)
    if not stored or not record:
        return None
    codebook = db.codebook()
    domain_of = {_plain(d["name"]): d["id"] for d in codebook["domains"]}
    mech_of = {}
    for m in codebook["mechanisms"]:
        for label in (m["name"], m.get("pilot_name", ""), m["id"]):
            mech_of[_plain(label)] = m["id"]
            mech_of[_plain(label).rstrip("s")] = m["id"]
    dn, mn = names(codebook)

    def docs(text):                                   # "CHIP / CHNA" means the line is in both documents
        t = text.upper()
        found = [d for d, keys in (("CHNA", ("CHNA", "ASSESSMENT")), ("IS", ("CHIP", "IS", "STRATEGY", "PLAN"))) if any(re.search(rf"\b{k}\b", t) for k in keys)]
        return found or ["CHNA", "IS"]

    def match_domain(label):
        key = _plain(label)
        return domain_of.get(key) or next((i for k, i in domain_of.items() if key and (key in k or k in key)), None)

    tool = {(l["doc_type"], l["domain"], l["mechanism"]): l for l in record["codes_applied"]}
    tool_pairs = {(d, dom) for d, dom, _ in tool}
    lines, used = [], set()
    for row in json.loads(stored["rows"]):
        dom, mech = match_domain(row["domain"]), mech_of.get(_plain(row["mechanism"])) or mech_of.get(_plain(row["mechanism"]).rstrip("s"))
        where = docs(row["doc"])
        full = next(((d, dom, mech) for d in where if (d, dom, mech) in tool), None)
        part = next(((d, dom) for d in where if (d, dom) in tool_pairs), None)
        if full:
            used.add(full)
        elif part:
            used |= {k for k in tool if k[:2] == part}
        lines.append({**row, "domain_id": dom, "mechanism_id": mech,
                      "result": "unknown domain" if not dom else "same domain and mechanism" if full else "same domain" if part else "missed",
                      "tool_location": tool[full]["location"] if full else next((tool[k]["location"] for k in tool if part and k[:2] == part), "")})
    extra = [{"doc": k[0], "domain": dn.get(k[1], k[1]), "mechanism": mn.get(k[2], k[2]), "location": v["location"], "confidence": v["confidence"]}
             for k, v in tool.items() if k not in used]
    counts = Counter(l["result"] for l in lines)
    found = counts["same domain and mechanism"] + counts["same domain"]
    return {"filename": stored["filename"], "human_lines": len(lines), "tool_lines": len(tool), "counts": dict(counts),
            "found_share": round(found / len(lines), 3) if lines else None,
            "exact_share": round(counts["same domain and mechanism"] / len(lines), 3) if lines else None,
            "lines": lines, "only_tool": extra}


# ---------------------------------------------------------------------------------------------------
# H. Agreement between the first and the second reviewer
# ---------------------------------------------------------------------------------------------------
def _kappa(pairs: list[tuple[str, str]]) -> float | None:
    if not pairs:
        return None
    n = len(pairs)
    observed = sum(a == b for a, b in pairs) / n
    first, second = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    chance = sum(first[k] * second[k] for k in set(first) | set(second)) / (n * n)
    return None if chance == 1 else round((observed - chance) / (1 - chance), 3)


def reviewer_agreement(db) -> dict:
    """Where a second reviewer classified a passage blind: how often the two people chose the same code, by domain.
    A code is a domain and a mechanism; "not a finding" is a code of its own."""
    codebook = db.codebook()
    dn, mn = names(codebook)
    say = lambda c: "Not a finding" if c == NONE else f"{dn.get(c[0], c[0])} as {mn.get(c[1], c[1])}"
    pairs, by_domain, differ = [], defaultdict(list), []
    for r in records(db):
        hid = r["hospital"]["id"]
        second = db.decisions(hid, 2)
        if not second:
            continue
        before = {f["key"]: f for f in r["findings_before_review"]}
        after = {f["key"]: f for f in r["findings"] if f.get("key")}
        for key, d in second.items():
            first = first_code(db, hid, key, after, r)
            if first is None:
                continue
            f = before.get(key) or next((x for x in r.get("ai_rejected", []) if x.get("key") == key), {})
            mine = NONE if d["decision"] == "reject" else (d.get("domain") or f.get("domain"), d.get("mechanism") or f.get("mechanism"))
            pair = ("|".join(first) if first != NONE else "none", "|".join(mine) if mine != NONE else "none")
            pairs.append(pair)
            by_domain[(first if first != NONE else (f.get("domain"), ""))[0]].append(pair)
            if pair[0] != pair[1]:
                differ.append({"hospital_id": hid, "hospital": r["hospital"]["name"], "key": key, "quote": f.get("quote", ""),
                               "domain": dn.get(f.get("domain"), f.get("domain") or ""), "first_code": say(first), "second_code": say(mine)})
    chosen = db.one("SELECT COUNT(*) AS n FROM second_review")["n"]
    return {"both": len(pairs), "agree_share": round(sum(a == b for a, b in pairs) / len(pairs), 3) if pairs else None, "kappa": _kappa(pairs),
            "by_domain": [{"domain": dn.get(d, d), "both": len(p), "agree": sum(a == b for a, b in p), "kappa": _kappa(p)}
                          for d, p in sorted(by_domain.items(), key=lambda x: -len(x[1]))],
            "differences": differ, "chosen": chosen, "waiting": max(0, chosen - len(pairs))}


NONE = ("", "")


def first_code(db, hospital_id: str, key: str, after: dict, record: dict):
    """The code the first reviewer left on a passage: the domain and mechanism it ended with, or NONE when they said it is
    not a finding. None when no first reviewer decided it."""
    blind = db.one("SELECT domain, mechanism FROM blind WHERE hospital_id = ? AND finding_key = ? AND source = 'rejected'", hospital_id, key)
    if blind:
        return (blind["domain"], blind["mechanism"]) if blind["domain"] else NONE
    f = after.get(key)
    if not f or not f.get("reviewed"):
        return None
    return NONE if f["final"] == "rejected" else (f["domain"], f["mechanism"])


# ---------------------------------------------------------------------------------------------------
# D, U, S. Across hospitals, from the stored runs
# ---------------------------------------------------------------------------------------------------
def across(db, only: set[str] | None = None) -> dict:
    codebook = db.codebook()
    dn, mn = names(codebook)
    meta = {h["id"]: h for h in db.all("SELECT * FROM hospitals")}
    hospitals, cells = [], {}
    for r in records(db, only):
        hid = r["hospital"]["id"]
        kept = [f for f in r["findings"] if f["final"] == "accepted" and not f.get("voiced")]      # a need only the community voiced is counted apart
        f_all = r["findings"]
        h = meta.get(hid, {})
        hospitals.append({"id": hid, "name": h.get("name", r["hospital"]["name"]), "state": h.get("state", ""), "setting": h.get("setting", ""),
                          "beds": h.get("beds", 0), "needs": len(r["threads"]), "connected": sum(t["status"] == "connected" for t in r["threads"]),
                          "findings": len(f_all), "accepted": len(kept), "waiting": sum(f["final"] == "pending" for f in f_all),
                          "automatic": sum(f["route"] == "accept" for f in f_all), "statuses": dict(Counter(t["status"] for t in r["threads"])),
                          "codebook_version": r["manifest"]["codebook_version"]})
        for d in codebook["domains"]:
            mine = [f for f in kept if f["domain"] == d["id"]]
            if mine:
                acting = [f for f in mine if f["mechanism"] != "priority"]
                cells[f"{hid}|{d['id']}"] = {
                    "named": any(f["doc_type"] == "CHNA" for f in mine), "planned": any(f["doc_type"] == "IS" for f in mine),
                    "acting": bool(acting), "mechanisms": sorted({f["mechanism"] for f in acting}), "passages": len(mine)}
    n = len(hospitals) or 1
    domains = []
    for d in codebook["domains"]:
        mine = [cells[f"{h['id']}|{d['id']}"] for h in hospitals if f"{h['id']}|{d['id']}" in cells]
        mix = Counter(m for c in mine for m in c["mechanisms"])
        domains.append({"id": d["id"], "name": d["name"], "named": sum(c["named"] for c in mine), "planned": sum(c["planned"] for c in mine),
                        "acting": sum(c["acting"] for c in mine), "any": len(mine),
                        "gap": sum(c["named"] and not c["planned"] for c in mine), "mechanisms": {mn[k]: v for k, v in mix.items()},
                        "named_share": round(sum(c["named"] for c in mine) / n, 3), "planned_share": round(sum(c["planned"] for c in mine) / n, 3)})
    states = Counter(h["state"] for h in hospitals if h["state"])
    settings = Counter(h["setting"] or "Not set" for h in hospitals)
    status = Counter(s for r in records(db, only) for s in [t["status"] for t in r["threads"]])
    return {"hospitals": hospitals, "domains": domains, "cells": cells, "states": dict(states), "settings": dict(settings),
            "thread_status": dict(status), "mechanisms": [{"id": m["id"], "name": m["name"]} for m in codebook["mechanisms"]]}


# ---------------------------------------------------------------------------------------------------
# E. Search every coded passage
# ---------------------------------------------------------------------------------------------------
def search(db, q: str = "", domain: str = "", mechanism: str = "", hospital: str = "", doc: str = "", status: str = "", limit: int = 200) -> dict:
    from . import jobs
    codebook = db.codebook()
    dn, mn = names(codebook)
    words = [w for w in q.lower().split() if w]
    out, total = [], 0
    for r in records(db):
        if hospital and r["hospital"]["id"] != hospital:
            continue
        open_keys = jobs.blind_keys(db, r["hospital"]["id"], r)
        for f in r["findings"]:
            if f.get("key") in open_keys and not f.get("reviewed"):
                continue                               # in the blind check and not classified yet: its label stays hidden
            if (domain and f["domain"] != domain) or (mechanism and f["mechanism"] != mechanism) or (doc and f["doc_type"] != doc) \
                    or (status and f["final"] != status) or not all(w in f["quote"].lower() for w in words):
                continue
            total += 1
            if len(out) < limit:
                out.append({"hospital_id": r["hospital"]["id"], "hospital": r["hospital"]["name"], "key": f.get("key"), "quote": f["quote"],
                            "domain": dn.get(f["domain"], f["domain"]), "mechanism": mn.get(f["mechanism"], f["mechanism"]),
                            "doc_type": f["doc_type"], "page": f.get("page"), "score": f["score"], "final": f["final"], "route": f["route"]})
    return {"total": total, "shown": len(out), "results": out}


# ---------------------------------------------------------------------------------------------------
# G, F. Exports
# ---------------------------------------------------------------------------------------------------
def to_csv(head: list[str], rows: list[list]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(head)
    writer.writerows(rows)
    return "﻿" + buffer.getvalue()


def export_codes(db, hospital_id: str | None = None) -> str:
    book = db.codebook()
    dn, mn = names(book)
    an = activity_names(book)
    rows = [[r["hospital"]["id"], r["hospital"]["name"], l["doc_type"], dn.get(l["domain"], l["domain"]), mn.get(l["mechanism"], l["mechanism"]),
             " | ".join(l["evidence"]), l["location"], l["confidence"], l["notes"], ", ".join(an.get(a, a) for a in l.get("activities", []))]
            for r in records(db) if not hospital_id or r["hospital"]["id"] == hospital_id for l in r["codes_applied"]]
    return to_csv(outputs.CODES_COLUMNS, rows)


def export_findings(db) -> str:
    dn, mn = names(db.codebook())
    an = activity_names(db.codebook())
    rows = [[r["hospital"]["id"], r["hospital"]["name"], f["doc_type"], f.get("page"), dn.get(f["domain"], f["domain"]), mn.get(f["mechanism"], f["mechanism"]),
             f["quote"], f["confidence"], f["score"], f["check"], "automatic" if f["route"] == "accept" else "to a person", f["final"],
             f.get("decision", ""), f.get("reviewer", ""), f.get("review_note", ""), f.get("model", ""), f.get("codebook_version", ""),
             an.get(f.get("activity"), ""), "yes" if f.get("voiced") else "", "yes" if f.get("copied") else "",
             ("stronger model" if (f.get("second_look") or {}).get("strong") else "neighbouring page") if f.get("second_look") else ""]
            for r in records(db) for f in r["findings"]]
    return to_csv(["Hospital ID", "Hospital", "Document", "Page", "Domain", "Mechanism", "Quote", "Model confidence", "Score", "Quote check",
                   "Route", "Final", "Reviewer decision", "Reviewer", "Reviewer note", "Model", "Codebook version",
                   "Activity type", "Voiced by the community only", "Decision copied from an identical passage", "Read again with"], rows)


GAP_TEXT = {"confirmed": "No plan: the strategy was searched for this need", "found": "Plan found when the strategy was searched for this need",
            "declined_found": "Declined: found when the strategy was searched for this need", "no_document": "No strategy document to search"}


def export_needs(db) -> str:
    rows = [[r["hospital"]["id"], r["hospital"]["name"], t["rank"], t["label"], t["status"], t["named"]["page"],
             (t["planned"] or {}).get("page", ""), "; ".join((t["planned"] or {}).get("partners", [])), (t["resourced"] or {}).get("amount", ""),
             coding.REASON_TYPES.get((t.get("declined") or {}).get("reason_type", ""), ""), (t.get("declined") or {}).get("reason", ""),
             GAP_TEXT.get((t.get("gap_check") or {}).get("result", ""), "")]
            for r in records(db) for t in r["threads"]]
    return to_csv(["Hospital ID", "Hospital", "Rank", "Need", "Status", "Named on page", "Planned on page", "Partners", "Resources stated",
                   "Kind of reason if not addressed", "Reason as written", "Gap check"], rows)


def export_prior(db) -> str:
    """What each hospital says it did since its last assessment."""
    rows = [[r["hospital"]["id"], r["hospital"]["name"], a["need"], a["action"], a["result"], "yes" if a["measured"] else "no", a["page"], a["still_priority"]]
            for r in records(db) for a in r.get("prior_actions") or []]
    return to_csv(["Hospital ID", "Hospital", "Earlier need", "Action reported", "Result reported", "Result has a figure", "Page", "Still a priority as"], rows)


def export_audit(db) -> str:
    rows = [[time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(r["at"])), r["who"], r["action"], r["hospital_id"], r["detail"]]
            for r in db.all("SELECT * FROM audit ORDER BY at")]
    return to_csv(["When", "Who", "Action", "Hospital", "Detail"], rows)


# ---------------------------------------------------------------------------------------------------
# V. Ask the data.  (One model call per question.)
# ---------------------------------------------------------------------------------------------------
ASK_SYSTEM = """You answer questions about a dataset of coded community benefit documents from U.S. nonprofit hospitals.
The dataset is given below as plain tables. Answer only from it. Return JSON only.

- answer: two to four plain sentences. Give counts, and name hospitals by the name in the data.
- table: the rows that support the answer, with a header row. Keep it under 15 rows. Empty if no table helps.
- quotes: up to five supporting quotes, each with its hospital, document and page, copied exactly from the data.
- cannot_answer: true if the data does not contain what is asked. Then say in `answer` what is missing. Never guess.
Dollars in the data are for a whole filing organisation and are never to be divided among needs."""
ASK_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["answer", "table", "quotes", "cannot_answer"],
              "properties": {"answer": {"type": "string"}, "cannot_answer": {"type": "boolean"},
                             "table": {"type": "object", "additionalProperties": False, "required": ["head", "rows"],
                                       "properties": {"head": {"type": "array", "items": {"type": "string"}},
                                                      "rows": {"type": "array", "items": {"type": "array", "items": {"type": "string"}}}}},
                             "quotes": {"type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["hospital", "document", "page", "quote"],
                                                                    "properties": {"hospital": {"type": "string"}, "document": {"type": "string"},
                                                                                   "page": {"type": "string"}, "quote": {"type": "string"}}}}}}


def digest(db, limit_words: int = 60000) -> str:
    """The dataset as text a model can read: one block per hospital."""
    dn, mn = names(db.codebook())
    meta = {h["id"]: h for h in db.all("SELECT * FROM hospitals")}
    blocks = []
    for r in records(db):
        h = meta.get(r["hospital"]["id"], {})
        lines = [f"## Hospital: {h.get('name', r['hospital']['name'])} (id {r['hospital']['id']}; state {h.get('state') or 'not recorded'}; "
                 f"setting {h.get('setting') or 'not recorded'})", "Needs the hospital prioritised: rank | need | status | plan page | partners | resources stated"]
        for t in r["threads"]:
            lines.append(f"{t['rank']} | {t['label']} | {t['status']} | {(t['planned'] or {}).get('page', '')} | "
                         f"{'; '.join((t['planned'] or {}).get('partners', []))} | {(t['resourced'] or {}).get('amount', '')}")
        lines.append("Codes applied: document | domain | mechanism | location | confidence | first quote")
        for l in r["codes_applied"]:
            lines.append(f"{l['doc_type']} | {dn.get(l['domain'], l['domain'])} | {mn.get(l['mechanism'], l['mechanism'])} | {l['location']} | {l['confidence']} | \"{l['evidence'][0][:260]}\"")
        if r.get("schedule_h") and r["schedule_h"].get("rows"):
            lines.append("Schedule H line 7 (whole filing organisation): line | category | total expense | net expense")
            lines += [f"{x['line']} | {x['label']} | {x['total_expense']} | {x['net_expense']}" for x in r["schedule_h"]["rows"] if not x["blank"]]
        lines.append(f"Passages: {len(r['findings'])} classified, {sum(f['route'] == 'accept' for f in r['findings'])} accepted automatically, "
                     f"{sum(f['final'] == 'pending' for f in r['findings'])} waiting for a person.")
        blocks.append("\n".join(lines))
    text = "\n\n".join(blocks)
    words = text.split(" ")
    return text if len(words) <= limit_words else " ".join(words[:limit_words]) + "\n[The dataset was cut here because it is too large for one question.]"


def ask(db, question: str, user: dict | None) -> dict:
    data = digest(db)
    if not data.strip():
        return {"answer": "No hospital has been run yet, so there is nothing to answer from.", "cannot_answer": True, "table": {"head": [], "rows": []}, "quotes": [], "usd": 0}
    gateway, _, spent = _gateway(db)
    meta = {"question": question}
    if config.MOCK:                                    # the stand-in cannot read the text: it is handed the passages to count
        book = db.codebook()
        dn, mn = names(book)
        cues = {d["id"]: d.get("cues", []) for d in book["domains"]}
        meta["rows"] = [{"hospital": r["hospital"]["name"], "document": f["doc_type"], "page": f.get("page"), "domain": dn.get(f["domain"], f["domain"]),
                         "mechanism": mn.get(f["mechanism"], f["mechanism"]), "mechanism_id": f["mechanism"], "cues": cues.get(f["domain"], []), "quote": f["quote"]}
                        for r in records(db) for f in r["findings"] if f["final"] == "accepted"]
    answer = gateway.call("ask", ASK_SYSTEM, f"DATA\n{data}\n\nQUESTION\n{question.strip()}", ASK_SCHEMA, meta=meta).data
    answer = {"answer": "", "table": {"head": [], "rows": []}, "quotes": [], "cannot_answer": False, **answer, "usd": round(sum(spent), 4)}
    db.run("INSERT INTO questions (at, by, question, answer, usd) VALUES (?, ?, ?, ?, ?)", time.time(), user and user["id"], question,
           json.dumps(answer, ensure_ascii=False), answer["usd"])
    return answer


# ---------------------------------------------------------------------------------------------------
# W. Costs
# ---------------------------------------------------------------------------------------------------
def costs(db, sample_size: int = 460) -> dict:
    meta = {h["id"]: h["name"] for h in db.all("SELECT id, name FROM hospitals")}
    total = db.one("SELECT COALESCE(SUM(usd), 0) AS usd, COUNT(*) AS calls FROM spend")
    by_hospital = db.all("SELECT hospital_id, SUM(usd) AS usd, COUNT(*) AS calls FROM spend WHERE hospital_id != '' GROUP BY hospital_id ORDER BY usd DESC")
    for r in by_hospital:
        r["hospital"] = meta.get(r["hospital_id"], r["hospital_id"])
    first_runs = db.all("SELECT hospital_id, MIN(id) AS id FROM runs WHERE kind = 'main' AND status = 'done' GROUP BY hospital_id")
    first_cost = [db.one("SELECT spent FROM runs WHERE id = ?", r["id"])["spent"] for r in first_runs]
    paid = [c for c in first_cost if c > 0]
    per_hospital = sum(paid) / len(paid) if paid else None
    pages = sum(sum(1 for d in r["documents"] if d["doc_type"] != "990" for p in d["pages"] if p["decision"] == "KEEP") for r in records(db))
    coding_usd = db.one("SELECT COALESCE(SUM(usd), 0) AS usd FROM spend WHERE task = 'coding'")["usd"]
    return {"total_usd": round(total["usd"], 4), "calls": total["calls"], "cap_usd": db.setting("cap_usd"),
            "by_task": db.all("SELECT task, model, SUM(usd) AS usd, COUNT(*) AS calls FROM spend GROUP BY task, model ORDER BY usd DESC"),
            "by_hospital": by_hospital,
            "by_day": db.all("SELECT date(at, 'unixepoch', 'localtime') AS day, SUM(usd) AS usd, COUNT(*) AS calls FROM spend GROUP BY day ORDER BY day"),
            "per_hospital_usd": per_hospital and round(per_hospital, 4), "hospitals_measured": len(paid),
            "per_page_usd": round(coding_usd / pages, 5) if pages and coding_usd else None,
            "projection": {"hospitals": sample_size, "usd": per_hospital and round(per_hospital * sample_size, 2),
                           "batch_usd": per_hospital and round(per_hospital * sample_size * 0.5, 2)}}


# ---------------------------------------------------------------------------------------------------
# X. Two models on the same pages
# ---------------------------------------------------------------------------------------------------
def model_comparison(db, hospital_id: str) -> list[dict]:
    main = db.record(hospital_id)
    dn, mn = names(db.codebook())
    out = []
    for row in db.all("SELECT kind, record, at FROM records WHERE hospital_id = ? AND kind LIKE 'compare:%'", hospital_id):
        other = json.loads(row["record"])
        pages = other["manifest"]["inputs"].get("only_pages") or {}
        on = lambda f: f.get("page") in set(pages.get(f["doc_type"], []))
        key = lambda f: (f["doc_type"], f.get("page"), f["domain"], f["mechanism"])
        show = lambda f: {"doc_type": f["doc_type"], "page": f.get("page"), "domain": dn.get(f["domain"], f["domain"]),
                          "mechanism": mn.get(f["mechanism"], f["mechanism"]), "quote": f["quote"], "score": f["score"], "check": f["check"]}
        a = {key(f): f for f in main["findings_before_review"] if on(f)}
        b = {key(f): f for f in other["findings_before_review"] if on(f)}
        spent = db.one("SELECT COALESCE(SUM(spent), 0) AS usd FROM runs WHERE hospital_id = ? AND kind = ?", hospital_id, row["kind"])["usd"]
        out.append({"model": row["kind"].split(":", 1)[1], "main_model": main["manifest"]["routing"]["coding"]["model"], "at": row["at"],
                    "pages": sum(len(v) for v in pages.values()), "usd": round(spent, 4),
                    "both": [show(a[k]) for k in a.keys() & b.keys()], "only_main": [show(a[k]) for k in a.keys() - b.keys()],
                    "only_other": [show(b[k]) for k in b.keys() - a.keys()],
                    "not_found": {"main": sum(f["check"] == "not_found" for f in a.values()), "other": sum(f["check"] == "not_found" for f in b.values())}})
    return out
