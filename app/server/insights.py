"""What the stored runs and decisions show about the method itself, and the measures added to the results.

Everything here reads the database. Nothing calls a model.

  unsure            why passages were sent to a person, counted across hospitals
  agreement_audit   what reviewers found where two models agreed, and where they disagreed
  blind_check       what the blind check found: on AI-accepted passages, and on AI-rejected ones
  effects           every change that came from a person's feedback, each with a way to take it back
  definition_flags  domains where the two models keep disagreeing
  shared_text       how much of a hospital's document is word for word in a sister hospital's
  stability         whether the same page gets the same answer when it is classified again
  pilot             a few hospitals from every sample group
  measures          declined needs by kind of reason, reported actions, community-voiced needs, checked gaps
"""
from __future__ import annotations

import copy
import json
import time
import random
import re
from collections import Counter, defaultdict
from difflib import SequenceMatcher

from . import config, features, jobs
from commonthread.stages import coding


# ---------------------------------------------------------------------------------------------------
# Why passages go to a person
# ---------------------------------------------------------------------------------------------------
def _plain_reason(reason: str) -> str:
    return re.sub(r"Quote found on page \d+, not the page given", "Quote found on another page than the one given", reason)


def unsure(db) -> dict:
    counts, where, sent, total = Counter(), defaultdict(set), 0, 0
    for r in features.records(db):
        for f in r["findings_before_review"]:
            total += 1
            if f["route"] != "review":
                continue
            sent += 1
            for reason in [_plain_reason(x) for x in f.get("reasons") or []] or ["Score below the bar, with no check failed"]:
                counts[reason] += 1
                where[reason].add(r["hospital"]["id"])
    return {"passages": total, "sent": sent,
            "reasons": [{"reason": k, "count": n, "share": round(n / sent, 3) if sent else 0, "hospitals": len(where[k])} for k, n in counts.most_common()]}


# ---------------------------------------------------------------------------------------------------
# Audit of where two models agree and disagree
# ---------------------------------------------------------------------------------------------------
GROUPS = [("agree", "Both models agreed"), ("disagree", "The second model disagreed"), ("unchecked", "Read by one model only")]


def agreement_audit(db) -> dict:
    tally = {g: Counter() for g, _ in GROUPS}
    for r in features.records(db):
        for f in r["findings"]:
            if not f.get("reviewed") or f.get("copied"):
                continue
            group = "agree" if f.get("meaning_supported") is True else "disagree" if f.get("meaning_supported") is False else "unchecked"
            tally[group][{"accept": "kept", "edit": "corrected", "reject": "rejected"}[f["decision"]]] += 1
    settings, _ = config.pipeline_config(db)
    dn, _ = features.names(db.codebook())
    base = settings["review"]["audit_sample_rate"]
    shares = jobs.audit_shares(db, settings)
    rows = []
    for g, label in GROUPS:
        n = sum(tally[g].values())
        rows.append({"group": g, "label": label, "reviewed": n, **{k: tally[g][k] for k in ("kept", "corrected", "rejected")},
                     "kept_share": round(tally[g]["kept"] / n, 3) if n else None})
    return {"groups": rows, "audit": {"on": config.features(db)["adaptive_audit"], "base": base,
                                      "by_domain": [{"domain": dn.get(d, d), "share": s, "moved": "up" if s > base else "down"} for d, s in sorted(shares.items())]}}


# ---------------------------------------------------------------------------------------------------
# Does seeing the AI's answer change the decision?
# ---------------------------------------------------------------------------------------------------
def blind_check(db) -> dict:
    """What the blind check found. On passages the AI accepted: how often the person chose the same code. On passages the
    AI rejected: how often the person found a finding the AI had turned down."""
    rows = db.all("SELECT * FROM blind")
    acc = [r for r in rows if r["source"] == "accepted"]
    rej = [r for r in rows if r["source"] == "rejected"]
    same = lambda r: bool(r["domain"]) and r["domain"] == r["ai_domain"] and r["mechanism"] == r["ai_mechanism"]
    return {"on": config.features(db)["blind_check"],
            "accepted": {"n": len(acc), "same": sum(map(same, acc)), "other_code": sum(1 for r in acc if r["domain"] and not same(r)),
                         "not_a_finding": sum(1 for r in acc if not r["domain"])},
            "rejected": {"n": len(rej), "found": sum(1 for r in rej if r["domain"]), "confirmed": sum(1 for r in rej if not r["domain"])},
            "enough": len(acc) + len(rej) >= 20}


# ---------------------------------------------------------------------------------------------------
# Changes that came from human feedback, and taking one back
# ---------------------------------------------------------------------------------------------------
def _origin(note: str) -> str:
    note = (note or "").lower()
    return ("review" if note.startswith("from review") else "disagreement" if note.startswith("from model disagreement")
            else "suggested" if note.startswith("suggested domain") else "removal" if note.startswith("removed a change")
            else "edit" if note.startswith("edited a change") else "restore" if note.startswith(("restored the original", "undid the restore")) else "hand")


ORIGIN_TEXT = {"review": "Drafted by the AI from rejected passages, accepted by a person", "disagreement": "Drafted by the AI where two models disagreed, accepted by a person",
               "suggested": "Suggested by the AI, added by a person", "hand": "Written by a person", "removal": "A change from feedback was taken back",
               "edit": "A change from feedback, edited in the change log", "restore": "Restore original, in the change log"}

FIELD_TEXT = {"exclude": "what does not count", "include": "what counts", "definition": "the definition", "name": "the name"}


def effects(db, limit: int = 120) -> dict:
    dn, mn = features.names(db.codebook())
    current = {d["id"]: d for d in db.codebook()["domains"]}
    hospitals = {h["id"]: h["name"] for h in db.all("SELECT id, name FROM hospitals")}
    out = []
    # 1. the codebook: every version after the first
    rows = db.all("SELECT v.version, v.note, v.at, u.name AS who FROM codebook_versions v LEFT JOIN users u ON u.id = v.by ORDER BY v.version")
    books = {r["version"]: db.codebook(r["version"]) for r in rows}
    for r in rows[1:]:
        change = features.diff(books[r["version"] - 1], books[r["version"]])
        origin, who = _origin(r["note"]), r["who"] or "system"
        base = {"at": r["at"], "who": who, "version": r["version"], "origin": origin, "origin_text": ORIGIN_TEXT[origin], "note": r["note"]}
        if origin == "restore":
            out.append({**base, "kind": "restore", "text": r["note"], "where": "The whole codebook, and every earlier lesson from review", "can_delete": False})
            continue
        if len(change["added"]) + len(change["changed"]) + len(change["removed"]) > 8:
            out.append({**base, "kind": "codebook", "text": f"The codebook was replaced: {len(change['added'])} codes added, {len(change['changed'])} changed, {len(change['removed'])} removed.", "can_delete": False})
            continue
        for d in change["added"]:
            suggested = (next((x for x in books[r["version"]]["domains"] if x["id"] == d["id"]), {}).get("source") or "").lower().startswith("suggested by the ai")
            how = "suggested" if suggested else origin
            out.append({**base, "kind": "code_added", "domain": d["id"], "text": f"New code: {d['name']}", "origin": how, "origin_text": ORIGIN_TEXT[how],
                        "where": "Codebook, the list of domains", "after": (current.get(d["id"]) or {}).get("definition", ""), "field": "definition", "can_delete": d["id"] in current})
        for d in change["removed"]:
            out.append({**base, "kind": "code_removed", "domain": d["id"], "text": f"Code removed: {d['name']}", "can_delete": False})
        for d in change["changed"]:
            for f in d["fields"]:
                out.append({**base, "kind": "wording", "domain": d["id"], "field": f["field"], "before": f["before"], "after": f["after"],
                            "text": f"{d['name']}: {FIELD_TEXT.get(f['field'], f['field'])} changed",
                            "where": f"Codebook, {d['name']}, {FIELD_TEXT.get(f['field'], f['field'])}",
                            "can_delete": current.get(d["id"], {}).get(f["field"], "") == f["after"]})
    # 2. decisions, newest first
    decisions = db.all("SELECT d.*, u.name AS who FROM decisions d LEFT JOIN users u ON u.id = d.reviewer WHERE d.pass = 1 ORDER BY d.at DESC")
    unprompted = {(r["hospital_id"], r["finding_key"]) for r in db.all("SELECT hospital_id, finding_key FROM blind")}
    resting = jobs.not_lessons(db)
    from . import checker
    waiting = checker.pending(db)
    for d in decisions[:limit]:
        snap = json.loads(d["snapshot"] or "{}")
        was = f"{dn.get(snap.get('domain'), snap.get('domain', ''))} as {mn.get(snap.get('mechanism'), snap.get('mechanism', ''))}"
        if (d["hospital_id"], d["finding_key"]) in unprompted:
            text = "Passage classified by a person"
        elif d["decision"] == "accept":
            text = f"Confirmed: {was}"
        elif d["decision"] == "reject":
            text = f"Rejected: {was}"
        else:
            to = " as ".join(x for x in (dn.get(d["domain"], d["domain"] or ""), mn.get(d["mechanism"], d["mechanism"] or "")) if x)
            text = f"Corrected: {was}, changed to {to}"
        lesson = dn.get(d["domain"] or snap.get("domain"), snap.get("domain", ""))
        out.append({"kind": "decision", "at": d["at"], "who": d["who"] or "", "hospital_id": d["hospital_id"], "hospital": hospitals.get(d["hospital_id"], d["hospital_id"]),
                    "key": d["finding_key"], "decision": d["decision"], "via": d.get("via") or "", "text": text, "quote": snap.get("quote", ""), "note": d["note"],
                    "used": (d["hospital_id"], d["finding_key"]) not in resting, "where": f"Worked examples and the bar for {lesson}",
                    "waiting": (d["hospital_id"], d["finding_key"]) in waiting,
                    "was": {"domain": snap.get("domain"), "mechanism": snap.get("mechanism")}, "now": {"domain": d["domain"], "mechanism": d["mechanism"]},
                    "origin": "thumb" if d.get("via") == "thumb" else "review", "origin_text": "Thumbs on the Classification page" if d.get("via") == "thumb" else "Decided in Review",
                    "can_delete": True})
    settings, _ = config.pipeline_config(db)
    examples, bars = jobs.lessons(db, settings)
    copied = sum(1 for r in features.records(db) for f in r["findings"] if f.get("copied"))
    by = Counter(d["decision"] for d in decisions)
    point = db.setting("restore_point")
    return {"effects": sorted(out, key=lambda e: -e["at"]), "restore_point": point, "original_version": original_version(db),
            "totals": {"decisions": len(decisions), "confirmed": by["accept"], "corrected": by["edit"], "rejected": by["reject"],
                       "thumbs": sum(1 for d in decisions if d.get("via") == "thumb"), "copied": copied,
                       "wording": sum(e["kind"] == "wording" for e in out), "codes_added": sum(e["kind"] == "code_added" for e in out),
                       "examples": sum(len(v) for v in examples.values()), "bars_moved": len(bars)},
            "bars": [{"domain": dn.get(d, d), "bar": b} for d, b in sorted(bars.items())]}


def original_version(db) -> int:
    """The codebook as the team wrote it: the last version that replaced the whole codebook, or the first one."""
    rows = [r["version"] for r in db.all("SELECT version FROM codebook_versions ORDER BY version")]
    out = rows[0] if rows else 1
    for v in rows[1:]:
        change = features.diff(db.codebook(v - 1), db.codebook(v))
        note = (db.one("SELECT note FROM codebook_versions WHERE version = ?", v)["note"] or "").lower()
        if len(change["added"]) + len(change["changed"]) + len(change["removed"]) > 8 and not note.startswith(("restored the original", "undid the restore")):
            out = v
    return out


def skip_lesson(db, hospital_id: str, key: str, used: bool, user: dict) -> dict:
    """Stop giving one review decision to the AI as a lesson, or give it again. The decision stays in the results."""
    if used:
        db.run("DELETE FROM lesson_skip WHERE hospital_id = ? AND finding_key = ?", hospital_id, key)
    else:
        db.run("INSERT OR IGNORE INTO lesson_skip (hospital_id, finding_key, by, at) VALUES (?, ?, ?, ?)", hospital_id, key, user["id"], time.time())
    db.log(user, "lesson given again" if used else "lesson removed", hospital_id, passage=key)
    return {"ok": True}


def edit_effect(db, effect: dict, user: dict) -> dict:
    """Change the text of one codebook change: only that field of that code, saved as a new version."""
    book = copy.deepcopy(db.codebook())
    domain = next((d for d in book["domains"] if d["id"] == effect.get("domain")), None)
    field, text = effect.get("field"), (effect.get("text") or "").strip()
    if domain is None or field not in features.FIELDS or (field in ("name", "definition") and not text):
        return {"error": "Give the new wording for this code."}
    domain[field] = text
    version = db.save_codebook(book, f"Edited a change from feedback: {domain['name']}, {FIELD_TEXT.get(field, field)}", user)
    db.log(user, "feedback edited", "", domain=domain["id"], field=field, version=version)
    return {"ok": True, "version": version}


def restore(db, user: dict, undo: bool = False) -> dict:
    """Restore the original instructions: the codebook as the team wrote it, and no lesson from review made before now.
    Nothing is deleted: every decision stays in the results and every version stays on record. It can be undone."""
    point = db.setting("restore_point")
    if undo:
        if not point:
            return {"error": "There is no restore to undo."}
        version = db.save_codebook(db.codebook(point["version_before"]), "Undid the restore: the instructions are as they were before it", user)
        db.set_setting("restore_point", None)
        db.log(user, "restore undone", "", version=version)
        return {"ok": True, "version": version}
    before = db.codebook()["version"]
    original = original_version(db)
    version = db.save_codebook(db.codebook(original), f"Restored the original codebook (version {original}). Earlier lessons from review are kept on record and no longer given to the AI", user)
    db.set_setting("restore_point", {"at": time.time(), "version_before": before, "version": version, "original": original, "by": user["name"]})
    db.log(user, "original restored", "", version=version, original=original)
    return {"ok": True, "version": version}


def remove_effect(db, effect: dict, user: dict) -> dict:
    """Take one change back. A decision is undone. A change of wording is put back as it was, and a code that was added
    is removed, each in a new version of the codebook, so the earlier versions stay on record."""
    kind = effect.get("kind")
    if kind == "decision":
        hid, key = effect.get("hospital_id", ""), effect.get("key", "")
        db.run("DELETE FROM decisions WHERE hospital_id = ? AND finding_key = ? AND pass = 1", hid, key)
        db.run("DELETE FROM blind WHERE hospital_id = ? AND finding_key = ?", hid, key)
        for h in [hid, *jobs.siblings(db, hid)]:
            jobs.apply_decisions(db, h)
        db.log(user, "feedback removed", hid, passage=key, what="decision")
        return {"ok": True}
    book = db.codebook()
    domain = next((d for d in book["domains"] if d["id"] == effect.get("domain")), None)
    if not domain:
        return {"error": "That code is no longer in the codebook."}
    if kind == "wording":
        before = db.codebook(int(effect["version"]) - 1)
        earlier = next((d for d in before["domains"] if d["id"] == domain["id"]), None)
        if earlier is None or effect.get("field") not in features.FIELDS:
            return {"error": "The earlier wording could not be found."}
        domain[effect["field"]] = earlier.get(effect["field"], "")
        version = db.save_codebook(book, f"Removed a change from feedback: {domain['name']}, {effect['field']}", user)
    elif kind == "code_added":
        book["domains"] = [d for d in book["domains"] if d["id"] != domain["id"]]
        version = db.save_codebook(book, f"Removed a change from feedback: the code {domain['name']}", user)
    else:
        return {"error": "This change cannot be removed."}
    db.log(user, "feedback removed", "", what=kind, domain=domain["id"], version=version)
    return {"ok": True, "version": version}


# ---------------------------------------------------------------------------------------------------
# Domains where the two models keep disagreeing
# ---------------------------------------------------------------------------------------------------
FLAG_MIN, FLAG_SHARE = 4, 0.3


def disagreements(db, domain_id: str) -> tuple[list[dict], list[dict]]:
    """(passages the second model did not support, passages both models agreed on) for one domain, from every hospital."""
    against, agreed = [], []
    for r in features.records(db):
        for f in r["findings_before_review"]:
            if f["domain"] != domain_id or f.get("meaning_supported") is None:
                continue
            row = {"id": f"{r['hospital']['id']}:{f['key']}", "quote": f["quote"], "reason": f.get("meaning_reason", ""), "hospital": r["hospital"]["name"],
                   "decision": "", "moved_to": "", "note": f.get("meaning_reason", ""), "doc_type": f["doc_type"], "page": f.get("page")}
            (agreed if f["meaning_supported"] else against).append(row)
    return against, agreed


def definition_flags(db) -> list[dict]:
    out = []
    waiting = {s["domain"] for s in features.suggestions(db) if s.get("origin") == "disagreement"}
    for d in db.codebook()["domains"]:
        against, agreed = disagreements(db, d["id"])
        checked = len(against) + len(agreed)
        if checked >= FLAG_MIN and len(against) / checked >= FLAG_SHARE:
            out.append({"domain": d["id"], "name": d["name"], "checked": checked, "disagreed": len(against), "share": round(len(against) / checked, 3),
                        "examples": against[:3], "drafted": d["id"] in waiting})
    return sorted(out, key=lambda x: -x["share"])


# ---------------------------------------------------------------------------------------------------
# Text shared with sister hospitals
# ---------------------------------------------------------------------------------------------------
GENERIC = {"hospital", "hospitals", "health", "medical", "center", "centre", "memorial", "community", "regional", "district", "system", "saint",
           "clinic", "county", "general", "university", "care", "healthcare", "services", "the", "and", "of"}
MIN_WORDS, MIN_SENTENCES = 8, 12
SENTENCE = re.compile(r"(?<=[.!?])\s+")


def _own_words(hospital: dict, system: str, record: dict) -> set[str]:
    """The words that tell one hospital of a system from another: its name and its town, without the words every hospital shares."""
    named = record.get("named_in_documents") or {}
    words = set(re.findall(r"[a-z]{3,}", " ".join([hospital.get("name", ""), named.get("city", "")]).lower()))
    return words - GENERIC - set(re.findall(r"[a-z]{3,}", system.lower()))


def _sentences(pages: list[dict]) -> list[tuple[str, bool]]:
    """(sentence, read from a picture) for the pages that were read, without table rows, markers, short lines and running heads."""
    out = []
    for p in pages:
        if p["decision"] != "KEEP":
            continue
        lines = [l.strip() for l in p["text"].splitlines() if l.strip() and not l.strip().startswith("[") and " | " not in l]
        for s in SENTENCE.split(" ".join(lines)):
            if len(s.split()) >= MIN_WORDS:
                out.append((s.strip(), bool(p.get("ocr"))))
    return out


JOINERS = {"the", "of", "and", "for", "at", "in"}
PLAIN_WORDS = 6         # a sentence needs this many ordinary words left after masking to be compared at all


def _masked(sentence: str, own: set[str]) -> str:
    """The sentence as a template: every name and every number taken out, so that the same sentence written for
    two hospitals reads the same. A name is one of the hospital's own name words, or any word written with a
    capital inside the sentence (a county, a partner, a month). A run of names counts as one name, with the small
    words between and before them. Returns an empty string when too few ordinary words are left to compare."""
    words = re.findall(r"[A-Za-z][A-Za-z'-]*|\d[\d,.%]*", sentence)
    out = []
    for i, w in enumerate(words):
        if w[0].isdigit():
            token = "#"
        elif w.lower() in own or (i > 0 and w[0].isupper()):
            token = "@"
        else:
            token = w.lower()
        if token == "@":
            while out and out[-1] in JOINERS:         # "the Marlow County Health Office", "Office of Marlow County"
                out.pop()
            if out and out[-1] == "@":
                continue
        out.append(token)
    plain = [t for t in out if t not in ("@", "#") and t not in JOINERS]
    return " ".join(out) if len(plain) >= PLAIN_WORDS else ""


def _near(a: str, pool: dict[int, list[str]]) -> bool:
    """For text read from a picture: the same words but for a few letters. Only sentences of the same length are compared."""
    n = len(a.split())
    return any(SequenceMatcher(None, a, b).ratio() >= 0.94 for k in (n - 1, n, n + 1) for b in pool.get(k, []))


def shared_text(db) -> dict:
    """For each hospital that has a sister hospital here: the share of its sentences found word for word in a sister's
    document of the same kind, once every name and every number is taken out of both."""
    meta = {h["id"]: h for h in db.all("SELECT * FROM hospitals")}
    records = {r["hospital"]["id"]: r for r in features.records(db)}
    groups = defaultdict(list)
    for hid, h in meta.items():
        if (h.get("system_name") or "").strip() and hid in records:
            groups[h["system_name"].strip()].append(hid)
    files = {(d["hospital_id"], d["doc_type"]): d["file_id"] for d in db.all("SELECT hospital_id, doc_type, file_id FROM documents")}
    out = []
    for system, members in sorted(groups.items()):
        if len(members) < 2:
            continue
        prepared = {}
        for hid in members:
            own = _own_words(meta[hid], system, records[hid])
            for doc in records[hid]["documents"]:
                if doc["doc_type"] != "990":
                    prepared[(hid, doc["doc_type"])] = [(s, _masked(s, own), ocr) for s, ocr in _sentences(doc["pages"])]
        for hid in members:
            for doc_type in ("CHNA", "IS"):
                mine = prepared.get((hid, doc_type))
                others = [o for o in members if o != hid and prepared.get((o, doc_type))]
                if mine is None or not others:
                    continue
                mine = [x for x in mine if x[1]]                                         # sentences with too few ordinary words are not counted either way
                exact = {m for o in others for _, m, _ in prepared[(o, doc_type)] if m}
                fuzzy = defaultdict(list)
                if any(ocr for _, _, ocr in mine) or any(ocr for o in others for _, _, ocr in prepared[(o, doc_type)]):
                    for o in others:
                        for _, m, _ in prepared[(o, doc_type)]:
                            if m:
                                fuzzy[len(m.split())].append(m)
                shared = [s for s, m, ocr in mine if m in exact or (fuzzy and _near(m, fuzzy))]
                row = {"hospital_id": hid, "hospital": meta[hid]["name"], "system": system, "doc_type": doc_type, "sentences": len(mine), "shared": len(shared),
                       "with": [meta[o]["name"] for o in others],
                       "one_file": any(files.get((hid, doc_type)) == files.get((o, doc_type)) for o in others),
                       "examples_shared": shared[:3], "examples_own": [s for s, m, _ in mine if s not in set(shared)][:3]}
                row["share"] = round(len(shared) / len(mine), 3) if len(mine) >= MIN_SENTENCES else None
                out.append(row)
    return {"rows": out, "systems": len({r["system"] for r in out})}


# ---------------------------------------------------------------------------------------------------
# Run-to-run stability
# ---------------------------------------------------------------------------------------------------
def stability(db, hospital_id: str) -> dict | None:
    main = db.record(hospital_id)
    rows = db.all("SELECT kind, record FROM records WHERE hospital_id = ? AND kind LIKE 'repeat:%' ORDER BY kind", hospital_id)
    if not main or not rows:
        return None
    dn, mn = features.names(db.codebook())
    repeats = [json.loads(r["record"]) for r in rows]
    stamp = repeats[0]["manifest"]["inputs"].get("stamp")
    repeats = [r for r in repeats if r["manifest"]["inputs"].get("stamp") == stamp]
    pages = repeats[0]["manifest"]["inputs"].get("only_pages") or {}
    on = lambda f: f.get("page") in set(pages.get(f["doc_type"], []))
    key = lambda f: (f["doc_type"], f.get("page"), f["domain"], f["mechanism"])
    runs = [{key(f): f for f in r["findings_before_review"] if on(f)} for r in [main, *repeats]]
    every = set().union(*[set(r) for r in runs])
    stable, unstable, conf = 0, [], {"stable": [], "unstable": []}
    for k in sorted(every, key=lambda k: (k[0], k[1] or 0, k[2], k[3])):
        seen = [r[k] for r in runs if k in r]
        confidence = sum(f["confidence"] for f in seen) / len(seen)
        if len(seen) == len(runs):
            stable += 1
            conf["stable"].append(confidence)
        else:
            conf["unstable"].append(confidence)
            unstable.append({"doc_type": k[0], "page": k[1], "domain": dn.get(k[2], k[2]), "mechanism": mn.get(k[3], k[3]), "quote": seen[0]["quote"],
                             "in_runs": len(seen), "of": len(runs), "confidence": round(confidence, 2),
                             "accepted": bool(runs[0].get(k) and runs[0][k]["route"] == "accept")})
    spent = db.one("SELECT COALESCE(SUM(spent), 0) AS usd FROM runs WHERE hospital_id = ? AND kind LIKE 'repeat:%'", hospital_id)["usd"]
    mean = lambda xs: round(sum(xs) / len(xs), 2) if xs else None
    return {"runs": len(runs), "pages": sum(len(v) for v in pages.values()), "findings": len(every), "stable": stable,
            "stable_share": round(stable / len(every), 3) if every else None, "unstable": unstable,
            "confidence": {"stable": mean(conf["stable"]), "unstable": mean(conf["unstable"])},
            "unstable_accepted": sum(u["accepted"] for u in unstable), "usd": round(spent, 4), "model": main["manifest"]["routing"]["coding"]["model"]}


# ---------------------------------------------------------------------------------------------------
# A pilot across the sample groups
# ---------------------------------------------------------------------------------------------------
def pilot(db, per_group: int = 3, seed: int = 1) -> dict:
    """A few hospitals at random from every sample group. The group is the number before the underscore in a hospital's
    id, which is how the sample is filed. Where every hospital has the same number, the setting is used."""
    ready = [h for h in db.all("SELECT * FROM hospitals ORDER BY id") if db.one("SELECT 1 FROM documents WHERE hospital_id = ? AND doc_type IN ('CHNA', 'IS')", h["id"])]
    ran = {r["hospital_id"] for r in db.all("SELECT hospital_id FROM records WHERE kind = 'main'")}
    prefix = lambda h: h["id"].split("_")[0] if "_" in h["id"] else ""
    by_id = len({prefix(h) for h in ready}) > 1
    key = (lambda h: f"Sample group {prefix(h)}" if prefix(h) else "No group") if by_id else (lambda h: (h["setting"] or "Setting not recorded").capitalize())
    groups = defaultdict(list)
    for h in ready:
        groups[key(h)].append(h)
    out = []
    for name in sorted(groups):
        members = sorted(groups[name], key=lambda h: h["id"])
        picked = random.Random(f"{seed}:{name}").sample(members, min(per_group, len(members)))
        out.append({"group": name, "hospitals": len(members), "run": sum(h["id"] in ran for h in members),
                    "picked": [{"id": h["id"], "name": h["name"], "run": h["id"] in ran} for h in sorted(picked, key=lambda h: h["id"])]})
    todo = sum(1 for g in out for p in g["picked"] if not p["run"])
    each = features.costs(db)["per_hospital_usd"]
    return {"by": "sample group" if by_id else "setting", "groups": out, "picked": sum(len(g["picked"]) for g in out), "to_run": todo,
            "estimate_usd": round(each * todo, 2) if each else None, "per_group": per_group, "seed": seed}


# ---------------------------------------------------------------------------------------------------
# The added measures, across hospitals
# ---------------------------------------------------------------------------------------------------
def measures(db, only: set[str] | None = None) -> dict:
    dn, _ = features.names(db.codebook())
    declined, prior, voiced, gaps = Counter(), [], Counter(), Counter()
    examples = defaultdict(list)
    for r in features.records(db, only):
        name = r["hospital"]["name"]
        for t in r["threads"]:
            if t.get("declined"):
                kind = t["declined"].get("reason_type") or ("none" if not t["declined"].get("reason") else "other")
                declined[kind] += 1
                if len(examples[kind]) < 3:
                    examples[kind].append({"hospital": name, "need": t["label"], "reason": t["declined"].get("reason", "")})
            if t.get("gap_check"):
                gaps[t["gap_check"]["result"]] += 1
        acts = r.get("prior_actions") or []
        if "prior_actions" in r:
            prior.append({"hospital_id": r["hospital"]["id"], "hospital": name, "actions": len(acts), "measured": sum(a["measured"] for a in acts),
                          "still_priority": sum(bool(a["still_priority"]) for a in acts)})
        named = {f["domain"] for f in r["findings"] if f["final"] == "accepted" and not f.get("voiced")}
        for d in {v["domain"] for v in r.get("community_voiced") or []} - named:
            voiced[d] += 1
    total = sum(declined.values())
    return {
        "declined": {"total": total, "kinds": [{"kind": k, "label": coding.REASON_TYPES.get(k, k), "count": declined[k], "share": round(declined[k] / total, 3) if total else 0,
                                                "examples": examples[k]} for k in coding.REASON_TYPES if declined[k]]},
        "prior": {"hospitals": prior, "reporting": sum(1 for p in prior if p["actions"]), "actions": sum(p["actions"] for p in prior),
                  "measured": sum(p["measured"] for p in prior)},
        "voiced": [{"domain": dn.get(d, d), "hospitals": n} for d, n in voiced.most_common()],
        "gaps": {"confirmed": gaps["confirmed"], "found": gaps["found"] + gaps["declined_found"], "no_document": gaps["no_document"]},
        "community_setting": config.features(db)["community_needs"],
    }
