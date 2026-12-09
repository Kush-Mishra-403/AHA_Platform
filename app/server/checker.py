"""The feedback checker: new review feedback reaches the AI only after it is tested.

New decisions wait. When feedback is waiting, the checker takes a sample of passages people have already decided but
that the AI never learns from (the held-out share), and classifies their pages twice: with the trusted worked examples,
and with the new feedback added. Each answer is marked right or wrong against the person's decision. If the new
feedback does at least as well, it is merged and the AI is given it from then on. If it does worse, it is held back:
an administrator can use it anyway, or delete the change that caused it in the change log.

The check runs by itself at the start of a run when feedback is waiting, or when an administrator asks.
"""
from __future__ import annotations

import json
import random
import time

from . import config, features, jobs            # config first: it puts the pipeline on the path
from commonthread.stages import coding, feedback  # noqa: E402

SAMPLE = 12          # held-out passages tested each time
FEWEST = 4           # below this the check cannot judge, and the feedback is merged with that said
TOLERANCE = 0.05     # the new feedback may score this much lower and still pass: one passage in twenty


def on(db) -> bool:
    return bool(config.features(db).get("feedback_check"))


def trusted_at(db) -> float:
    """Feedback up to this moment is trusted. The first time, everything already decided is trusted."""
    point = db.setting("lessons_trusted")
    if not point:
        point = {"at": time.time()}
        db.set_setting("lessons_trusted", point)
    return point["at"]


def pending(db) -> set[tuple[str, str]]:
    """Review decisions made since the last check that passed. Empty when the checker is off."""
    if not on(db):
        return set()
    at = trusted_at(db)
    out = {(r["hospital_id"], r["finding_key"]) for r in db.all("SELECT hospital_id, finding_key FROM decisions WHERE pass = 1 AND at > ?", at)}
    out |= {(r["hospital_id"], r["finding_key"]) for r in db.all("SELECT hospital_id, finding_key FROM blind WHERE at > ?", at)}
    return out


def verdict(trusted: float, candidate: float, tested: int) -> str:
    if tested < FEWEST:
        return "too_few"
    return "merged" if candidate >= trusted - TOLERANCE else "held_back"


def _overlap(a: str, b: str) -> float:
    x, y = set(a.lower().split()), set(b.lower().split())
    return len(x & y) / max(1, min(len(x), len(y)))


def _right(person: dict, rows: list[dict]) -> bool:
    """Did the AI's answer on this page agree with what the person decided about this passage?"""
    near = [r for r in rows if _overlap(person["quote"], r.get("quote", "")) >= 0.5]
    if person["final"] == "rejected":
        return not any(r["domain"] == person["domain"] for r in near)
    return any(r["domain"] == person["domain"] and r["mechanism"] == person["mechanism"] for r in near)


def run(db, user: dict | None = None, reason: str = "asked") -> dict:
    """Test the waiting feedback, and merge it or hold it back. Returns what was found."""
    waiting = pending(db)
    if not waiting:
        return {"verdict": "nothing", "pending": 0}
    skip = jobs.not_lessons(db)                     # removed in the change log, or from before a restore, and now the waiting ones
    resting = skip - waiting
    everyone = [(r["hospital_id"], json.loads(r["record"])) for r in db.all("SELECT hospital_id, record FROM records WHERE kind = 'main'")]
    decided = [(hid, f) for hid, rec in everyone for f in rec["findings"] if f.get("reviewed")]
    trusted = [f for hid, f in decided if (hid, f.get("key")) not in skip]
    candidate = [f for hid, f in decided if (hid, f.get("key")) not in resting]
    ex_trusted, ex_candidate = feedback.example_bank(trusted), feedback.example_bank(candidate)
    started = time.time()

    if ex_trusted == ex_candidate:                  # the new decisions do not change what the AI is shown: nothing to test
        result = {"verdict": "merged", "tested": 0, "trusted_score": None, "candidate_score": None, "usd": 0.0,
                  "note": "The new decisions do not change the worked examples the AI is shown, so there was nothing to test."}
    else:
        held = [(hid, f, rec) for hid, rec in everyone for f in rec["findings"] if f.get("held_out") and f.get("reviewed") and f.get("check") != "not_found"]
        random.Random(len(held)).shuffle(held)
        held = held[:SAMPLE]
        gateway, settings, spent = features._gateway(db)
        settings = {**settings, "mode": "page"}
        book = db.codebook()
        scores = {"trusted": 0, "candidate": 0}
        for hid, person, rec in held:
            page_no = person.get("found_page") or person.get("page")
            doc = next((d for d in rec["documents"] if d["doc_type"] == person["doc_type"]), None)
            page = next((p for p in (doc or {}).get("pages", []) if p["no"] == page_no), None)
            if not page:
                continue
            one = {"doc_type": person["doc_type"], "pages": [{"no": page_no, "text": page["text"], "decision": "KEEP"}]}
            for arm, ex in (("trusted", ex_trusted), ("candidate", ex_candidate)):
                rows = coding.code_document(one, gateway, book, settings, examples=ex)["findings"]
                scores[arm] += _right(person, rows)
        n = len(held)
        result = {"verdict": verdict(scores["trusted"] / max(1, n), scores["candidate"] / max(1, n), n), "tested": n,
                  "trusted_score": round(scores["trusted"] / n, 3) if n else None, "candidate_score": round(scores["candidate"] / n, 3) if n else None,
                  "usd": round(sum(spent), 4), "note": ""}
        if result["verdict"] == "too_few":
            result["note"] = f"Only {n} held-out passages could be tested, too few to judge. The feedback was merged; the check will judge once more passages are decided."

    if result["verdict"] in ("merged", "too_few"):
        db.set_setting("lessons_trusted", {"at": started})
    db.run("INSERT INTO feedback_checks (at, by, reason, pending, tested, trusted_score, candidate_score, verdict, usd, note) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
           time.time(), (user or {}).get("id"), reason, len(waiting), result["tested"], result["trusted_score"], result["candidate_score"],
           result["verdict"], result["usd"], result["note"])
    db.log(user, "feedback checked", "", verdict=result["verdict"], pending=len(waiting), tested=result["tested"], usd=result["usd"])
    return {**result, "pending": len(waiting)}


def use_anyway(db, user: dict) -> dict:
    """An administrator accepts feedback the check held back."""
    db.set_setting("lessons_trusted", {"at": time.time()})
    db.run("INSERT INTO feedback_checks (at, by, reason, pending, tested, verdict, usd, note) VALUES (?, ?, 'override', ?, 0, 'used_anyway', 0, ?)",
           time.time(), user["id"], len(pending(db)), "An administrator used the waiting feedback without a passing check.")
    db.log(user, "feedback used without a check", "")
    return {"ok": True}


def state(db) -> dict:
    last = db.one("SELECT c.*, u.name AS who FROM feedback_checks c LEFT JOIN users u ON u.id = c.by ORDER BY c.at DESC LIMIT 1")
    return {"on": on(db), "pending": len(pending(db)), "last": last,
            "history": db.all("SELECT at, reason, pending, tested, trusted_score, candidate_score, verdict, usd FROM feedback_checks ORDER BY at DESC LIMIT 10")}
