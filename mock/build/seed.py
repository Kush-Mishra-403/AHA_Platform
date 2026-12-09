"""Build the mock version's data folder: the real server, run with the stand-in on the invented documents.

Nothing here writes results by hand. It does what a team would do in the tool, through the same routes the
web app uses: add the sample folders, let the runs finish, review some passages as two people, change the
codebook, re-code two hospitals, compare with a hand-coded sheet, compare two models and ask two questions.

    python mock/build/make_samples.py     the invented documents
    python mock/build/seed.py             mock/data/, ready for mock/start.bat and for mock/build/build_demo.py
"""
from __future__ import annotations

import io
import json
import os
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent          # the mock/ folder
REPO = HERE.parent
DATA, SAMPLES = HERE / "data", HERE / "samples"

os.environ.update(CT_PROVIDER="mock", CT_DATA=str(DATA), CT_SECRET="mock", CT_STANDIN_READINGS=str(SAMPLES / "readings.json"),
                  CT_TESSDATA=str(HERE / "tessdata"))      # the language file for locating words on scanned pages; fetched once, kept between builds
os.environ.pop("CT_STANDIN_DELAY", None)
sys.path.insert(0, str(REPO))


def main() -> None:
    if not (SAMPLES / "index.json").exists():
        sys.exit("Run mock/build/make_samples.py first.")
    shutil.rmtree(DATA, ignore_errors=True)
    (DATA / "samples").mkdir(parents=True)
    for f in SAMPLES.iterdir():
        if f.name not in ("readings.json",):
            shutil.copy2(f, DATA / "samples" / f.name)

    from app.server.app import create_app
    app = create_app(DATA, start_worker=False)
    db, c = app.db, app.test_client()

    def ok(response):
        assert response.status_code == 200, (response.status_code, response.get_data(as_text=True)[:400])
        return response.get_json()

    def run_all():
        while True:
            job = db.one("SELECT * FROM runs WHERE status = 'queued' ORDER BY queued LIMIT 1")
            if not job and not app.worker.check_waiting():
                break
            if job:
                app.worker.one(job)
        bad = db.all("SELECT hospital_id, error FROM runs WHERE status != 'done'")
        assert not bad, bad

    ok(c.post("/api/setup", json={"name": "Ada Reyes", "email": "ada@example.org", "password": "not used in the mock"}))
    ok(c.post("/api/users", json={"name": "Ben Okafor", "email": "ben@example.org", "password": "not used in the mock", "role": "reviewer"}))
    ok(c.post("/api/users", json={"name": "Cara Lindqvist", "email": "cara@example.org", "password": "not used in the mock", "role": "second"}))
    ada, ben, cara = 1, 2, 3
    sets = json.loads((SAMPLES / "index.json").read_text(encoding="utf-8"))

    # -- real hospitals first: their public documents and the results of a real run (mock/real/, made by real_examples.py)
    sys.path.insert(0, str(HERE / "build"))
    from real_examples import load as load_real
    print("real examples:", load_real(db, DATA))

    # -- the hospitals that are already there when the mock opens
    for s in sets:
        if s["preloaded"]:
            ok(c.post(f"/api/samples/{s['id']}"))
    run_all()

    def rerun(hid, **switched):
        """Run one hospital again with optional features switched on, then switch them back."""
        ok(c.put("/api/settings", json={"features": switched}))
        ok(c.post(f"/api/hospitals/{hid}/run"))
        run_all()
        ok(c.put("/api/settings", json={"features": {k: (False if isinstance(v, bool) else "leave_out") for k, v in switched.items()}}))
    rerun("9_903", stronger_pass=True)             # its unsure passages are read by the stronger model before anyone reviews them

    # -- review, by two people
    def pending(hid):
        return [f for f in ok(c.get(f"/api/run/{hid}"))["findings"] if f["final"] == "pending"]

    decided: dict[str, list] = {}
    for hid in ("9_901", "9_903", "9_904"):
        real = {f["key"]: f for f in db.record(hid)["findings_before_review"]}
        left = 0
        for n, f in enumerate(pending(hid)):
            if hid == "9_903" and (f.get("second_look") or {}).get("strong") and left < 3:
                left += 1
                continue                           # left for whoever opens the mock: a passage marked as also checked by a stronger model
            if f.get("blind") and hid == "9_904":
                continue                           # left for whoever opens the mock, to see what such a passage looks like in Review
            if f.get("blind"):                     # the blind check: no AI label, the reviewer classifies it. Sometimes the same as the AI, sometimes not
                was = real[f["key"]]
                other = "priority" if was["mechanism"] != "priority" else "internal"
                ok(c.put(f"/api/hospitals/{hid}/decisions/{f['key']}", json={"domain": was["domain"], "mechanism": was["mechanism"] if n % 2 == 0 else other}))
                continue
            if f.get("speaker") == "resource_list":
                verdict = {"decision": "reject", "note": "A list of other organisations, not something the hospital does."}
            elif "statistic" in (f.get("note") or "").lower():
                verdict = ({"decision": "reject", "note": "A figure from the data. The hospital does not name it as a priority here."} if n % 3 else
                           {"decision": "accept", "note": "The same need is in the hospital's ranked list, so the figure supports a named priority."})
            elif f["check"] == "not_found":       # the stand-in rewords some quotes, as a real model sometimes does
                verdict = ({"decision": "accept", "note": "One word differs from the page. The meaning is the same."} if n % 2 == 0
                           else {"decision": "reject", "note": "The quoted words are not on the page."})
            elif n % 3 == 0:
                verdict = {"decision": "edit", "mechanism": "partnership", "note": "The page says who the hospital works with."}
            else:
                verdict = {"decision": "accept"}
            ok(c.put(f"/api/hospitals/{hid}/decisions/{f['key']}", json=verdict))
            decided.setdefault(hid, []).append((f, verdict))
    real_by_key = {(hid, f["key"]): {"finding": f, "verdict": v} for hid, rows in decided.items() for f, v in rows}
    # -- the blind check's AI-rejected passages: one found to be a finding the AI missed, the others confirmed as not a finding
    for i, hid in enumerate(("9_901", "9_903")):
        stored = {r["key"]: r for r in db.record(hid).get("ai_rejected", [])}
        for n, r in enumerate(x for x in ok(c.get(f"/api/run/{hid}"))["blind_rejected"] if x["blind"] == "open"):
            was = stored[r["key"]]
            ok(c.put(f"/api/hospitals/{hid}/decisions/{r['key']}", json={"domain": was["domain"], "mechanism": was["mechanism"]} if (n + i) % 2 == 0 else {"decision": "reject"}))
        # and the AI-accepted ones in the check: most given the same code, one a different mechanism
        real = {f["key"]: f for f in db.record(hid)["findings_before_review"]}
        for n, f in enumerate(x for x in ok(c.get(f"/api/run/{hid}"))["findings"] if x.get("blind") == "open"):
            was = real[f["key"]]
            other = "priority" if was["mechanism"] != "priority" else "internal"
            ok(c.put(f"/api/hospitals/{hid}/decisions/{f['key']}", json={"domain": was["domain"], "mechanism": was["mechanism"] if n % 3 else other}))
    first = decided["9_901"][0][0]
    ok(c.post("/api/hospitals/9_901/notes", json={"key": first["key"], "text": "Do lists of other organisations ever count? We should agree a rule.", "discuss": True}))
    ok(c.post("/api/hospitals/9_903/notes", json={"key": decided["9_903"][-1][0]["key"], "text": "Checked against the strategy: the partner is named on the next page too.", "discuss": False}))

    # -- the second review: decided passages sent on to Cara, who classifies them without the first decision or the AI's answer
    for hid in ("9_901", "9_903"):
        for f, verdict in decided.get(hid, [])[:6]:
            ok(c.post(f"/api/hospitals/{hid}/second/{f['key']}"))
    ok(c.post("/api/login", json={"user_id": ben}))
    ok(c.post("/api/hospitals/9_901/notes", json={"key": decided["9_901"][1][0]["key"], "text": "I read this one as the hospital's own programme. Worth a second look.", "discuss": True}))
    ok(c.post("/api/login", json={"user_id": cara}))
    for n, item in enumerate(ok(c.get("/api/second"))["items"][:9]):
        f = real_by_key[(item["hospital_id"], item["key"])]
        if (f["verdict"].get("decision") == "reject") != (n % 4 == 3):     # Cara reads one passage in four differently
            mine = {"decision": "reject"}
        else:
            mine = {"domain": f["finding"]["domain"], "mechanism": f["verdict"].get("mechanism") or f["finding"]["mechanism"]}
        ok(c.put(f"/api/hospitals/{item['hospital_id']}/decisions/{item['key']}", json={**mine, "pass": 2}))
    ok(c.post("/api/login", json={"user_id": ada}))

    # -- thumbs on the Classification page: two confirmed, one corrected with its reason
    auto = [f for f in ok(c.get("/api/run/9_902"))["findings"] if f["route"] == "accept" and not f.get("reviewed")]
    for f in auto[:2]:
        ok(c.put(f"/api/hospitals/9_902/decisions/{f['key']}", json={"decision": "accept", "via": "thumb"}))
    wrong = next((f for f in auto[2:] if f["mechanism"] == "internal"), None)
    if wrong:
        ok(c.put(f"/api/hospitals/9_902/decisions/{wrong['key']}", json={"decision": "edit", "mechanism": "partnership", "via": "thumb",
                                                                         "note": "The sentence names the organisation the hospital does this with."}))

    # -- two more hospitals run again with optional features switched on, so the mock has something to show for each
    rerun("9_906", community_needs="own_category")
    rerun("9_902", argue_against=True, page_gate=True)

    # -- the codebook: one definition changed by hand, one domain added from the tool's suggestion
    book = ok(c.get("/api/codebook"))
    access = next(d for d in book["domains"] if d["id"] == "access_capacity")
    access["include"] = (access["include"].rstrip() + " Evening or weekend clinic hours.").strip()
    book["domains"].append({"id": "dental", "name": "Dental care",
                            "definition": "A community need or a hospital activity about care of the teeth and mouth.",
                            "include": "Dentists per resident, dental clinics, dental screening in schools, help with the cost of dental care.",
                            "exclude": "Emergency care for a dental injury with no dental service.", "cues": ["dental", "dentist"],
                            "source": "Suggested by the AI"})
    ok(c.put("/api/codebook", json={"codebook": book, "note": "Added Dental care, which the tool suggested from three hospitals. Evening hours now count as access."}))
    ok(c.post("/api/codebook/recode", json={"hospital_ids": ["9_901", "9_903"]}))      # the other hospitals stay on version 1, to show what "behind" looks like
    run_all()
    counts = ok(c.get("/api/codebook/suggestions"))["by_domain"]
    most = max(counts, key=lambda d: counts[d]["rejected"])                     # the domain reviewers turned down most often
    ok(c.post("/api/codebook/suggest", json={"domain": most}))

    # -- a hand-coded sheet, a second model, two questions
    sheet = (SAMPLES / "9_901_hand_coded.csv").read_bytes()
    ok(c.post("/api/hospitals/9_901/human", data={"file": (io.BytesIO(sheet), "9_901_hand_coded.csv")}, content_type="multipart/form-data"))
    ok(c.post("/api/hospitals/9_903/compare", json={"model": "mock-second", "pages": 8}))
    ok(c.post("/api/hospitals/9_903/stability", json={"pages": 8, "repeats": 2}))       # the same pages classified twice more
    run_all()
    ok(c.post("/api/ask", json={"question": "Which hospitals fund food assistance?"}))
    ok(c.post("/api/ask", json={"question": "How many hospitals partner on mental health in the implementation strategy?"}))

    # -- the sample folders a person adds themselves: read once now, then taken out again, so adding them needs no PDF reader
    later = [s for s in sets if not s["preloaded"]]
    for s in later:
        ok(c.post(f"/api/samples/{s['id']}"))
    run_all()
    for s in later:
        for h in s["hospitals"]:
            ok(c.delete(f"/api/hospitals/{h['id']}"))
            for table in ("spend", "audit"):
                db.run(f"DELETE FROM {table} WHERE hospital_id = ?", h["id"])
    db.run("DELETE FROM audit WHERE action = 'hospital deleted'")
    total = db.one("SELECT COALESCE(SUM(usd), 0) AS usd FROM spend")["usd"]
    (DATA / "state" / "spend.json").write_text(json.dumps({"usd": round(total, 6)}), encoding="utf-8")
    shutil.rmtree(DATA / "state" / "answers", ignore_errors=True)       # so a mock run works through its pages again, and can be watched

    # -- what was built
    for h in ok(c.get("/api/hospitals")):
        s = h["summary"]
        r = ok(c.get(f"/api/run/{h['id']}"))
        print(f"{h['id']} {h['name'][:34]:34} {h['state']} v{s['codebook_version']} | {s['findings']:3} passages, {s['automatic']:3} automatic, {s['waiting']:2} waiting, "
              f"{s['reviewed']:2} reviewed | needs {s['connected']}/{s['needs']} | not found {sum(f['check'] == 'not_found' for f in r['findings'])} | "
              f"boxes {sum(bool(f.get('boxes')) for f in r['findings'])} | 990 {'ok' if r['schedule_h'] and r['schedule_h']['reconciles'] else 'none' if not r['schedule_h'] else 'NO'} | "
              f"suggested {[x['theme'] for x in r.get('gaps_observed', [])]} | docs {[(d['doc_type'], d['kind'], d['read_from_image'], d['tables']) for d in h['documents']]}")
    costs = ok(c.get("/api/costs"))
    agree = ok(c.get("/api/agreement"))
    print(f"estimated ${costs['total_usd']:.2f} in {costs['calls']} calls, ${costs['per_hospital_usd']} a hospital | two reviewers: {agree['both']} passages, "
          f"agree {agree['agree_share']}, kappa {agree['kappa']} | versions {len(ok(c.get('/api/codebook/versions')))} | "
          f"suggestions {len(ok(c.get('/api/codebook/suggestions'))['open'])} | sample folders left to add: {[s['id'] for s in ok(c.get('/api/samples')) if not s['added']]}")
    page, m = ok(c.get("/api/feedback")), ok(c.get("/api/measures"))
    still = ok(c.get("/api/hospitals/9_903/stability"))
    print(f"feedback: {page['changes']['totals']} | blind check {page['blind']['accepted']} accepted, {page['blind']['rejected']} rejected | "
          f"unsure reasons {[(r['reason'][:28], r['count']) for r in page['unsure']['reasons'][:4]]}")
    print(f"audit {[(g['group'], g['reviewed'], g['kept']) for g in page['audit']['groups']]} shares {page['audit']['audit']['by_domain']} | "
          f"flags {[(x['name'], x['disagreed'], x['checked']) for x in ok(c.get('/api/codebook/suggestions'))['flags']]}")
    print(f"declined {[(k['kind'], k['count']) for k in m['declined']['kinds']]} | reported actions {m['prior']['actions']}, {m['prior']['measured']} with a figure | "
          f"voiced {m['voiced']} | gaps {m['gaps']} | shared text {[(r['hospital'][:22], r['doc_type'], r['share']) for r in m['shared']['rows']]}")
    print("also checked by a stronger model and still waiting:", [(h["id"], sum(1 for f in ok(c.get("/api/run/" + h["id"]))["findings"] if (f.get("second_look") or {}).get("strong") and f["final"] == "pending")) for h in ok(c.get("/api/hospitals"))])
    print(f"stability {still and (still['runs'], still['findings'], still['stable_share'], len(still['unstable']))} | "
          f"features seen {[(h['id'], [k for k, v in (ok(c.get('/api/run/' + h['id']))['manifest'].get('features') or {}).items() if v is True or v == 'own_category']) for h in ok(c.get('/api/hospitals'))]}")
    db.conn.close()


if __name__ == "__main__":
    main()
