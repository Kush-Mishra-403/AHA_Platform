"""Running a hospital through the pipeline in the background, one run at a time.

A run is resumable: every model answer is saved to disk as it arrives, so a run that is stopped,
or cut off by a crash or a restart, pays only for what it had not reached.
"""
from __future__ import annotations

import hashlib
import json
import random
import re
from difflib import SequenceMatcher
import smtplib
import threading
import time
import traceback
import urllib.request
from email.message import EmailMessage

from . import config, ingest, messages
from commonthread.ledger import BudgetError, Gateway
from commonthread.pipeline import run_packet
from commonthread.stages import anatomy, feedback, outputs, pagereader, routing, textlayer


class Stopped(Exception):
    """Raised inside a run when a person presses Stop."""


class Waiting(Exception):
    """Raised inside a run when its classifying calls have been sent as a batch. The run goes on when the batch is back."""
    def __init__(self, batch: dict):
        super().__init__("waiting for a batch")
        self.batch = batch


BATCH_POLL = 30         # seconds between looks at a batch that is out; the stand-in's batches are back at once


on_progress = None      # set by the in-page mock, which has no second thread: it records a run's steps to play them back


# ---------------------------------------------------------------------------------------------------
# What review has taught so far, across every hospital
# ---------------------------------------------------------------------------------------------------
def history(db, lessons: bool = False) -> list[dict]:
    """Every finding a person has decided, from every hospital. With `lessons`, only those the AI may still learn from:
    not removed in the change log, and not decided before the original instructions were restored."""
    skip = not_lessons(db) if lessons else set()
    out = []
    for r in db.all("SELECT hospital_id, record FROM records WHERE kind = 'main'"):
        out += [f for f in json.loads(r["record"])["findings"] if f.get("reviewed") and (r["hospital_id"], f.get("key")) not in skip]
    return out


def not_lessons(db) -> set[tuple[str, str]]:
    """Decisions that are kept as results but not given to the AI: removed one by one, or made before a restore."""
    out = {(r["hospital_id"], r["finding_key"]) for r in db.all("SELECT hospital_id, finding_key FROM lesson_skip")}
    from . import checker                             # feedback still waiting for the checker is not given to the AI yet
    out |= checker.pending(db)
    point = db.setting("restore_point")
    if point:
        out |= {(r["hospital_id"], r["finding_key"]) for r in db.all("SELECT hospital_id, finding_key FROM decisions WHERE pass = 1 AND at <= ?", point["at"])}
        out |= {(r["hospital_id"], r["finding_key"]) for r in db.all("SELECT hospital_id, finding_key FROM blind WHERE at <= ?", point["at"])}
    return out


def audit_shares(db, settings: dict) -> dict:
    """The audit share of each domain that review has moved away from the usual share. Empty when the setting is off."""
    if not config.features(db)["adaptive_audit"]:
        return {}
    return routing.audit_rates(history(db), settings["review"]["audit_sample_rate"])


def lessons(db, settings: dict) -> tuple[dict, dict]:
    """(examples for the prompt, bar per domain), from the decisions the AI may learn from."""
    past = history(db, lessons=True)
    review = settings["review"]
    examples = feedback.example_bank(past)
    bars = feedback.calibrate_thresholds(past, review["target_precision"], review["auto_accept_threshold"], min_reviewed=5)
    return examples, {d: b for d, b in bars.items() if b != review["auto_accept_threshold"]}


# ---------------------------------------------------------------------------------------------------
# One hospital
# ---------------------------------------------------------------------------------------------------
def documents_of(db, hospital_id: str) -> list[dict]:
    return db.all("SELECT d.id AS document_id, d.doc_type, d.note, f.* FROM documents d JOIN files f ON f.id = d.file_id "
                  "WHERE d.hospital_id = ? ORDER BY d.doc_type", hospital_id)


def _own_part(db, doc: dict, hospital: dict, text: str) -> str:
    """A report shared by several hospitals: keep the shared pages and this hospital's own section."""
    sharers = db.all("SELECT h.id, h.name FROM documents d JOIN hospitals h ON h.id = d.hospital_id WHERE d.file_id = ? AND d.doc_type = ?",
                     doc["id"], doc["doc_type"])
    if len(sharers) < 2:
        return text
    pages = textlayer.read_pages_txt(text)
    cut = anatomy.facility_sections([p["text"] for p in pages], [s["name"] for s in sharers])
    mine = cut["sections"].get(hospital["name"])
    if not mine:
        return text                                    # its section was not found: read the whole report
    keep = lambda n: n <= cut["shared"]["end"] or mine["start"] <= n <= mine["end"]
    return "".join(f"=== PAGE {p['no']} ==={' ocr' if p['ocr'] else ''}\n{p['text'] if keep(p['no']) else ''}\n" for p in pages)


def execute(db, run: dict, should_stop) -> dict:
    """Read the documents, run the pipeline, and return the finished record."""
    hospital = db.one("SELECT * FROM hospitals WHERE id = ?", run["hospital_id"])
    options = json.loads(run["options"] or "{}")
    codebook = db.codebook()
    batching = bool(options.get("batch")) and not options.get("batch_done")
    settings, cost_model = config.pipeline_config(db, options.get("coding_model"), batch=batching)
    gateway = gateway_for(db, run, settings, cost_model)
    gateway.hold = batching                           # the classifying calls are collected and sent as one batch
    gateway.salt = str(options.get("salt") or "")     # a repeat run: classify the same pages afresh

    def tell(stage, done=0, total=0):
        if should_stop():
            raise Stopped()
        db.run("UPDATE runs SET stage = ?, done = ?, total = ? WHERE id = ?", stage, done, total, run["id"])
        if on_progress:
            on_progress(run["id"], stage, done, total)

    files, by_type = [], {}
    for doc in documents_of(db, hospital["id"]):
        if doc["doc_type"] not in ("CHNA", "IS", "990"):
            continue
        tell(f"Reading the {doc['doc_type']} file")
        text = ingest.read(db, doc, doc["doc_type"], gateway, settings["vision"]["mode"], settings["vision"]["max_pages_per_document"],
                           progress=lambda stage, done, total, d=doc["doc_type"]: tell(f"{stage} of the {d}", done, total))
        files.append({"name": f"{hospital['id']}_{doc['doc_type']}.txt", "raw": _own_part(db, doc, hospital, text), "doc_type": doc["doc_type"]})
        by_type[doc["doc_type"]] = doc
    if not any(t in by_type for t in ("CHNA", "IS")):
        raise ValueError("This hospital has no needs assessment or implementation strategy to read.")

    from . import checker
    if checker.pending(db):                           # new feedback is waiting: test it before this run uses it
        tell("Testing new feedback before it is used")
        try:
            checker.run(db, None, reason="before a run")
        except BudgetError:
            pass                                      # no money left for the test: the run goes on with the trusted feedback
    examples, bars = lessons(db, settings)
    previous = db.record(hospital["id"]) if options.get("only_pages") and options.get("keep_prior", True) else None
    record = run_packet(
        {"id": hospital["id"], "name": hospital["name"], "city": "", "state": hospital["state"], "stratum": hospital["setting"],
         "beds": hospital["beds"], "synthetic": False},
        files, settings, codebook, cost_model, decisions=db.decisions(hospital["id"]), progress=tell,
        examples=examples or None, thresholds=bars or None, gateway=gateway,
        only_pages=options.get("only_pages"), prior=previous and previous["findings_before_review"],
        audit_rates=audit_shares(db, settings) or None)
    if gateway.held:                                  # nothing is final yet: the pages are on their way as a batch
        tell(f"Sending {len(gateway.held)} pages as a batch")
        raise Waiting(gateway.submit_held())

    tell("Finding each quote on its page")
    for doc in record["documents"]:
        f = by_type.get(doc["doc_type"])
        doc["file_id"], doc["original"] = f["id"], f["filename"]
        info = json.loads(db.one("SELECT info FROM files WHERE id = ?", f["id"])["info"] or "{}")
        doc["has_images"], doc["kind"] = bool(info.get("images")), f["kind"]
        doc["page_info"] = {str(p["no"]): {k: p.get(k) for k in ("needs", "ocr", "tables")} for p in info.get("pages", [])}
    place(record, by_type)
    record["manifest"]["inputs"] = {"examples": sum(len(v) for v in examples.values()), "bars": bars,
                                    "only_pages": options.get("only_pages"), "coding_model": settings["routing"]["coding"]["model"],
                                    "stamp": options.get("stamp"), "batch": bool(options.get("batch"))}
    named = record.get("named_in_documents") or {}
    if named.get("name") and hospital["name"] == f"Hospital {hospital['id']}":     # nobody has named it yet
        db.run("UPDATE hospitals SET name = ?, state = CASE WHEN state = '' THEN ? ELSE state END WHERE id = ?",
               named["name"], (named.get("state") or "")[:2].upper(), hospital["id"])
        record["hospital"]["name"] = named["name"]
    return record


def gateway_for(db, run: dict, settings: dict, cost_model: dict) -> Gateway:
    """A gateway whose spending is written against this run."""
    gateway = Gateway(settings, cost_model)

    def spend(usd, task):
        model = config.billed_as(settings, task)
        db.run("INSERT INTO spend (at, run_id, hospital_id, task, model, usd) VALUES (?, ?, ?, ?, ?, ?)",
               time.time(), run["id"], run["hospital_id"], task, model, usd)
        db.run("UPDATE runs SET spent = spent + ? WHERE id = ?", usd, run["id"])
    gateway.on_spend = spend
    return gateway


PLACED = 2      # how quotes are placed on page pictures; 2 added pages that were read from their picture


def place(record: dict, by_type: dict, again: bool = False) -> None:
    """Add to every finding the boxes that mark its quote on the page picture.
    `again` also retries the findings that have no boxes yet, for records made before a way to place them existed."""
    saved = {}

    def words(doc_type):
        if doc_type not in saved:
            doc = by_type.get(doc_type)
            saved[doc_type] = ingest.positions(doc) if doc and doc["kind"] == "pdf" else None
        return saved[doc_type]

    for group in ("findings", "findings_before_review"):
        for f in record[group]:
            page = f.get("found_page") or f.get("page")
            if page and f["check"] != "not_found" and ("boxes" not in f or (again and not f["boxes"])):
                try:
                    pages = words(f["doc_type"])
                    f["boxes"] = pagereader.locate_in(pages[page - 1], f["quote"]) if pages and page <= len(pages) else []
                except Exception:
                    f["boxes"] = []
    record["manifest"]["placed"] = PLACED


def schedule_h_again(db, hospital_id: str, record: dict) -> dict:
    """A result made before Schedule H Parts II and III were read: read them now from the stored page text. Script only."""
    from commonthread.stages import schedule_h as reader
    form = next((d for d in record.get("documents", []) if d["doc_type"] == "990"), None)
    if form and record.get("schedule_h") is not None and "part2" not in record["schedule_h"]:
        fresh = reader.read_all(form["pages"])
        if fresh:
            record["schedule_h"] = {**record["schedule_h"], "part2": fresh["part2"], "part3": fresh["part3"]}
            db.save_record(hospital_id, record)
    return record


def place_again(db, hospital_id: str) -> dict | None:
    """Bring an older record up to date: place the quotes that could not be placed when it was made. No model is called."""
    record = db.record(hospital_id)
    if not record:
        return None
    place(record, {d["doc_type"]: d for d in documents_of(db, hospital_id)}, again=True)
    db.save_record(hospital_id, record)
    return record


def carry_decisions(db, hospital_id: str, before: dict, after: dict) -> dict:
    """A re-code replaces the findings on the pages it reads again. A decision follows its passage when the
    passage is found again: same document, page, domain and mechanism, and mostly the same words."""
    old = {f["key"]: f for f in before["findings_before_review"]}
    new = after["findings_before_review"]
    present, taken, carried, lost = {f["key"] for f in new}, set(), 0, 0
    words = lambda q: " ".join(q.lower().split())
    for row in db.all("SELECT id, finding_key, pass FROM decisions WHERE hospital_id = ?", hospital_id):
        if row["finding_key"] in present or row["finding_key"] not in old:
            continue
        was = old[row["finding_key"]]
        best, score = None, 0.0
        for f in new:
            if (f["key"], row["pass"]) in taken or f["key"] in old or any(f[k] != was[k] for k in ("doc_type", "page", "domain", "mechanism")):
                continue
            a, b = words(was["quote"]), words(f["quote"])
            ratio = 1.0 if a in b or b in a else SequenceMatcher(None, a, b).ratio()
            if ratio > score:
                best, score = f, ratio
        clash = best and db.one("SELECT 1 FROM decisions WHERE hospital_id = ? AND finding_key = ? AND pass = ?", hospital_id, best["key"], row["pass"])
        if best and score >= 0.6 and not clash:
            db.run("UPDATE decisions SET finding_key = ? WHERE id = ?", best["key"], row["id"])
            db.run("UPDATE notes SET finding_key = ? WHERE hospital_id = ? AND finding_key = ?", best["key"], hospital_id, row["finding_key"])
            taken.add((best["key"], row["pass"]))
            carried += 1
        else:
            lost += 1
    return {"carried": carried, "not_found_again": lost}


# ---------------------------------------------------------------------------------------------------
# One decision for identical passages
# ---------------------------------------------------------------------------------------------------
SAME_WORDS = 8          # a passage shorter than this is not copied to: a few words can mean different things in different places


def siblings(db, hospital_id: str) -> list[str]:
    """The other hospitals a decision may be shared with: the same health system, or a document held in common."""
    h = db.one("SELECT system_name FROM hospitals WHERE id = ?", hospital_id) or {}
    out = set()
    if (h.get("system_name") or "").strip():
        out |= {r["id"] for r in db.all("SELECT id FROM hospitals WHERE system_name = ? AND id != ?", h["system_name"], hospital_id)}
    out |= {r["hospital_id"] for r in db.all("SELECT DISTINCT b.hospital_id FROM documents a JOIN documents b ON b.file_id = a.file_id "
                                             "WHERE a.hospital_id = ? AND b.hospital_id != ?", hospital_id, hospital_id)}
    return sorted(out)


def _same_passage(a: dict, b: dict) -> bool:
    """Strict on purpose. The same words letter for letter, a full sentence's worth of them, found on the page in both
    places, in the same kind of document, given the same code by the model, with the same speaker."""
    bare = lambda q: "".join(c for c in q.lower() if c.isalnum())
    return (len(a["quote"].split()) >= SAME_WORDS and bare(a["quote"]) == bare(b["quote"])
            and all(a.get(k) == b.get(k) for k in ("doc_type", "domain", "mechanism", "speaker"))
            and a["check"] in ("exact", "normalised") and b["check"] in ("exact", "normalised"))


def decisions_with_copies(db, hospital_id: str, record: dict) -> dict:
    """This hospital's own decisions, and for each undecided passage the decision made on an identical passage in the
    same hospital or a sister hospital. Nothing is copied when people decided the identical passages differently."""
    own = db.decisions(hospital_id)
    if not config.features(db)["repeat_decisions"]:
        return own
    by_key = {f["key"]: f for f in record["findings_before_review"]}
    name = (db.one("SELECT name FROM hospitals WHERE id = ?", hospital_id) or {}).get("name", hospital_id)
    sources = [(by_key[k], d, hospital_id, name) for k, d in own.items() if k in by_key]
    for other in siblings(db, hospital_id):
        theirs, rec = db.decisions(other), db.record(other)
        if theirs and rec:
            there = {f["key"]: f for f in rec["findings_before_review"]}
            sources += [(there[k], d, other, rec["hospital"]["name"]) for k, d in theirs.items() if k in there]
    out = dict(own)
    for f in record["findings_before_review"]:
        if f["key"] in own:
            continue
        same = [s for s in sources if _same_passage(s[0], f)]
        if same and len({(d["decision"], d.get("domain"), d.get("mechanism")) for _, d, _, _ in same}) == 1:
            src, d, hid, hname = min(same, key=lambda s: s[1].get("at", 0))
            out[f["key"]] = {**{k: v for k, v in d.items() if k != "via"},
                             "copied_from": {"hospital_id": hid, "hospital": hname, "doc_type": src["doc_type"], "page": src.get("page"), "key": src["key"]}}
    return out


# ---------------------------------------------------------------------------------------------------
# The blind check: a random share of the passages the AI accepted and of those it rejected, mixed into
# Review and shown without the AI's label. The reviewer classifies each one and is not told where it came from.
# ---------------------------------------------------------------------------------------------------
def ai_rejected(record: dict) -> list[dict]:
    """Passages the AI read and turned down: withdrawn when a checker argued against them, or rated below the minimum
    it reports. Records made before the pipeline kept the second kind have the first only."""
    if record.get("ai_rejected") is not None:
        return record["ai_rejected"]
    return [{**w, "why": "withdrawn", "key": feedback.finding_key(w)} for w in record.get("withdrawn", []) if w.get("quote") and w.get("domain")]


def _order(hospital_id: str, key: str) -> str:
    return hashlib.sha256((config.secret() + hospital_id + key).encode()).hexdigest()


def blind_keys(db, hospital_id: str, record: dict) -> dict[str, str]:
    """Which passages of this hospital are in the blind check, and where each came from: "accepted" or "rejected"
    ("unsure" for passages classified this way before the blind check existed). The choice is fixed by a hash, so it does
    not change between visits, and nothing on the page tells the reviewer which kind a passage is."""
    done = {r["finding_key"]: r["source"] for r in db.all("SELECT finding_key, source FROM blind WHERE hospital_id = ?", hospital_id)}
    if not config.features(db)["blind_check"]:
        return done
    decided = set(db.decisions(hospital_id))
    accepted = {f["key"] for f in record["findings_before_review"] if f["route"] == "accept" and f.get("audit") and f["key"] not in decided}
    rate = config.pipeline_config(db)[0]["review"]["audit_sample_rate"]
    pool = sorted((r for r in ai_rejected(record) if r.get("check", "exact") != "not_found"), key=lambda r: _order(hospital_id, r["key"]))
    rejected = {r["key"] for r in pool[:max(1, round(rate * len(pool)))]} if pool else set()
    return {**{k: "accepted" for k in accepted}, **{k: "rejected" for k in rejected}, **done}


HIDDEN = {"domain": "", "mechanism": "", "activity": "none", "note": "", "reasons": [], "meaning_supported": None, "meaning_reason": "",
          "confidence": 0, "score": 0, "audit": False, "label_only": False, "meaning": "", "fit": "", "against": "", "score_why": ""}


def explain_scores(record: dict) -> dict:
    """A run made before scores carried their working gets it now: the steps from the AI's confidence to the score are
    arithmetic on what the record already holds, so they can be shown for any run. The AI's own reason cannot be added
    afterwards; such a finding shows its note instead."""
    for key in ("findings", "findings_before_review"):
        for f in record.get(key, []):
            if "score_why" not in f and f.get("check") in routing.CHECK_WEIGHT and "threshold" in f and "route" in f:
                f["score_why"] = routing.score_steps(f, f["score"], f["threshold"], f["route"] == "accept")
    return record


def for_review(db, hospital_id: str, record: dict) -> dict:
    """The record as the web app is given it. On the passages in the blind check the AI's label is left out, and the
    AI-rejected passages in the check are added as `blind_rejected`, so Review can mix them in."""
    keys = blind_keys(db, hospital_id, record)
    if not keys:
        record["blind_rejected"] = []
        return record
    chosen = {r["finding_key"]: r for r in db.all("SELECT * FROM blind WHERE hospital_id = ?", hospital_id)}

    def hide(f: dict, decided: bool) -> dict:
        if f.get("key") not in keys or f.get("rescued"):
            return f
        g = {**{k: v for k, v in f.items() if k not in ("second_look", "argued", "settled_by", "above")}, **HIDDEN,
             "blind": "done" if f["key"] in chosen else "open"}
        if decided and f["key"] in chosen and chosen[f["key"]]["domain"]:
            g["domain"], g["mechanism"] = chosen[f["key"]]["domain"], chosen[f["key"]]["mechanism"]          # what the person chose
        return g
    record["findings"] = [hide(f, True) for f in record["findings"]]
    record["findings_before_review"] = [hide(f, False) for f in record["findings_before_review"]]
    record["blind_rejected"] = [
        {"key": r["key"], "doc_type": r["doc_type"], "page": r.get("page"), "found_page": r.get("found_page") or r.get("page"), "quote": r["quote"],
         "boxes": r.get("boxes"), "check": r.get("check", "exact"), "blind": "done" if r["key"] in chosen else "open",
         "domain": (chosen.get(r["key"]) or {}).get("domain") or "", "mechanism": (chosen.get(r["key"]) or {}).get("mechanism") or "",
         "reviewer": (chosen.get(r["key"]) or {}).get("reviewer")}
        for r in ai_rejected(record) if keys.get(r["key"]) == "rejected"]
    record.pop("withdrawn", None)                       # the AI's label of a rejected passage is not sent while it is in the check
    return record


def rescued(db, hospital_id: str, record: dict) -> list[dict]:
    """AI-rejected passages a person classified as findings in the blind check. They join the results as findings
    a person decided."""
    rows = db.all("SELECT b.*, u.name AS who FROM blind b LEFT JOIN users u ON u.id = b.reviewer WHERE b.hospital_id = ? AND b.source = 'rejected' AND b.domain IS NOT NULL", hospital_id)
    pool = {r["key"]: r for r in ai_rejected(record)}
    out = []
    for row in rows:
        r = pool.get(row["finding_key"])
        if not r:
            continue
        out.append({"id": f"{r['doc_type']}-rescued-{row['finding_key'][:8]}", "doc_type": r["doc_type"], "page": r.get("page"), "found_page": r.get("found_page") or r.get("page"),
                    "quote": r["quote"], "check": r.get("check", "exact"), "boxes": r.get("boxes"), "ocr": False, "flags": [], "activity": "none", "note": "",
                    "domain": row["domain"], "mechanism": row["mechanism"], "confidence": r.get("confidence", 0), "score": 0, "threshold": 0,
                    "reasons": ["Rejected by the AI, classified as a finding by a person"], "audit": False, "label_only": False, "model": r.get("model", ""),
                    "route": "review", "final": "accepted", "reviewed": True, "decision": "edit", "reviewer": row["who"] or "", "review_note": "",
                    "held_out": False, "key": row["finding_key"], "rescued": True})
    return out


# ---------------------------------------------------------------------------------------------------
# The second review: passages a first reviewer decided, sent on to a second reviewer who sees neither
# the first decision nor the AI's answer
# ---------------------------------------------------------------------------------------------------
def blind_decided(db, hospital_id: str) -> set[str]:
    """Passages a first reviewer classified without the AI's label."""
    return {r["finding_key"] for r in db.all("SELECT finding_key FROM blind WHERE hospital_id = ?", hospital_id)}


def choose_second(db, share: float, hospital_id: str | None, user: dict) -> int:
    """Send a random share of the decided passages that are not chosen yet. Returns how many were chosen."""
    hospitals = [hospital_id] if hospital_id else [r["hospital_id"] for r in db.all("SELECT hospital_id FROM records")]
    chosen = {(r["hospital_id"], r["finding_key"]) for r in db.all("SELECT hospital_id, finding_key FROM second_review")}
    pool = [(h, k) for h in hospitals for k in sorted(set(db.decisions(h, 1)) | blind_decided(db, h)) if (h, k) not in chosen]
    picked = random.sample(pool, min(len(pool), max(1, round(share * len(pool))))) if pool else []
    now = time.time()
    for h, k in picked:
        db.run("INSERT OR IGNORE INTO second_review (hospital_id, finding_key, chosen_by, at, how) VALUES (?, ?, ?, ?, 'random')", h, k, user["id"], now)
    return len(picked)


def second_queue(db) -> list[dict]:
    """Every chosen passage, on its page, with no decision and no AI answer: what the second reviewer works from."""
    out, records = [], {}
    for row in db.all("SELECT s.*, h.name AS hospital FROM second_review s JOIN hospitals h ON h.id = s.hospital_id ORDER BY s.at, s.hospital_id"):
        hid = row["hospital_id"]
        if hid not in records:
            records[hid] = db.record(hid) or {}
        r = records[hid]
        f = next((x for x in r.get("findings_before_review", []) + ai_rejected(r) if x.get("key") == row["finding_key"]), None)
        if not f:
            continue
        page_no = f.get("found_page") or f.get("page")
        doc = next((d for d in r.get("documents", []) if d["doc_type"] == f["doc_type"]), {})
        page = next((p for p in doc.get("pages", []) if p["no"] == page_no), {})
        mine = db.decisions(hid, 2).get(row["finding_key"])
        out.append({"hospital_id": hid, "hospital": row["hospital"], "key": row["finding_key"], "doc_type": f["doc_type"], "page": page_no,
                    "quote": f.get("quote", ""), "boxes": f.get("boxes"), "check": f.get("check", "exact"),
                    "doc": {k: doc.get(k) for k in ("file_id", "has_images", "doc_type", "original", "kind")},
                    "text": page.get("text", ""), "part": page.get("part"), "mine": mine})
    return out


def apply_decisions(db, hospital_id: str) -> dict | None:
    """Re-apply every saved decision to the stored findings. No model is called."""
    record = db.record(hospital_id)
    if not record:
        return None
    settings, _ = config.pipeline_config(db)
    review = settings["review"]
    decided = feedback.record_decisions(record["findings_before_review"], decisions_with_copies(db, hospital_id, record), review["held_out_share"])
    bars = feedback.calibrate_thresholds(decided, review["target_precision"], review["auto_accept_threshold"], min_reviewed=3)
    decided = decided + rescued(db, hospital_id, record)
    record["findings"] = decided
    again = routing.route(record["findings_before_review"], bars, review["auto_accept_threshold"], review["audit_sample_rate"],
                          [t["label"] for t in record["threads"]])
    record["learning"] = {"examples": feedback.example_bank(decided), "thresholds": bars, "metrics": feedback.metrics(decided),
                          "review_before": sum(f["route"] == "review" for f in decided),
                          "review_after": sum(f["route"] == "review" for f in again)}
    record["codes_applied"] = outputs.codes_applied(decided, db.codebook(record["manifest"]["codebook_version"]) or db.codebook())
    record["manifest"]["reviewer"] = "human" if any(f.get("reviewed") for f in decided) else "none yet"
    db.save_record(hospital_id, record)
    return record


# ---------------------------------------------------------------------------------------------------
# Alerts
# ---------------------------------------------------------------------------------------------------
ALERT_KEYS = ("slack_webhook", "smtp_host", "smtp_port", "smtp_user", "email_from", "email_to", "on_finish", "on_admin",
              "problem_people", "problem_extra", "finish_people", "finish_extra", "admin_people", "admin_extra")
# problem: a run failed or stopped at the spending cap (always sent). finish: things for reviewers after a run (on_finish).
# admin: things for administrators after a run (on_admin, off by default).
ALERT_KINDS = ("problem", "finish", "admin")
SWITCH = {"finish": "on_finish", "admin": "on_admin"}


def _addresses(text: str) -> list[str]:
    return [a for a in re.split(r"[\s,;]+", text or "") if "@" in a]


def recipients(db, kind: str) -> list[str]:
    """Who is emailed for this kind of alert: the people ticked for it, at their current address, and any other
    addresses typed in. A test goes to both lists. Settings saved before there were two lists had one box for both."""
    cfg = db.setting("alerts", {}) or {}
    if kind == "test":
        every = [a for k in ALERT_KINDS if k == "problem" or cfg.get(SWITCH[k]) for a in recipients(db, k)]
        return [a for n, a in enumerate(every) if a.lower() not in {b.lower() for b in every[:n]}]
    people, extra = cfg.get(f"{kind}_people"), cfg.get(f"{kind}_extra")
    if people is None and extra is None:
        people, extra = [], ("" if kind == "admin" else cfg.get("email_to", ""))
    ids = [int(i) for i in people or [] if str(i).isdigit()]
    found = [r["email"] for r in db.all(f"SELECT email FROM users WHERE id IN ({','.join('?' * len(ids))}) ORDER BY id", *ids)] if ids else []
    out = []
    for a in found + _addresses(extra):
        if a.lower() not in {b.lower() for b in out}:
            out.append(a)
    return out


def send(db, m: dict) -> dict:
    """Send one of the agreed messages (messages.py): formatted email to the list for its kind, and a Slack post."""
    return alert(db, m["subject"], messages.as_text(m), kind=m["kind"], html_body=messages.as_html(m), slack=messages.as_slack(m))


def after_run(db, job: dict, name: str, record: dict) -> None:
    """The optional alerts when a run finishes: things for reviewers, and things for administrators."""
    cfg = db.setting("alerts", {}) or {}
    if not (cfg.get("on_finish") or cfg.get("on_admin")):
        return
    hid, run = job["hospital_id"], db.one("SELECT * FROM runs WHERE id = ?", job["id"])
    found = record.get("findings", [])
    waiting = sum(1 for f in found if f.get("final") == "pending")
    accepted = sum(1 for f in found if f.get("final") == "accepted" and not f.get("reviewed"))
    candidates = (record.get("codebook") or {}).get("candidates") or []
    if cfg.get("on_finish"):
        try:
            blind = len(blind_keys(db, hid, record)) if record.get("findings_before_review") is not None else 0
        except Exception:
            blind = 0
        send(db, messages.run_finished(name, hid, run, len(found), accepted, waiting, blind, candidates))
    if cfg.get("on_admin"):
        sh = record.get("schedule_h") or {}
        total = next((c for c in sh.get("checks", []) if c.get("line") == "7k" and not c.get("ok")), None)
        spending = (total["expected"], total["found"]) if total and sh.get("reconciles") is False else None
        gaps = [t.get("label") or "a need" for t in record.get("threads", []) if t.get("status") in ("no_strategy", "not_addressed_no_reason")]
        checklist = record.get("checklist") or {}
        missing = [c.get("label") or c.get("id", "") for c in checklist.get("chna", []) + checklist.get("is", []) if c.get("found") is False]
        from . import checker
        last = checker.state(db).get("last") or {}
        send(db, messages.admin_tasks(name, hid, run, run["spent"], spent_all(db), db.setting("cap_usd"), candidates, spending, gaps,
                                      missing, last.get("verdict") == "held_back"))


def spent_all(db) -> float:
    return float(db.one("SELECT COALESCE(SUM(usd), 0) AS s FROM spend")["s"])


def alert(db, subject: str, body: str, kind: str = "problem", html_body: str = "", slack: str = "") -> dict:
    """Send to Slack and by email, as set up in the app. Slack gets every alert; email goes to the list for this kind.
    Returns what was sent, and any error, for the caller to show."""
    import os
    cfg, out = db.setting("alerts", {}) or {}, {}
    to = recipients(db, kind)
    if cfg.get("slack_webhook"):
        try:
            data = json.dumps({"text": slack or f"*{subject}*\n{body}"}).encode("utf-8")
            urllib.request.urlopen(urllib.request.Request(cfg["slack_webhook"], data=data, headers={"Content-Type": "application/json"}), timeout=15)
            out["slack"] = "sent"
        except Exception as exc:
            out["slack"] = f"failed: {exc}"
    if cfg.get("smtp_host") and to:
        try:
            message = EmailMessage()
            message["Subject"], message["From"], message["To"] = subject, cfg.get("email_from") or cfg.get("smtp_user", ""), ", ".join(to)
            message.set_content(body)
            if html_body:
                message.add_alternative(html_body, subtype="html")
            with smtplib.SMTP(cfg["smtp_host"], int(cfg.get("smtp_port") or 587), timeout=20) as server:
                server.starttls()
                if cfg.get("smtp_user"):
                    server.login(cfg["smtp_user"], os.environ.get("CT_SMTP_PASSWORD", ""))
                server.send_message(message)
            out["email"] = f"sent to {', '.join(to)}"
        except Exception as exc:
            out["email"] = f"failed: {exc}"
    return out


# ---------------------------------------------------------------------------------------------------
# The worker
# ---------------------------------------------------------------------------------------------------
class Worker(threading.Thread):
    def __init__(self, db):
        super().__init__(daemon=True, name="runs")
        self.db, self.wake, self.stopping = db, threading.Event(), set()

    def resume(self) -> int:
        """Runs cut off by a restart go back in the queue. Their saved answers make the second pass cheap."""
        cut = self.db.all("SELECT id FROM runs WHERE status = 'running'")
        for r in cut:
            self.db.run("UPDATE runs SET status = 'queued', stage = 'Resuming after a restart' WHERE id = ?", r["id"])
        return len(cut)

    def queue(self, hospital_id: str, user: dict | None, kind: str = "main", options: dict | None = None) -> int:
        waiting = self.db.one("SELECT id FROM runs WHERE hospital_id = ? AND kind = ? AND status IN ('queued', 'running', 'waiting')", hospital_id, kind)
        if waiting:
            return waiting["id"]
        options = dict(options or {})
        if kind == "main" and "batch" not in options and config.features(self.db)["batch"]:
            options["batch"] = True
        rid = self.db.run("INSERT INTO runs (hospital_id, kind, status, stage, queued, by, options) VALUES (?, ?, 'queued', 'Waiting', ?, ?, ?)",
                          hospital_id, kind, time.time(), user and user["id"], json.dumps(options or {}))
        self.wake.set()
        return rid

    def stop(self, run_id: int) -> None:
        self.stopping.add(run_id)
        self.db.run("UPDATE runs SET status = 'stopped', stage = 'Stopped', finished = ? WHERE id = ? AND status IN ('queued', 'waiting')", time.time(), run_id)

    def run(self) -> None:
        looked = 0.0
        while True:
            if time.time() - looked >= (1 if config.MOCK else BATCH_POLL):
                looked = time.time()
                try:
                    self.check_waiting()
                except Exception:                     # a batch that cannot be asked about now is asked about again later
                    pass
            job = self.db.one("SELECT * FROM runs WHERE status = 'queued' ORDER BY queued LIMIT 1")
            if not job:
                self.wake.wait(timeout=2)
                self.wake.clear()
                continue
            self.one(job)

    def check_waiting(self) -> int:
        """Look at every batch that is out. One that is back has its answers stored, and its run goes on."""
        back = 0
        for job in self.db.all("SELECT * FROM runs WHERE status = 'waiting' ORDER BY id"):
            options = json.loads(job["options"] or "{}")
            batch = options.get("batch_out")
            try:
                settings, cost_model = config.pipeline_config(self.db, options.get("coding_model"), batch=True)
                gateway = gateway_for(self.db, job, settings, cost_model)
                if batch and not gateway.batch_done(batch):
                    continue
                got = gateway.collect(batch) if batch else {"answered": 0, "asked": 0, "usd": 0}
            except Exception as exc:
                self.db.run("UPDATE runs SET status = 'failed', stage = 'The batch could not be collected', error = ?, finished = ? WHERE id = ?",
                            f"{type(exc).__name__}: {exc}", time.time(), job["id"])
                continue
            options.pop("batch_out", None)
            options["batch_done"] = True               # what the batch did not answer is asked directly on the next pass
            self.db.run("UPDATE runs SET status = 'queued', stage = ?, options = ? WHERE id = ?",
                        f"The batch is back: {got['answered']} of {got['asked']} pages answered", json.dumps(options), job["id"])
            self.db.log(None, "batch collected", job["hospital_id"], run=job["id"], **got)
            back += 1
        if back:
            self.wake.set()
        return back

    def one(self, job: dict) -> None:
        db = self.db
        db.run("UPDATE runs SET status = 'running', started = ?, codebook_version = ?, error = '' WHERE id = ?",
               time.time(), (db.codebook() or {}).get("version"), job["id"])
        name = (db.one("SELECT name FROM hospitals WHERE id = ?", job["hospital_id"]) or {}).get("name", job["hospital_id"])
        try:
            before = db.record(job["hospital_id"]) if job["kind"] == "main" else None
            record = execute(db, job, lambda: job["id"] in self.stopping)
            db.save_record(job["hospital_id"], record, kind=job["kind"], run_id=job["id"])
            if before and db.one("SELECT 1 FROM decisions WHERE hospital_id = ?", job["hospital_id"]):
                moved = carry_decisions(db, job["hospital_id"], before, record)
                if moved["carried"] or moved["not_found_again"]:
                    db.log(None, "decisions carried over a new run", job["hospital_id"], **moved)
            if job["kind"] == "main" and any(db.one("SELECT 1 FROM decisions WHERE hospital_id = ?", h) for h in [job["hospital_id"], *siblings(db, job["hospital_id"])]):
                record = apply_decisions(db, job["hospital_id"]) or record       # its own decisions, and those made on identical passages elsewhere
            db.run("UPDATE runs SET status = 'done', stage = 'Finished', finished = ?, models = ? WHERE id = ?", time.time(),
                   json.dumps({k: v["model"] for k, v in record["manifest"]["routing"].items()}), job["id"])
            db.log(None, "run finished", job["hospital_id"], run=job["id"], kind=job["kind"], findings=len(record["findings"]))
            after_run(db, job, name, record)
        except Waiting as out:
            options = {**json.loads(job["options"] or "{}"), "batch_out": out.batch}
            db.run("UPDATE runs SET status = 'waiting', stage = ?, options = ? WHERE id = ?",
                   f"Waiting for the batch: {len(out.batch['requests'])} pages at half price", json.dumps(options), job["id"])
            db.log(None, "batch sent", job["hospital_id"], run=job["id"], pages=len(out.batch["requests"]), batch=out.batch["id"])
        except Stopped:
            db.run("UPDATE runs SET status = 'stopped', stage = 'Stopped by a person', finished = ? WHERE id = ?", time.time(), job["id"])
        except BudgetError as stop:
            stage = db.one("SELECT stage FROM runs WHERE id = ?", job["id"])["stage"]
            db.run("UPDATE runs SET status = 'failed', stage = 'Stopped at the spending cap', error = ?, finished = ? WHERE id = ?", str(stop), time.time(), job["id"])
            up_to = re.search(r"up to \$(\d+(?:\.\d+)?)", str(stop))
            send(db, messages.cap_stop(name, job["hospital_id"], db.one("SELECT * FROM runs WHERE id = ?", job["id"]), stage,
                                       db.setting("cap_usd"), spent_all(db), float(up_to.group(1)) if up_to else None))
        except Exception as exc:
            stage = db.one("SELECT stage FROM runs WHERE id = ?", job["id"])["stage"]
            db.run("UPDATE runs SET status = 'failed', stage = 'Failed', error = ?, finished = ? WHERE id = ?",
                   f"{type(exc).__name__}: {exc}", time.time(), job["id"])
            db.log(None, "run failed", job["hospital_id"], run=job["id"], error=str(exc), trace=traceback.format_exc()[-1500:])
            run = db.one("SELECT * FROM runs WHERE id = ?", job["id"])
            send(db, messages.run_failed(name, job["hospital_id"], run, stage, run["spent"], f"{type(exc).__name__}: {exc}"))
        finally:
            self.stopping.discard(job["id"])


def sample_pages(record: dict, count: int, seed: int = 7) -> dict:
    """A fixed random sample of the pages that were read, for a comparison run."""
    pool = [(d["doc_type"], p["no"]) for d in record["documents"] if d["doc_type"] != "990" for p in d["pages"] if p["decision"] == "KEEP"]
    chosen = random.Random(seed).sample(pool, min(count, len(pool)))
    out: dict = {}
    for doc_type, no in sorted(chosen):
        out.setdefault(doc_type, []).append(no)
    return out
