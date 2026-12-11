"""The live version's web server: the API the web app talks to, and the web app's own files.

Run it with `python -m app.server` from the repository root.
"""
from __future__ import annotations

import hashlib
import io
import json
import time
from functools import wraps
from pathlib import Path

from flask import Flask, Response, abort, jsonify, request, send_file, send_from_directory, session
from werkzeug.security import check_password_hash, generate_password_hash

from . import checker, report, config, features, ingest, insights, jobs, messages
from .db import DB
from commonthread.ledger import BudgetError
from commonthread.stages import coding


def create_app(data_dir: Path | None = None, start_worker: bool = True) -> Flask:
    if data_dir:
        config.DATA = Path(data_dir)
        config.FILES, config.PAGES, config.TEXT, config.STATE = (config.DATA / n for n in ("files", "pages", "text", "state"))
    config.ensure_dirs()
    db = DB(config.DATA / "app.db")
    if not db.codebook():                             # a new installation starts from the team's codebook
        db.save_codebook(config.starting_codebook(), "Starting codebook: the exercise's codes and the pilot's proposed additions", None)
    worker = jobs.Worker(db)
    resumed = worker.resume()
    if start_worker:
        worker.start()

    app = Flask(__name__, static_folder=None)
    app.secret_key = config.secret()
    app.config.update(MAX_CONTENT_LENGTH=600 * 1024 * 1024, SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                      SESSION_COOKIE_SECURE=config.HTTPS, PERMANENT_SESSION_LIFETIME=60 * 60 * 24 * 14)
    app.db, app.worker = db, worker
    ROLES = ("admin", "reviewer", "second")

    # ---------------------------------------------------------------- who is asking
    def me() -> dict | None:
        uid = session.get("user")
        return db.one("SELECT id, name, email, role FROM users WHERE id = ?", uid) if uid else None

    # Three roles. An administrator does everything. A reviewer reviews, reads the codebook and searches.
    # A second reviewer sees only the passages chosen for a second review, and the codebook.
    def signed_in(admin: bool = False, second: bool = False):
        def wrap(fn):
            @wraps(fn)
            def inner(*a, **k):
                user = me()
                if not user:
                    return jsonify(error="Sign in first."), 401
                if admin and user["role"] != "admin":
                    return jsonify(error="Only an administrator can do this."), 403
                if user["role"] == "second" and not second:
                    return jsonify(error="A second reviewer sees only the passages chosen for a second review."), 403
                return fn(user, *a, **k)
            return inner
        return wrap

    def body() -> dict:
        return request.get_json(silent=True) or {}

    @app.errorhandler(ingest.Refused)
    def refused(e):
        return jsonify(error=str(e)), 400

    @app.errorhandler(BudgetError)
    def over_cap(e):
        return jsonify(error=str(e)), 402

    @app.errorhandler(413)
    def too_large(e):
        return jsonify(error="The upload is too large. Send fewer files at a time."), 413

    # ---------------------------------------------------------------- sign in (Y)
    def hashed(password: str) -> str:
        try:
            return generate_password_hash(password)
        except Exception:                             # inside a web page there is no hashing library; the mock has no passwords
            return "unusable"

    @app.get("/api/me")
    def api_me():
        if config.MOCK and not me():                  # the mock has no passwords: it opens as the first administrator
            first = db.one("SELECT id FROM users WHERE role = 'admin' ORDER BY id LIMIT 1")
            if first:
                session.permanent, session["user"] = True, first["id"]
        return jsonify(user=me(), setup_needed=db.one("SELECT COUNT(*) AS n FROM users")["n"] == 0, has_key=config.has_key(),
                       resumed=resumed, models=config.MODELS, mock=config.MOCK, standalone=config.STANDALONE,
                       people=db.all("SELECT id, name, role FROM users ORDER BY id") if config.MOCK else [])

    @app.post("/api/setup")
    def api_setup():
        if db.one("SELECT COUNT(*) AS n FROM users")["n"]:
            return jsonify(error="An administrator already exists. Sign in instead."), 400
        b = body()
        if not (b.get("name") and b.get("email") and len(b.get("password", "")) >= 8):
            return jsonify(error="Give a name, an email address and a password of at least 8 characters."), 400
        uid = db.run("INSERT INTO users (name, email, role, pass_hash, created) VALUES (?, ?, 'admin', ?, ?)",
                     b["name"].strip(), b["email"].strip().lower(), hashed(b["password"]), time.time())
        session.permanent, session["user"] = True, uid
        db.log(me(), "first administrator created")
        return jsonify(user=me())

    @app.post("/api/login")
    def api_login():
        b = body()
        if config.MOCK and b.get("user_id"):          # the mock: switch reviewer without a password
            if not db.one("SELECT id FROM users WHERE id = ?", b["user_id"]):
                return jsonify(error="No such person."), 404
            session.permanent, session["user"] = True, int(b["user_id"])
            return jsonify(user=me())
        user = db.one("SELECT * FROM users WHERE email = ?", (b.get("email") or "").strip().lower())
        if not user or not check_password_hash(user["pass_hash"], b.get("password") or ""):
            return jsonify(error="That email address and password do not match."), 401
        session.permanent, session["user"] = True, user["id"]
        return jsonify(user=me())

    @app.post("/api/logout")
    def api_logout():
        session.clear()
        return jsonify(ok=True)

    @app.get("/api/users")
    @signed_in()
    def users(user):
        return jsonify(db.all("SELECT id, name, email, role, created FROM users ORDER BY created"))

    @app.post("/api/users")
    @signed_in(admin=True)
    def add_user(user):
        b = body()
        if not (b.get("name") and b.get("email") and len(b.get("password", "")) >= 8) or b.get("role") not in ROLES:
            return jsonify(error="Give a name, an email address, a role and a password of at least 8 characters."), 400
        if db.one("SELECT id FROM users WHERE email = ?", b["email"].strip().lower()):
            return jsonify(error="That email address already has an account."), 400
        uid = db.run("INSERT INTO users (name, email, role, pass_hash, created) VALUES (?, ?, ?, ?, ?)",
                     b["name"].strip(), b["email"].strip().lower(), b["role"], hashed(b["password"]), time.time())
        db.log(user, "account created", "", account=b["email"], role=b["role"])
        return jsonify(id=uid)

    @app.patch("/api/users/<int:uid>")
    @signed_in(admin=True)
    def change_user(user, uid):
        b = body()
        if b.get("role") in ROLES:
            if b["role"] != "admin" and uid == user["id"] and db.one("SELECT COUNT(*) AS n FROM users WHERE role = 'admin'")["n"] == 1:
                return jsonify(error="There must be at least one administrator."), 400
            db.run("UPDATE users SET role = ? WHERE id = ?", b["role"], uid)
        if len(b.get("password") or "") >= 8:
            db.run("UPDATE users SET pass_hash = ? WHERE id = ?", hashed(b["password"]), uid)
        db.log(user, "account changed", "", account=uid, role=b.get("role"), password=bool(b.get("password")))
        return jsonify(ok=True)

    @app.delete("/api/users/<int:uid>")
    @signed_in(admin=True)
    def delete_user(user, uid):
        if uid == user["id"]:
            return jsonify(error="You cannot delete your own account."), 400
        db.run("DELETE FROM users WHERE id = ?", uid)
        db.log(user, "account deleted", "", account=uid)
        return jsonify(ok=True)

    # ---------------------------------------------------------------- hospitals and documents
    def hospital_rows() -> list[dict]:
        out = []
        latest = {r["hospital_id"]: r for r in db.all(
            "SELECT * FROM runs WHERE id IN (SELECT MAX(id) FROM runs WHERE kind = 'main' GROUP BY hospital_id)")}
        current = db.codebook()["version"]
        for h in db.all("SELECT * FROM hospitals ORDER BY created"):
            docs = []
            for d in jobs.documents_of(db, h["id"]):
                info = json.loads(d["info"] or "{}")
                pages = info.get("pages", [])
                shared = db.one("SELECT COUNT(*) AS n FROM documents WHERE file_id = ?", d["id"])["n"]
                docs.append({"document_id": d["document_id"], "file_id": d["id"], "doc_type": d["doc_type"], "filename": d["filename"], "kind": d["kind"],
                             "bytes": d["bytes"], "pages": d["pages"], "status": d["status"], "source": d["source"], "source_url": d["source_url"],
                             "read_from_image": sum(1 for p in pages if p.get("ocr")), "tables": sum(p.get("tables") or 0 for p in pages),
                             "used_by": shared})
            rec = db.one("SELECT codebook_version, at FROM records WHERE hospital_id = ? AND kind = 'main'", h["id"])
            summary = None
            if rec:
                r = db.record(h["id"])
                f = r["findings"]
                summary = {"findings": len(f), "automatic": sum(x["route"] == "accept" for x in f), "waiting": sum(x["final"] == "pending" for x in f),
                           "reviewed": sum(bool(x.get("reviewed")) for x in f), "needs": len(r["threads"]),
                           "connected": sum(t["status"] == "connected" for t in r["threads"]), "codebook_version": rec["codebook_version"],
                           "behind": rec["codebook_version"] != current, "at": rec["at"]}
            out.append({**h, "documents": docs, "run": latest.get(h["id"]), "summary": summary})
        return out

    @app.get("/api/hospitals")
    @signed_in()
    def hospitals(user):
        return jsonify(hospital_rows())

    @app.patch("/api/hospitals/<hid>")
    @signed_in()
    def change_hospital(user, hid):
        b = body()
        for field in ("name", "state", "setting", "system_name"):
            if field in b:
                db.run(f"UPDATE hospitals SET {field} = ? WHERE id = ?", str(b[field]).strip()[:120], hid)
        if "beds" in b:
            db.run("UPDATE hospitals SET beds = ? WHERE id = ?", int(b["beds"] or 0), hid)
        r = db.record(hid)
        if r and "name" in b:
            r["hospital"]["name"] = str(b["name"]).strip()[:120]
            db.save_record(hid, r)
        db.log(user, "hospital details changed", hid, **{k: b[k] for k in ("name", "state", "setting", "beds", "system_name") if k in b})
        return jsonify(ok=True)

    @app.delete("/api/hospitals/<hid>")
    @signed_in(admin=True)
    def delete_hospital(user, hid):
        db.run("DELETE FROM hospitals WHERE id = ?", hid)
        db.log(user, "hospital deleted", hid)
        return jsonify(ok=True)

    def take(data: bytes | None, filename: str, folder: str, user: dict, hospital_id: str = "", doc_type: str = "", source="upload", url="",
             known: str = "") -> dict:
        """File one document. `known` is the fingerprint of a file that is already stored, when its bytes are not at hand."""
        if data is None:
            f = db.one("SELECT * FROM files WHERE sha256 = ?", known)
            if not f:
                raise ingest.Refused(f"{filename}: this sample file is not in the data folder.")
            who = {"hospital_id": hospital_id, "doc_type": doc_type, "name_hint": "", "fixes": []}
            ingest.link(db, hospital_id, f, doc_type)
            db.log(user, "document added", hospital_id, file=filename, as_type=doc_type, source=source, same_as_existing=False)
            return {"filename": filename, "hospital_id": hospital_id, "doc_type": doc_type, "duplicate": False, "note": "", "fixes": []}
        if config.STANDALONE and not db.one("SELECT 1 FROM files WHERE sha256 = ? AND status = 'read'", hashlib.sha256(data).hexdigest()):
            raise ingest.Refused(f"{filename}: this shareable mock runs inside the web page and cannot read a new file. Add one of the sample "
                                 "folders instead, or start the mock on a computer with mock/start.bat, which reads real files with the stand-in.")
        f = ingest.store(db, data, filename, user, source, url)
        who = ingest.whose(db, filename, folder)
        hospital = hospital_id or who["hospital_id"]
        kind = doc_type or who["doc_type"]
        if not kind and f["kind"] == "pdf":            # the name does not say: read the opening pages
            import pymupdf
            with pymupdf.open(str(ingest.path_of(f))) as pdf:
                kind = ingest.guess_type(" ".join(pdf[i].get_text("text") for i in range(min(3, len(pdf)))))
        note = ""
        if not kind:
            kind, note = f"UNSORTED-{f['id']}", "The kind of document could not be told from the name or the first pages. Choose it."
        ingest.link(db, hospital, f, kind, who["name_hint"])
        db.log(user, "document added", hospital, file=filename, as_type=kind, source=source, same_as_existing=f["duplicate"])
        return {"filename": filename, "hospital_id": hospital, "doc_type": kind, "duplicate": f["duplicate"], "note": note, "fixes": who["fixes"]}

    def start(hospital_ids: set, user: dict) -> list[int]:
        if not db.setting("auto_start", True) or not config.has_key():
            return []
        ready = [h for h in hospital_ids if db.one("SELECT 1 FROM documents WHERE hospital_id = ? AND doc_type IN ('CHNA', 'IS')", h)]
        return [worker.queue(h, user) for h in ready]

    @app.post("/api/upload")
    @signed_in()
    def upload(user):
        files, paths = request.files.getlist("files"), request.form.getlist("paths")
        if not files:
            return jsonify(error="No files were sent."), 400
        results, touched = [], set()
        for n, item in enumerate(files):
            path = paths[n] if n < len(paths) and paths[n] else item.filename
            name, folder = Path(path).name, str(Path(path).parent)
            try:
                results.append(take(item.read(), name, folder, user, request.form.get("hospital_id", "")))
                touched.add(results[-1]["hospital_id"])
            except ingest.Refused as e:
                results.append({"filename": name, "error": str(e)})
        return jsonify(files=results, runs=start(touched, user), auto_start=bool(db.setting("auto_start", True)), has_key=config.has_key())

    @app.post("/api/fetch")
    @signed_in()
    def fetch(user):
        b = body()
        if config.STANDALONE:
            return jsonify(error="This shareable mock runs inside the web page and cannot fetch from the web. The sample folder "
                                 "\"Fetched from a web address\" shows what a fetched document looks like."), 400
        got = ingest.fetch(b.get("url", ""))
        if "links" in got:
            return jsonify(links=got["links"], page=got["url"])
        result = take(got["file"], got["filename"], "", user, b.get("hospital_id", ""), b.get("doc_type", ""), source="web address", url=got["url"])
        return jsonify(file=result, runs=start({result["hospital_id"]}, user))

    # ---------------------------------------------------------------- sample folders (the mock only)
    def sample_sets() -> list[dict]:
        index = config.DATA / "samples" / "index.json"
        return json.loads(index.read_text(encoding="utf-8")) if config.MOCK and index.exists() else []

    @app.get("/api/samples")
    @signed_in()
    def samples(user):
        return jsonify([{**s, "added": all(db.one("SELECT 1 FROM hospitals WHERE id = ?", h["id"]) for h in s["hospitals"])} for s in sample_sets()])

    @app.post("/api/samples/<sid>")
    @signed_in()
    def add_sample(user, sid):
        """File a folder of invented documents exactly as an upload would, and start its runs."""
        chosen = next((s for s in sample_sets() if s["id"] == sid), None)
        if not chosen:
            abort(404)
        results, touched = [], set()
        for f in chosen["files"]:
            path = config.DATA / "samples" / f["path"]
            data = path.read_bytes() if path.exists() else None       # the in-page mock carries the files already read, not the files
            for use in f["as"]:                       # one file can be two documents, or serve two hospitals
                results.append(take(data, f["name"], "", user, use["hospital"], use["doc_type"], source=f.get("source", "upload"),
                                    url=f.get("url", ""), known=f["sha256"]))
                touched.add(use["hospital"])
        for h in chosen["hospitals"]:
            db.run("UPDATE hospitals SET name = ?, state = ?, setting = ?, beds = ?, system_name = ? WHERE id = ?",
                   h["name"], h.get("state", ""), h.get("setting", ""), h.get("beds", 0), h.get("system_name", ""), h["id"])
        return jsonify(files=results, runs=start(touched, user), auto_start=bool(db.setting("auto_start", True)), has_key=config.has_key())

    @app.patch("/api/documents/<int:did>")
    @signed_in()
    def change_document(user, did):
        b, doc = body(), db.one("SELECT * FROM documents WHERE id = ?", did)
        if not doc:
            abort(404)
        kind, hospital = b.get("doc_type", doc["doc_type"]), b.get("hospital_id", doc["hospital_id"]).strip()
        if kind not in ("CHNA", "IS", "990"):
            return jsonify(error="The kind must be CHNA, IS or 990."), 400
        f = db.one("SELECT * FROM files WHERE id = ?", doc["file_id"])
        db.run("DELETE FROM documents WHERE id = ?", did)
        ingest.link(db, hospital, f, kind)
        db.run("UPDATE files SET status = 'stored' WHERE id = ?", f["id"])        # read again as the new kind
        db.log(user, "document re-filed", hospital, file=f["filename"], as_type=kind, was=doc["doc_type"], was_hospital=doc["hospital_id"])
        return jsonify(ok=True)

    @app.delete("/api/documents/<int:did>")
    @signed_in()
    def delete_document(user, did):
        doc = db.one("SELECT * FROM documents WHERE id = ?", did)
        if doc:
            db.run("DELETE FROM documents WHERE id = ?", did)
            db.log(user, "document removed", doc["hospital_id"], as_type=doc["doc_type"])
        return jsonify(ok=True)

    # ---------------------------------------------------------------- runs
    @app.get("/api/runs")
    @signed_in()
    def runs(user):
        rows = db.all("SELECT r.*, h.name AS hospital FROM runs r JOIN hospitals h ON h.id = r.hospital_id ORDER BY r.id DESC LIMIT 60")
        return jsonify(runs=rows, active=sum(r["status"] in ("queued", "running", "waiting") for r in rows))

    @app.post("/api/hospitals/<hid>/run")
    @signed_in()
    def run_hospital(user, hid):
        if not config.has_key():
            return jsonify(error="No model key is set on the server (ANTHROPIC_API_KEY), so nothing can be run."), 400
        rid = worker.queue(hid, user)
        db.log(user, "run started", hid, run=rid)
        return jsonify(run=rid)

    @app.post("/api/runs/<int:rid>/stop")
    @signed_in()
    def stop_run(user, rid):
        worker.stop(rid)
        db.log(user, "run stopped", "", run=rid)
        return jsonify(ok=True)

    @app.get("/api/run/<hid>")
    @signed_in()
    def record(user, hid):
        r = db.record(hid)
        if not r:
            return jsonify(error="This hospital has not been run yet."), 404
        if r["manifest"].get("placed") != jobs.PLACED:       # made before quotes could be marked on scanned pages: place them now, once
            r = jobs.place_again(db, hid) or r
        r = jobs.schedule_h_again(db, hid, r)
        h = db.one("SELECT * FROM hospitals WHERE id = ?", hid)
        r["hospital"].update(name=h["name"], state=h["state"], stratum=h["setting"], beds=h["beds"])
        r["notes"] = db.all("SELECT n.*, u.name AS by_name FROM notes n LEFT JOIN users u ON u.id = n.by WHERE hospital_id = ? ORDER BY at", hid)
        return jsonify(jobs.for_review(db, hid, jobs.explain_scores(r)))

    @app.get("/api/page/<int:fid>/<int:no>")
    @signed_in(second=True)
    def page_picture(user, fid, no):
        path = config.PAGES / str(fid) / f"p{no}.png"
        if not path.exists():
            abort(404)
        return send_file(path, mimetype="image/png", max_age=86400)

    # ---------------------------------------------------------------- review: decisions, second reviewer, notes (H, J, F)
    @app.put("/api/hospitals/<hid>/decisions/<key>")
    @signed_in(second=True)
    def decide(user, hid, key):
        b = body()
        which = 2 if b.get("pass") == 2 else 1
        if user["role"] == "second" and which == 1:
            return jsonify(error="A second reviewer's decisions are second-review decisions."), 403
        if which == 2:
            return decide_second(user, hid, key, b)
        r = db.record(hid)
        blind = jobs.blind_keys(db, hid, r) if r else {}
        if blind.get(key) == "rejected":
            return decide_rejected(user, hid, key, b, r)
        finding = next((f for f in (r or {}).get("findings_before_review", []) if f.get("key") == key), None)
        if not finding:
            return jsonify(error="That passage is not in this hospital's findings."), 404
        if key in blind:
            # The blind check: the person was not shown the AI's label. What they chose is kept beside it, and becomes the decision.
            book = db.codebook()
            if b.get("decision") == "reject":
                b = {**b, "domain": None, "mechanism": None}
            elif b.get("domain") in {d["id"] for d in book["domains"]} and b.get("mechanism") in {m["id"] for m in book["mechanisms"]}:
                same = (b["domain"], b["mechanism"]) == (finding["domain"], finding["mechanism"])
                b = {**b, "decision": "accept" if same else "edit"}
            else:
                return jsonify(error="Choose the domain and how the hospital is involved, or say it is not a finding."), 400
            db.run("INSERT INTO blind (hospital_id, finding_key, source, ai_domain, ai_mechanism, domain, mechanism, reviewer, at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) "
                   "ON CONFLICT(hospital_id, finding_key) DO UPDATE SET domain = excluded.domain, mechanism = excluded.mechanism, reviewer = excluded.reviewer, at = excluded.at",
                   hid, key, blind[key], finding["domain"], finding["mechanism"], b.get("domain"), b.get("mechanism"), user["id"], time.time())
            if b["decision"] == "edit":                # only what differs from the first reading is a correction
                b = {**b, "domain": b["domain"] if b["domain"] != finding["domain"] else None,
                     "mechanism": b["mechanism"] if b["mechanism"] != finding["mechanism"] else None}
            elif b["decision"] == "accept":
                b = {**b, "domain": None, "mechanism": None}
        if b.get("decision") not in ("accept", "reject", "edit"):
            return jsonify(error="The decision must be accept, reject or edit."), 400
        via = "thumb" if b.get("via") == "thumb" else ""
        if via and b["decision"] != "accept" and not (b.get("note") or "").strip():
            return jsonify(error="Say in a few words what is wrong, so the next run can learn from it."), 400
        db.run("INSERT INTO decisions (hospital_id, finding_key, pass, decision, domain, mechanism, note, reviewer, at, snapshot, via) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
               "ON CONFLICT(hospital_id, finding_key, pass) DO UPDATE SET decision = excluded.decision, domain = excluded.domain, mechanism = excluded.mechanism, "
               "note = excluded.note, reviewer = excluded.reviewer, at = excluded.at, via = excluded.via",
               hid, key, which, b["decision"], b.get("domain"), b.get("mechanism"), b.get("note", ""), user["id"], time.time(),
               json.dumps({k: finding[k] for k in ("doc_type", "page", "domain", "mechanism", "quote", "score")}, ensure_ascii=False), via)
        db.log(user, "second review" if which == 2 else "feedback given" if via else "passage decided", hid, passage=key, decision=b["decision"],
               domain=b.get("domain"), mechanism=b.get("mechanism"), was=f"{finding['domain']}/{finding['mechanism']}", quote=finding["quote"][:120])
        if which == 1:
            for h in [hid, *jobs.siblings(db, hid)]:   # an identical passage in a sister hospital takes the same decision
                jobs.apply_decisions(db, h)
        return jsonify(ok=True)

    @app.delete("/api/hospitals/<hid>/decisions/<key>")
    @signed_in(second=True)
    def undecide(user, hid, key):
        which = 2 if request.args.get("pass") == "2" else 1
        if user["role"] == "second" and which == 1:
            return jsonify(error="A second reviewer's decisions are second-review decisions."), 403
        db.run("DELETE FROM decisions WHERE hospital_id = ? AND finding_key = ? AND pass = ?", hid, key, which)
        db.log(user, "decision undone", hid, passage=key, second=which == 2)
        if which == 1:
            db.run("DELETE FROM blind WHERE hospital_id = ? AND finding_key = ?", hid, key)
            for h in [hid, *jobs.siblings(db, hid)]:
                jobs.apply_decisions(db, h)
        return jsonify(ok=True)

    # ---------------------------------------------------------------- what feedback has changed, and the checks on the method
    @app.get("/api/feedback")
    @signed_in()
    def feedback_page(user):
        return jsonify(changes=insights.effects(db), unsure=insights.unsure(db), audit=insights.agreement_audit(db), blind=insights.blind_check(db), checker=checker.state(db))

    @app.post("/api/feedback/check")
    @signed_in()
    def feedback_check(user):
        """Test the waiting feedback now, and merge it or hold it back."""
        return jsonify(checker.run(db, user, reason="asked"))

    @app.post("/api/feedback/check/use")
    @signed_in()
    def feedback_use(user):
        return jsonify(checker.use_anyway(db, user))

    @app.post("/api/feedback/lesson")
    @signed_in()
    def feedback_lesson(user):
        """Stop giving one review decision to the AI as a lesson, or give it again. The decision stays in the results."""
        b = body()
        return jsonify(insights.skip_lesson(db, b.get("hospital_id", ""), b.get("key", ""), bool(b.get("used")), user))

    @app.post("/api/feedback/edit")
    @signed_in()
    def feedback_edit(user):
        out = insights.edit_effect(db, body(), user)
        return (jsonify(out), 400) if out.get("error") else jsonify(out)

    @app.post("/api/feedback/restore")
    @signed_in()
    def feedback_restore(user):
        out = insights.restore(db, user, undo=bool(body().get("undo")))
        return (jsonify(out), 400) if out.get("error") else jsonify(out)

    @app.post("/api/feedback/remove")
    @signed_in()
    def feedback_remove(user):
        out = insights.remove_effect(db, body(), user)
        return (jsonify(out), 400) if out.get("error") else jsonify(out)

    def decide_rejected(user, hid, key, b, r):
        """A passage the AI rejected, in the blind check. If the person says it is a finding, it joins the results."""
        book = db.codebook()
        if b.get("decision") == "reject":
            domain, mechanism = None, None
        elif b.get("domain") in {d["id"] for d in book["domains"]} and b.get("mechanism") in {m["id"] for m in book["mechanisms"]}:
            domain, mechanism = b["domain"], b["mechanism"]
        else:
            return jsonify(error="Choose the domain and how the hospital is involved, or say it is not a finding."), 400
        was = next(x for x in jobs.ai_rejected(r) if x["key"] == key)
        db.run("INSERT INTO blind (hospital_id, finding_key, source, ai_domain, ai_mechanism, domain, mechanism, reviewer, at) VALUES (?, ?, 'rejected', ?, ?, ?, ?, ?, ?) "
               "ON CONFLICT(hospital_id, finding_key) DO UPDATE SET domain = excluded.domain, mechanism = excluded.mechanism, reviewer = excluded.reviewer, at = excluded.at",
               hid, key, was.get("domain"), was.get("mechanism"), domain, mechanism, user["id"], time.time())
        db.log(user, "passage decided", hid, passage=key, blind=True, domain=domain, mechanism=mechanism, quote=was["quote"][:120])
        jobs.apply_decisions(db, hid)
        return jsonify(ok=True)

    # ---------------------------------------------------------------- the second review
    def decide_second(user, hid, key, b):
        """The second reviewer classifies a chosen passage without seeing the first decision or the AI's answer."""
        if user["role"] not in ("second", "admin"):
            return jsonify(error="Only the second reviewer decides passages chosen for a second review."), 403
        if not db.one("SELECT 1 FROM second_review WHERE hospital_id = ? AND finding_key = ?", hid, key):
            return jsonify(error="That passage was not chosen for a second review."), 404
        book = db.codebook()
        if b.get("decision") == "reject":
            decision, domain, mechanism = "reject", None, None
        elif b.get("domain") in {d["id"] for d in book["domains"]} and b.get("mechanism") in {m["id"] for m in book["mechanisms"]}:
            decision, domain, mechanism = "edit", b["domain"], b["mechanism"]
        else:
            return jsonify(error="Choose the domain and how the hospital is involved, or say it is not a finding."), 400
        db.run("INSERT INTO decisions (hospital_id, finding_key, pass, decision, domain, mechanism, note, reviewer, at, snapshot, via) VALUES (?, ?, 2, ?, ?, ?, ?, ?, ?, '{}', '') "
               "ON CONFLICT(hospital_id, finding_key, pass) DO UPDATE SET decision = excluded.decision, domain = excluded.domain, mechanism = excluded.mechanism, "
               "note = excluded.note, reviewer = excluded.reviewer, at = excluded.at",
               hid, key, decision, domain, mechanism, b.get("note", ""), user["id"], time.time())
        db.log(user, "second review", hid, passage=key, domain=domain, mechanism=mechanism, not_a_finding=decision == "reject")
        return jsonify(ok=True)

    @app.get("/api/hospitals/<hid>/second")
    @signed_in()
    def second_chosen(user, hid):
        """Which of this hospital's passages were sent to the second reviewer, and which the second reviewer has decided."""
        rows = db.all("SELECT finding_key FROM second_review WHERE hospital_id = ?", hid)
        return jsonify(chosen=[r["finding_key"] for r in rows], decided=sorted(db.decisions(hid, 2)))

    @app.post("/api/hospitals/<hid>/second/<key>")
    @signed_in()
    def second_send(user, hid, key):
        if key not in db.decisions(hid, 1) and key not in jobs.blind_decided(db, hid):
            return jsonify(error="Decide the passage first. Only decided passages go to the second reviewer."), 400
        db.run("INSERT OR IGNORE INTO second_review (hospital_id, finding_key, chosen_by, at, how) VALUES (?, ?, ?, ?, 'chosen')", hid, key, user["id"], time.time())
        db.log(user, "sent to second review", hid, passage=key)
        return jsonify(ok=True)

    @app.delete("/api/hospitals/<hid>/second/<key>")
    @signed_in()
    def second_unsend(user, hid, key):
        if key in db.decisions(hid, 2):
            return jsonify(error="The second reviewer has already decided this passage."), 400
        db.run("DELETE FROM second_review WHERE hospital_id = ? AND finding_key = ?", hid, key)
        return jsonify(ok=True)

    @app.post("/api/second/random")
    @signed_in()
    def second_random(user):
        """Choose a random share of the decided passages that are not yet chosen, in one hospital or in all of them."""
        b = body()
        share = min(max(float(b.get("share") or 0.1), 0.01), 1.0)
        out = jobs.choose_second(db, share, b.get("hospital_id") or None, user)
        db.log(user, "second review sample chosen", b.get("hospital_id") or "", share=share, chosen=out)
        return jsonify(chosen=out)

    @app.get("/api/second")
    @signed_in(second=True)
    def second_queue(user):
        """The second reviewer's list, across hospitals: each chosen passage on its page, with no decision and no AI answer."""
        if user["role"] not in ("second", "admin"):
            return jsonify(error="Only the second reviewer has this list."), 403
        return jsonify(items=jobs.second_queue(db))

    @app.get("/api/agreement")
    @signed_in()
    def agreement(user):
        return jsonify(features.reviewer_agreement(db))

    @app.post("/api/hospitals/<hid>/notes")
    @signed_in()
    def add_note(user, hid):
        b = body()
        if not (b.get("text") or "").strip():
            return jsonify(error="Write the note first."), 400
        nid = db.run("INSERT INTO notes (hospital_id, finding_key, text, discuss, by, at) VALUES (?, ?, ?, ?, ?, ?)",
                     hid, b.get("key", ""), b["text"].strip(), 1 if b.get("discuss") else 0, user["id"], time.time())
        db.log(user, "note added", hid, passage=b.get("key", ""), discuss=bool(b.get("discuss")))
        return jsonify(id=nid)

    @app.patch("/api/notes/<int:nid>")
    @signed_in()
    def change_note(user, nid):
        db.run("UPDATE notes SET resolved = ? WHERE id = ?", 1 if body().get("resolved") else 0, nid)
        return jsonify(ok=True)

    @app.get("/api/discuss")
    @signed_in()
    def discuss(user):
        rows = db.all("SELECT n.*, u.name AS by_name, h.name AS hospital FROM notes n LEFT JOIN users u ON u.id = n.by "
                      "JOIN hospitals h ON h.id = n.hospital_id WHERE n.discuss = 1 ORDER BY n.resolved, n.at DESC")
        cache = {}
        for n in rows:
            r = cache.setdefault(n["hospital_id"], db.record(n["hospital_id"]) or {"findings": []})
            f = next((x for x in r["findings"] if x.get("key") == n["finding_key"]), None)
            n["passage"] = f and {"quote": f["quote"], "domain": f["domain"], "mechanism": f["mechanism"], "doc_type": f["doc_type"], "page": f.get("page")}
        return jsonify(rows)

    @app.get("/api/audit")
    @signed_in(admin=True)
    def audit(user):
        limit = min(int(request.args.get("limit", 300)), 2000)
        return jsonify(db.all("SELECT * FROM audit ORDER BY at DESC LIMIT ?", limit))

    # ---------------------------------------------------------------- codebook (A, C, L, M)
    @app.get("/api/codebook")
    @signed_in(second=True)
    def codebook(user):
        version = request.args.get("version", type=int)
        return jsonify(db.codebook(version))

    @app.get("/api/codebook/original")
    @signed_in(second=True)
    def codebook_original(user):
        """The codebook as the team wrote it, before any change from feedback."""
        v = insights.original_version(db)
        return jsonify(version=v, codebook=db.codebook(v))

    @app.get("/api/codebook/versions")
    @signed_in()
    def codebook_versions(user):
        return jsonify(features.versions(db))

    @app.put("/api/codebook")
    @signed_in()
    def save_codebook(user):
        b = body()
        new, old = b.get("codebook") or {}, db.codebook()
        if not new.get("domains") or not new.get("mechanisms"):
            return jsonify(error="The codebook must have domains and mechanisms."), 400
        seen = set()
        for d in new["domains"]:
            d["id"] = d.get("id") or "".join(c if c.isalnum() else "_" for c in d.get("name", "").lower()).strip("_")
            if not d.get("name") or not d.get("definition") or d["id"] in seen:
                return jsonify(error=f"Every domain needs its own name and a definition. Check \"{d.get('name', '')}\"."), 400
            seen.add(d["id"])
            d.setdefault("include", ""), d.setdefault("exclude", ""), d.setdefault("cues", [])
        new = {**old, "domains": new["domains"], "mechanisms": new["mechanisms"], "policy": new.get("policy", old.get("policy", []))}
        change = features.diff(old, {**new, "version": old["version"] + 1})
        if not (change["added"] or change["removed"] or change["changed"] or change["mechanisms"]):
            return jsonify(error="Nothing was changed."), 400
        version = db.save_codebook(new, (b.get("note") or "").strip(), user)
        db.log(user, "codebook saved", "", version=version, added=[d["name"] for d in change["added"]], removed=[d["name"] for d in change["removed"]],
               changed=[d["name"] for d in change["changed"]], note=b.get("note", ""))
        return jsonify(version=version, changes=change)

    @app.get("/api/prompt")
    @signed_in()
    def prompt(user):
        """The instructions the model is given on the next run, line by line, with where each line comes from."""
        book, first = db.codebook(), features.baseline(db)
        settings, _ = config.pipeline_config(db)
        examples, _bars = jobs.lessons(db, settings)
        text = coding.build_system(book, examples or None, settings["review"]["quote_word_limit"], settings["features"]["community_needs"])
        original = ({coding.domain_line(d) for d in first["domains"]} | {coding.mechanism_line(m) for m in first["mechanisms"]}
                    | {coding.activity_line(a) for a in first.get("activities", [])})
        lines, part = [], "rules"
        for line in text.split("\n"):
            if line.startswith("Codebook version "):
                part = "codebook"
            elif line == "Examples decided by reviewers":
                part = "examples"
            if part == "rules":
                kind = "rules"
            elif not line.startswith("- "):
                kind = "head"
            elif part == "examples":
                kind = "review"
            else:
                kind = "definition" if line in original else "hand"
            lines.append({"text": line, "from": kind})
        return jsonify(lines=lines, version=book["version"], examples=sum(len(v) for v in examples.values()))

    @app.get("/api/codebook/impact")
    @signed_in()
    def codebook_impact(user):
        return jsonify(features.impact(db))

    @app.post("/api/codebook/recode")
    @signed_in()
    def recode(user):
        chosen, queued = set(body().get("hospital_ids") or []), []
        for h in features.impact(db)["hospitals"]:
            if h["hospital_id"] in chosen and h["page_count"]:
                queued.append(worker.queue(h["hospital_id"], user, options={"only_pages": h["pages"]}))
                db.log(user, "re-coding started", h["hospital_id"], pages=h["page_count"], estimate=h["estimate_usd"])
        return jsonify(runs=queued)

    @app.get("/api/codebook/suggestions")
    @signed_in()
    def suggestions(user):
        counts = {}
        for d in db.codebook()["domains"]:
            decided = features.decided_in(db, d["id"])
            if decided:
                counts[d["id"]] = {"decided": len(decided), "rejected": sum(x["decision"] == "reject" or bool(x["moved_to"]) for x in decided)}
        return jsonify(open=features.suggestions(db), by_domain=counts, flags=insights.definition_flags(db))

    @app.post("/api/codebook/suggest")
    @signed_in()
    def suggest(user):
        b = body()
        return jsonify(features.suggest_wording(db, b.get("domain", ""), user, "disagreement" if b.get("origin") == "disagreement" else "review"))

    @app.post("/api/codebook/suggestions/<int:sid>")
    @signed_in()
    def settle_suggestion(user, sid):
        b, s = body(), db.one("SELECT * FROM suggestions WHERE id = ?", sid)
        if not s or s["status"] != "open":
            abort(404)
        if b.get("action") == "accept":
            book = db.codebook()
            domain = next(d for d in book["domains"] if d["id"] == s["domain"])
            sentence = (b.get("draft") or s["draft"]).strip()
            domain[s["field"]] = (domain.get(s["field"], "").rstrip() + " " + sentence).strip() if s["field"] != "definition" else sentence
            source = "From model disagreement" if s.get("origin") == "disagreement" else "From review"
            version = db.save_codebook(book, f"{source}: {domain['name']}, {s['field']}", user)
            db.run("UPDATE suggestions SET status = 'accepted', draft = ? WHERE id = ?", sentence, sid)
            db.log(user, "suggested wording accepted", "", domain=s["domain"], field=s["field"], sentence=sentence, version=version)
            return jsonify(version=version)
        db.run("UPDATE suggestions SET status = 'dismissed' WHERE id = ?", sid)
        db.log(user, "suggested wording dismissed", "", domain=s["domain"])
        return jsonify(ok=True)

    @app.post("/api/codebook/try")
    @signed_in()
    def try_definition(user):
        b = body()
        domain = b.get("domain") or {}
        if not domain.get("id") or not domain.get("definition"):
            return jsonify(error="Send the draft domain with its definition."), 400
        if b.get("preview"):
            pages = features.trial_pages(db, domain, min(int(b.get("pages", 6)), 20))
            rate = features.costs(db)["per_page_usd"] or 0.006
            return jsonify(pages=pages, estimate_usd=round(len(pages) * rate * 1.6, 3))
        return jsonify(features.try_definition(db, domain, min(int(b.get("pages", 6)), 20), user))

    # ---------------------------------------------------------------- compare with human coding (B)
    @app.post("/api/hospitals/<hid>/human")
    @signed_in()
    def upload_sheet(user, hid):
        item = request.files.get("file")
        if not item:
            return jsonify(error="No sheet was sent."), 400
        try:
            rows = features.read_sheet(item.read(), item.filename)
        except Exception as e:
            return jsonify(error=f"The sheet could not be read: {e}"), 400
        ids = {r.get("hospital_id") for r in rows if r.get("hospital_id")}
        db.run("INSERT INTO human_codes (hospital_id, filename, rows, by, at) VALUES (?, ?, ?, ?, ?) ON CONFLICT(hospital_id) DO UPDATE SET "
               "filename = excluded.filename, rows = excluded.rows, by = excluded.by, at = excluded.at",
               hid, item.filename, json.dumps(rows, ensure_ascii=False), user["id"], time.time())
        db.log(user, "hand-coded sheet added", hid, file=item.filename, lines=len(rows), ids=sorted(i for i in ids if i))
        return jsonify(lines=len(rows))

    @app.get("/api/hospitals/<hid>/human")
    @signed_in()
    def sheet(user, hid):
        return jsonify(features.agreement_with_sheet(db, hid))

    @app.delete("/api/hospitals/<hid>/human")
    @signed_in()
    def drop_sheet(user, hid):
        db.run("DELETE FROM human_codes WHERE hospital_id = ?", hid)
        return jsonify(ok=True)

    # ---------------------------------------------------------------- results (D, E, G, S, U, V)
    @app.get("/api/across")
    @signed_in()
    def across(user):
        return jsonify(features.across(db))

    @app.get("/api/search")
    @signed_in()
    def search(user):
        a = request.args
        return jsonify(features.search(db, a.get("q", ""), a.get("domain", ""), a.get("mechanism", ""), a.get("hospital", ""), a.get("doc", ""), a.get("status", "")))

    @app.get("/api/export/<name>.csv")
    @signed_in()
    def export(user, name):
        makers = {"codes": lambda: features.export_codes(db, request.args.get("hospital")), "passages": lambda: features.export_findings(db),
                  "needs": lambda: features.export_needs(db), "history": lambda: features.export_audit(db), "prior": lambda: features.export_prior(db)}
        if name not in makers:
            abort(404)
        db.log(user, "export downloaded", request.args.get("hospital", ""), file=name)
        return Response(makers[name](), mimetype="text/csv", headers={"Content-Disposition": f'attachment; filename="{name}.csv"'})

    @app.post("/api/ask")
    @signed_in()
    def ask(user):
        q = (body().get("question") or "").strip()
        if not q:
            return jsonify(error="Type a question first."), 400
        return jsonify(features.ask(db, q, user))

    @app.get("/api/questions")
    @signed_in()
    def questions(user):
        rows = db.all("SELECT q.*, u.name AS by_name FROM questions q LEFT JOIN users u ON u.id = q.by ORDER BY q.at DESC LIMIT 30")
        for r in rows:
            r["answer"] = json.loads(r["answer"])
        return jsonify(rows)

    # ---------------------------------------------------------------- running it (W, X, Z)
    # ---------------------------------------------------------------- the report
    def report_scope():
        q = request.args if request.method == "GET" else body()
        return q.get("hospital_id", "") or "", q.get("state", "") or "", q.get("setting", "") or ""

    @app.get("/api/report")
    @signed_in()
    def report_data(user):
        hid, state, setting = report_scope()
        return jsonify(data=report.build(db, hid, state, setting), text=report.stored(db, hid, state, setting))

    @app.post("/api/report/write")
    @signed_in()
    def report_write(user):
        out = report.write(db, *report_scope(), user=user)
        return (jsonify(out), 400) if out.get("error") else jsonify(out)

    @app.get("/api/costs")
    @signed_in()
    def costs(user):
        return jsonify(features.costs(db, request.args.get("hospitals", default=460, type=int)))

    @app.post("/api/hospitals/<hid>/compare")
    @signed_in()
    def compare(user, hid):
        b, r = body(), db.record(hid)
        if not r:
            return jsonify(error="Run the hospital first."), 400
        if b.get("model") not in config.MODELS or b["model"] == r["manifest"]["routing"]["coding"]["model"]:
            return jsonify(error="Choose a model other than the one the hospital was run with."), 400
        pages = jobs.sample_pages(r, min(int(b.get("pages", 8)), 40))
        rid = worker.queue(hid, user, kind=f"compare:{b['model']}", options={"coding_model": b["model"], "only_pages": pages, "keep_prior": False})
        db.log(user, "model comparison started", hid, model=b["model"], pages=sum(len(v) for v in pages.values()))
        return jsonify(run=rid, pages=pages)

    @app.get("/api/hospitals/<hid>/compare")
    @signed_in()
    def compared(user, hid):
        return jsonify(features.model_comparison(db, hid) if db.record(hid) else [])

    # ---------------------------------------------------------------- the same pages again, a pilot, and the added measures
    @app.post("/api/hospitals/<hid>/stability")
    @signed_in()
    def stability_start(user, hid):
        b, r = body(), db.record(hid)
        if not r:
            return jsonify(error="Run the hospital first."), 400
        repeats = max(2, min(int(b.get("repeats", 2)), 4))
        pages = jobs.sample_pages(r, min(int(b.get("pages", 8)), 40), seed=11)
        stamp = "1" if config.MOCK else str(int(time.time()))        # the stand-in's repeat runs are the same every time, so the mock is too
        db.run("DELETE FROM records WHERE hospital_id = ? AND kind LIKE 'repeat:%'", hid)
        ids = [worker.queue(hid, user, kind=f"repeat:{n}", options={"only_pages": pages, "keep_prior": False, "salt": f"{stamp}-{n}", "stamp": stamp})
               for n in range(1, repeats + 1)]
        db.log(user, "stability check started", hid, repeats=repeats, pages=sum(len(v) for v in pages.values()))
        return jsonify(runs=ids, pages=pages)

    @app.get("/api/hospitals/<hid>/stability")
    @signed_in()
    def stability(user, hid):
        return jsonify(insights.stability(db, hid))

    @app.get("/api/pilot")
    @signed_in()
    def pilot(user):
        return jsonify(insights.pilot(db, max(1, min(request.args.get("per_group", default=3, type=int), 10)), request.args.get("seed", default=1, type=int)))

    @app.post("/api/pilot")
    @signed_in()
    def pilot_start(user):
        if not config.has_key():
            return jsonify(error="No model key is set on the server (ANTHROPIC_API_KEY), so nothing can be run."), 400
        chosen = [h for h in (body().get("hospital_ids") or []) if db.one("SELECT 1 FROM documents WHERE hospital_id = ? AND doc_type IN ('CHNA', 'IS')", h)]
        ids = [worker.queue(h, user) for h in chosen]
        db.log(user, "pilot started", "", hospitals=chosen)
        return jsonify(runs=ids)

    @app.get("/api/measures")
    @signed_in()
    def measures(user):
        return jsonify({**insights.measures(db), "shared": insights.shared_text(db)})

    @app.get("/api/settings")
    @signed_in()
    def settings(user):
        alerts = dict(db.setting("alerts", {}) or {})
        if user["role"] != "admin" and alerts.get("slack_webhook"):
            alerts["slack_webhook"] = "set"
        import os
        return jsonify(cap_usd=db.setting("cap_usd"), vision_mode=db.setting("vision_mode", "needed"), auto_start=db.setting("auto_start", True),
                       alerts=alerts, smtp_password_set=bool(os.environ.get("CT_SMTP_PASSWORD")), has_key=config.has_key(),
                       spent_usd=features.costs(db)["total_usd"], features=config.features(db), coding_model=config.coding_model(db),
                       coding_models=config.CODING_MODELS, strongest=config.STRONGEST)

    @app.put("/api/settings")
    @signed_in(admin=True)
    def save_settings(user):
        b = body()
        if "cap_usd" in b:
            db.set_setting("cap_usd", None if b["cap_usd"] in (None, "", 0) else float(b["cap_usd"]))
        if b.get("vision_mode") in ("needed", "all", "off"):
            db.set_setting("vision_mode", b["vision_mode"])
        if "auto_start" in b:
            db.set_setting("auto_start", bool(b["auto_start"]))
        if b.get("coding_model") in config.CODING_MODELS:
            db.set_setting("coding_model", b["coding_model"])
        if "analysis_model" in b:
            db.set_setting("analysis_model", b["analysis_model"] if b["analysis_model"] in config.CODING_MODELS else None)
        if isinstance(b.get("features"), dict):
            saved = dict(db.setting("features", {}) or {})
            for k, v in b["features"].items():
                if k == "community_needs" and v in coding.COMMUNITY_MODES:
                    saved[k] = v
                elif k in config.FEATURES and k != "community_needs":
                    saved[k] = bool(v)
            db.set_setting("features", saved)
        if isinstance(b.get("alerts"), dict):
            given = b["alerts"]
            saved = {k: given.get(k, "") for k in jobs.ALERT_KEYS if not k.endswith("_people") and not k.startswith("on_")}
            saved["on_finish"], saved["on_admin"] = bool(given.get("on_finish")), bool(given.get("on_admin"))
            for kind in jobs.ALERT_KINDS:
                if f"{kind}_people" in given or f"{kind}_extra" in given:
                    saved[f"{kind}_people"] = [int(i) for i in given.get(f"{kind}_people") or [] if str(i).isdigit()]
                else:
                    saved.pop(f"{kind}_extra", None)          # an older page that knows only "Send to": keep its meaning
            db.set_setting("alerts", saved)
        db.log(user, "settings changed", "", fields=sorted(b))
        return jsonify(ok=True)

    @app.post("/api/settings/test-alert")
    @signed_in(admin=True)
    def test_alert(user):
        if config.STANDALONE:
            return jsonify(mock="Nothing can be sent from the shareable mock. In the live version this sends a test message to the Slack channel and the email address set above.")
        cfg = db.setting("alerts", {}) or {}
        return jsonify(jobs.send(db, messages.test(user["name"], jobs.recipients(db, "problem"),
                                                   jobs.recipients(db, "finish") if cfg.get("on_finish") else None,
                                                   jobs.recipients(db, "admin") if cfg.get("on_admin") else None)))

    # ---------------------------------------------------------------- the web app
    @app.get("/")
    @app.get("/<path:path>")
    def web(path="index.html"):
        if path.startswith("api/"):
            abort(404)
        if not config.WEB.exists():
            return ("The web app has not been built yet. Run `npm install` and `npm run build` in app/web.", 503)
        target = config.WEB / path
        return send_from_directory(config.WEB, path if target.is_file() else "index.html")

    return app
