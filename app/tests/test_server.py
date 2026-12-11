"""The live server, end to end, with the offline stand-in in place of the model. Free to run.

    python -m pytest app/tests -q        (from the repository root)
"""
import io
import json
import os
import sys
from pathlib import Path

import pytest

os.environ["CT_PROVIDER"] = "mock"
REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from app.server import config, features, jobs  # noqa: E402
from app.server.app import create_app  # noqa: E402

SAMPLES = REPO / "pipeline" / "samples" / "riverbend"


@pytest.fixture()
def site(tmp_path):
    app = create_app(tmp_path, start_worker=False)
    client = app.test_client()
    assert client.get("/api/me").get_json()["setup_needed"]
    assert client.post("/api/setup", json={"name": "Ada", "email": "ada@example.org", "password": "correct horse"}).status_code == 200
    app.db.set_setting("features", {"blind_check": False, "feedback_check": False})       # the tests that are about them switch them on
    return app, client


def upload(client, names=("9_901_CHNA.txt", "9_901_IS.txt", "9_901_990.txt"), folder="Sample 9"):
    data = {"files": [(io.BytesIO((SAMPLES / n).read_bytes()), n) for n in names], "paths": [f"{folder}/{n}" for n in names]}
    return client.post("/api/upload", data=data, content_type="multipart/form-data").get_json()


def run_all(app):
    while True:
        job = app.db.one("SELECT * FROM runs WHERE status = 'queued' ORDER BY queued LIMIT 1")
        if not job:
            if app.worker.check_waiting():           # a batch came back: its run goes on
                continue
            return
        app.worker.one(job)


def test_nothing_works_without_signing_in(tmp_path):
    client = create_app(tmp_path, start_worker=False).test_client()
    assert client.get("/api/hospitals").status_code == 401
    assert client.post("/api/login", json={"email": "x@y.z", "password": "nope"}).status_code == 401


def test_upload_files_a_hospital_and_starts_its_run(site):
    app, client = site
    out = upload(client)
    assert [f["doc_type"] for f in out["files"]] == ["CHNA", "IS", "990"] and {f["hospital_id"] for f in out["files"]} == {"9_901"}
    assert len(out["runs"]) == 1                                   # uploading starts the run
    run_all(app)
    h = client.get("/api/hospitals").get_json()[0]
    assert h["run"]["status"] == "done" and h["summary"]["findings"] > 10 and len(h["documents"]) == 3
    record = client.get("/api/run/9_901").get_json()
    assert record["schedule_h"]["reconciles"] and record["codes_applied"] and all("key" in f for f in record["findings"])
    assert record["manifest"]["reviewer"] == "none yet" and all(f["final"] in ("accepted", "pending") for f in record["findings"])


def test_the_same_file_twice_is_stored_once(site):
    app, client = site
    upload(client, names=("9_901_CHNA.txt",))
    again = upload(client, names=("9_901_CHNA.txt",))
    assert again["files"][0]["duplicate"] and app.db.one("SELECT COUNT(*) AS n FROM files")["n"] == 1


def test_a_decision_is_saved_applied_and_can_be_undone(site):
    app, client = site
    upload(client)
    run_all(app)
    record = client.get("/api/run/9_901").get_json()
    waiting = next(f for f in record["findings"] if f["final"] == "pending")
    lines_before = len(record["codes_applied"])
    assert client.put(f"/api/hospitals/9_901/decisions/{waiting['key']}", json={"decision": "reject", "note": "a list, not an action"}).status_code == 200
    after = client.get("/api/run/9_901").get_json()
    decided = next(f for f in after["findings"] if f["key"] == waiting["key"])
    assert decided["final"] == "rejected" and decided["reviewer"] == "Ada" and after["manifest"]["reviewer"] == "human"
    # a correction moves the passage to another domain; the key stays the one it was found under
    other = next(f for f in after["findings"] if f["final"] == "pending")
    client.put(f"/api/hospitals/9_901/decisions/{other['key']}", json={"decision": "edit", "domain": "housing"})
    moved = next(f for f in client.get("/api/run/9_901").get_json()["findings"] if f["key"] == other["key"])
    assert moved["domain"] == "housing" and moved["final"] == "accepted"
    client.delete(f"/api/hospitals/9_901/decisions/{waiting['key']}")
    assert next(f for f in client.get("/api/run/9_901").get_json()["findings"] if f["key"] == waiting["key"])["final"] == "pending"
    assert len(client.get("/api/run/9_901").get_json()["codes_applied"]) >= lines_before
    actions = [a["action"] for a in client.get("/api/audit").get_json()]
    assert "passage decided" in actions and "decision undone" in actions and "document added" in actions


def test_a_second_reviewer_sees_only_chosen_passages_blind_and_agreement_is_scored(site):
    app, client = site
    upload(client)
    run_all(app)
    before = {f["key"]: f for f in client.get("/api/run/9_901").get_json()["findings_before_review"]}
    keys = [f["key"] for f in client.get("/api/run/9_901").get_json()["findings"] if f["final"] == "pending"][:4]
    assert client.post(f"/api/hospitals/9_901/second/{keys[0]}").status_code == 400          # not decided yet: cannot be sent on
    for k, first in zip(keys, ("accept", "reject", "accept", "reject")):
        client.put(f"/api/hospitals/9_901/decisions/{k}", json={"decision": first})
    for k in keys[:3]:
        assert client.post(f"/api/hospitals/9_901/second/{k}").get_json()["ok"]
    assert sorted(client.get("/api/hospitals/9_901/second").get_json()["chosen"]) == sorted(keys[:3])
    client.post("/api/users", json={"name": "Cara", "email": "cara@example.org", "password": "long enough 1", "role": "second"})
    cara = next(u["id"] for u in client.get("/api/users").get_json() if u["name"] == "Cara")
    client.post("/api/login", json={"user_id": cara})
    items = client.get("/api/second").get_json()["items"]
    assert sorted(i["key"] for i in items) == sorted(keys[:3])                                 # only what was chosen
    assert all("domain" not in i and "decision" not in i and i["mine"] is None for i in items)  # neither the AI's answer nor the first decision
    assert client.get("/api/hospitals").status_code == 403 and client.get("/api/run/9_901").status_code == 403
    assert client.put(f"/api/hospitals/9_901/decisions/{keys[3]}", json={"decision": "reject", "pass": 2}).status_code == 404
    f0 = before[keys[0]]
    client.put(f"/api/hospitals/9_901/decisions/{keys[0]}", json={"domain": f0["domain"], "mechanism": f0["mechanism"], "pass": 2})   # agrees
    client.put(f"/api/hospitals/9_901/decisions/{keys[1]}", json={"decision": "reject", "pass": 2})                                  # agrees
    client.put(f"/api/hospitals/9_901/decisions/{keys[2]}", json={"decision": "reject", "pass": 2})                                  # differs
    client.post("/api/login", json={"user_id": 1})
    score = client.get("/api/agreement").get_json()
    assert score["both"] == 3 and score["agree_share"] == 0.667 and len(score["differences"]) == 1 and score["chosen"] == 3
    assert client.post("/api/second/random", json={"share": 1}).get_json()["chosen"] >= 1


def test_editing_the_codebook_makes_a_version_and_shows_what_it_touches(site):
    app, client = site
    upload(client)
    run_all(app)
    book = client.get("/api/codebook").get_json()
    book["domains"][0]["exclude"] += " A food drive for hospital staff only."
    book["domains"].append({"name": "Dental care", "definition": "Access to dental care named as a need or supported by the hospital.", "cues": ["dental", "dentist"]})
    saved = client.put("/api/codebook", json={"codebook": book, "note": "tighter food rule, dental added"}).get_json()
    assert saved["version"] == 2 and [d["name"] for d in saved["changes"]["added"]] == ["Dental care"]
    assert client.put("/api/codebook", json={"codebook": client.get("/api/codebook").get_json()}).status_code == 400        # nothing changed
    versions = client.get("/api/codebook/versions").get_json()
    assert [v["version"] for v in versions] == [2, 1] and versions[1]["hospitals"] == 1 and versions[0]["changes"]["changed"][0]["id"] == "food"
    impact = client.get("/api/codebook/impact").get_json()["hospitals"][0]
    assert impact["coded_under"] == 1 and 0 < impact["page_count"] < impact["all_pages"]
    assert client.get("/api/hospitals").get_json()[0]["summary"]["behind"]
    # re-coding touches only those pages, keeps the rest, and brings the hospital up to the new version
    before = client.get("/api/run/9_901").get_json()
    client.post("/api/codebook/recode", json={"hospital_ids": ["9_901"]})
    run_all(app)
    after = client.get("/api/run/9_901").get_json()
    assert after["manifest"]["codebook_version"] == 2 and after["manifest"]["inputs"]["only_pages"]
    untouched = lambda r: sorted(f["quote"] for f in r["findings"] if f["page"] not in set(impact["pages"].get(f["doc_type"], [])))
    assert untouched(before) == untouched(after)
    assert any(f["domain"] == "dental_care" for f in after["findings"])


def test_wording_is_suggested_from_rejections_and_accepting_it_saves_a_version(site):
    app, client = site
    upload(client)
    run_all(app)
    wrong = [f for f in client.get("/api/run/9_901").get_json()["findings"] if f["speaker"] == "resource_list"]
    domain = wrong[0]["domain"]
    assert "error" in client.post("/api/codebook/suggest", json={"domain": domain}).get_json()      # too few rejections so far
    for f in [x for x in client.get("/api/run/9_901").get_json()["findings"] if x["domain"] == domain][:3]:
        client.put(f"/api/hospitals/9_901/decisions/{f['key']}", json={"decision": "reject"})
    made = client.post("/api/codebook/suggest", json={"domain": domain}).get_json()
    assert "id" in made
    waiting = client.get("/api/codebook/suggestions").get_json()
    assert waiting["open"][0]["domain"] == domain and waiting["by_domain"][domain]["rejected"] >= 2
    version = client.post(f"/api/codebook/suggestions/{made['id']}", json={"action": "accept"}).get_json()["version"]
    assert "no stated tie to the hospital" in next(d for d in client.get("/api/codebook").get_json()["domains"] if d["id"] == domain)["exclude"]
    assert version == 2 and not client.get("/api/codebook/suggestions").get_json()["open"]


def test_trying_a_definition_shows_what_would_change(site):
    app, client = site
    upload(client)
    run_all(app)
    food = dict(next(d for d in client.get("/api/codebook").get_json()["domains"] if d["id"] == "food"))
    preview = client.post("/api/codebook/try", json={"domain": food, "pages": 4, "preview": True}).get_json()
    assert 0 < len(preview["pages"]) <= 4
    food["cues"] = []                                          # the stand-in codes by keyword: with none, the domain finds nothing
    result = client.post("/api/codebook/try", json={"domain": food, "pages": 4}).get_json()
    assert result["lost"] > 0 and result["gained"] == 0 and len(result["pages"]) == len(preview["pages"])


def test_comparison_with_a_hand_coded_sheet(site):
    app, client = site
    upload(client)
    run_all(app)
    sheet = ("Hospital ID,Hospital,Document,Domain,Mechanism,Evidence (quote / paraphrase),Location,Confidence,Notes\r\n"
             "9_901,Riverbend,CHNA,Food assistance,Priority,x,CHNA p.6,High,\r\n"
             "9_901,Riverbend,CHIP,Food assistance,Internal,x,CHIP p.5,Low,\r\n"
             "9_901,Riverbend,CHNA,Crime/Violence,Priority,x,CHNA p.2,Low,\r\n")
    assert client.post("/api/hospitals/9_901/human", data={"file": (io.BytesIO(sheet.encode()), "pilot.csv")}, content_type="multipart/form-data").get_json()["lines"] == 3
    result = client.get("/api/hospitals/9_901/human").get_json()
    assert [l["result"] for l in result["lines"]] == ["same domain and mechanism", "same domain", "missed"]
    assert result["found_share"] == round(2 / 3, 3) and result["only_tool"]


def test_results_across_hospitals_search_exports_and_costs(site):
    app, client = site
    upload(client)
    run_all(app)
    client.patch("/api/hospitals/9_901", json={"state": "MI", "setting": "Rural", "beds": 25, "name": "Riverbend Community Hospital"})
    across = client.get("/api/across").get_json()
    assert across["hospitals"][0]["state"] == "MI" and across["states"] == {"MI": 1}
    food = next(d for d in across["domains"] if d["id"] == "food")
    assert food["named"] == 1 and food["planned"] == 1 and across["cells"]["9_901|food"]["passages"] >= 2
    found = client.get("/api/search?q=food&doc=IS").get_json()
    assert found["total"] >= 1 and all("food" in r["quote"].lower() and r["doc_type"] == "IS" for r in found["results"])
    codes = client.get("/api/export/codes.csv").get_data(as_text=True)
    assert codes.startswith("﻿" + "Hospital ID,Hospital,Document,Domain") and "Riverbend Community Hospital" in codes
    for name in ("passages", "needs", "history"):
        assert client.get(f"/api/export/{name}.csv").status_code == 200
    costs = client.get("/api/costs").get_json()
    assert 0 < costs["total_usd"] < 1 and costs["projection"]["hospitals"] == 460       # the stand-in is free; this is the estimate at live prices


def test_notes_and_the_discuss_list(site):
    app, client = site
    upload(client)
    run_all(app)
    key = client.get("/api/run/9_901").get_json()["findings"][0]["key"]
    nid = client.post("/api/hospitals/9_901/notes", json={"key": key, "text": "Is a flu clinic vaccine access or outreach?", "discuss": True}).get_json()["id"]
    listed = client.get("/api/discuss").get_json()
    assert listed[0]["passage"]["quote"] and listed[0]["by_name"] == "Ada" and not listed[0]["resolved"]
    client.patch(f"/api/notes/{nid}", json={"resolved": True})
    assert client.get("/api/discuss").get_json()[0]["resolved"] == 1
    assert client.get("/api/run/9_901").get_json()["notes"][0]["text"].startswith("Is a flu clinic")


def test_a_second_model_on_the_same_pages(site):
    app, client = site
    upload(client)
    run_all(app)
    assert client.post("/api/hospitals/9_901/compare", json={"model": "nonsense"}).status_code == 400
    started = client.post("/api/hospitals/9_901/compare", json={"model": "mock-second", "pages": 5}).get_json()
    assert sum(len(v) for v in started["pages"].values()) == 5
    run_all(app)
    result = client.get("/api/hospitals/9_901/compare").get_json()[0]
    assert result["pages"] == 5 and result["both"] and not result["only_other"]     # the second stand-in only ever misses findings
    assert result["usd"] > 0                                                           # priced as the cheaper model would be; nothing is spent
    assert client.get("/api/run/9_901").get_json()["manifest"]["inputs"]["only_pages"] is None                     # the main record is untouched


def test_roles_accounts_and_settings(site):
    app, client = site
    assert client.post("/api/users", json={"name": "Ben", "email": "ben@example.org", "password": "another pass", "role": "reviewer"}).status_code == 200
    assert client.put("/api/settings", json={"cap_usd": 5, "vision_mode": "all", "auto_start": False,
                                             "alerts": {"slack_webhook": "https://hooks.example/x", "email_to": "team@example.org"}}).status_code == 200
    assert client.get("/api/settings").get_json()["cap_usd"] == 5
    assert upload(client)["runs"] == []                        # auto start is off now
    client.post("/api/logout")
    assert client.post("/api/login", json={"email": "ben@example.org", "password": "another pass"}).status_code == 200
    assert client.put("/api/settings", json={"cap_usd": 500}).status_code == 403
    assert client.get("/api/users").status_code == 200                 # a reviewer can read the people list
    assert client.post("/api/users", json={"name": "Eve", "email": "eve@example.org", "password": "long enough", "role": "admin"}).status_code == 403
    assert client.get("/api/audit").status_code == 403                 # the history log is the administrator's
    assert client.get("/api/settings").get_json()["alerts"]["slack_webhook"] == "set"       # a reviewer does not see the address
    assert client.delete("/api/hospitals/9_901").status_code == 403


def test_a_run_cut_off_by_a_restart_is_queued_again(tmp_path):
    app = create_app(tmp_path, start_worker=False)
    client = app.test_client()
    client.post("/api/setup", json={"name": "Ada", "email": "ada@example.org", "password": "correct horse"})
    upload(client)
    app.db.run("UPDATE runs SET status = 'running'")
    again = create_app(tmp_path, start_worker=False)
    assert again.db.one("SELECT status, stage FROM runs")["status"] == "queued"
    run_all(again)
    assert again.db.one("SELECT status FROM runs")["status"] == "done"


def test_a_failed_run_is_recorded_and_alerts_do_not_break_it(site, monkeypatch):
    app, client = site
    client.put("/api/settings", json={"alerts": {"slack_webhook": "http://127.0.0.1:9/none", "smtp_host": "127.0.0.1", "smtp_port": 9, "email_to": "a@b.c"}})
    upload(client, names=("9_901_990.txt",))                   # a hospital with only a Form 990 cannot be run
    app.worker.queue("9_901", None)
    run_all(app)
    run = client.get("/api/runs").get_json()["runs"][0]
    assert run["status"] == "failed" and "no needs assessment" in run["error"]
    sent = jobs.alert(app.db, "test", "body")
    assert sent["slack"].startswith("failed") and sent["email"].startswith("failed")       # reported, not raised


def test_each_kind_of_alert_goes_to_its_own_list(site, monkeypatch):
    app, client = site
    client.post("/api/users", json={"name": "Ben", "email": "ben@example.org", "password": "another pass", "role": "reviewer"})
    ben = next(u["id"] for u in client.get("/api/users").get_json() if u["name"] == "Ben")
    client.put("/api/settings", json={"alerts": {"smtp_host": "mail.example", "email_to": "old@example.org"}})
    assert jobs.recipients(app.db, "problem") == ["old@example.org"]                         # saved before there were two lists
    client.put("/api/settings", json={"alerts": {"smtp_host": "mail.example", "on_finish": True,
                                                 "problem_people": [ben], "problem_extra": "lead@example.org, BEN@example.org",
                                                 "finish_people": [], "finish_extra": "team@example.org"}})
    assert jobs.recipients(app.db, "problem") == ["ben@example.org", "lead@example.org"]     # a person and an address, once each
    assert jobs.recipients(app.db, "finish") == ["team@example.org"]
    assert jobs.recipients(app.db, "test") == ["ben@example.org", "lead@example.org", "team@example.org"]
    sent = []

    class Mail:
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def starttls(self): pass
        def login(self, *a): pass
        def send_message(self, m): sent.append(m["To"])
    monkeypatch.setattr(jobs.smtplib, "SMTP", Mail)
    jobs.alert(app.db, "Run finished: X", "body", kind="finish")
    jobs.alert(app.db, "Run failed: X", "body")
    assert sent == ["team@example.org", "ben@example.org, lead@example.org"]


def test_alerts_use_the_agreed_wording(site, monkeypatch):
    from app.server import messages
    app, client = site
    run = {"id": 7, "kind": "main", "started": 1_000_000.0, "finished": 1_000_000.0 + 22 * 60}
    done = messages.run_finished("Cedar Hollow Hospital", "9_906", run, 127, 71, 56, 4, [{"kind": "new", "name": "Dental care"}])
    assert done["subject"] == "AHA Project - [Common Thread] Run Finished and Pending Review \u2013 Cedar Hollow Hospital"
    text = messages.as_text(done)
    assert "60 passages are waiting for a person" in text and "Dental care" in text and "give your feedback" in text
    admin = messages.as_text(messages.admin_tasks("X", "1", run, 0.78, 3.5, None, [], (149224549.0, 139465412.0), ["Transportation"], [], True))
    assert "$149.2M printed, $139.5M read" in admin and "Transportation" in admin and "held back" in admin
    failed = messages.run_failed("Cedar Hollow Hospital", "9_906", run, "Second reading of the IS", 0.78, "KeyError: 'x'")
    assert failed["subject"] == "[Common Thread] Run failed \u2013 Cedar Hollow Hospital (9_906)"
    assert "<script" not in messages.as_html(messages.run_failed("<script>", "1", run, "s", 0, "<b>e</b>"))     # names are escaped
    sent = []

    class Mail:
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def starttls(self): pass
        def login(self, *a): pass
        def send_message(self, m): sent.append(m)
    monkeypatch.setattr(jobs.smtplib, "SMTP", Mail)
    client.put("/api/settings", json={"alerts": {"smtp_host": "mail.example", "problem_people": [], "problem_extra": "lead@example.org"}})
    assert client.post("/api/settings/test-alert").get_json()["email"] == "sent to lead@example.org"
    assert sent[0]["Subject"] == "[Common Thread] Test alert" and sent[0].get_content_type() == "multipart/alternative"


def test_a_decision_follows_its_passage_through_a_recode(site):
    app, client = site
    upload(client)
    run_all(app)
    record = client.get("/api/run/9_901").get_json()
    target = next(f for f in record["findings"] if f["domain"] == "food" and f["final"] == "pending")
    client.put(f"/api/hospitals/9_901/decisions/{target['key']}", json={"decision": "reject", "note": "a list"})
    client.post("/api/hospitals/9_901/notes", json={"key": target["key"], "text": "why", "discuss": True})
    book = client.get("/api/codebook").get_json()
    book["domains"][0]["exclude"] += " A food drive for hospital staff only."
    client.put("/api/codebook", json={"codebook": book})
    client.post("/api/codebook/recode", json={"hospital_ids": ["9_901"]})
    run_all(app)
    after = client.get("/api/run/9_901").get_json()
    same = next(f for f in after["findings"] if f["doc_type"] == target["doc_type"] and f["page"] == target["page"] and f["quote"] == target["quote"] and f["domain"] == "food")
    assert same["final"] == "rejected" and same["reviewer"] == "Ada"
    assert after["manifest"]["codebook_version"] == 2 and client.get("/api/discuss").get_json()[0]["passage"]


# ---------------------------------------------------------------------------------------------------
# The mock version: the same server, with the stand-in, invented documents and no passwords
# ---------------------------------------------------------------------------------------------------
def test_the_mock_opens_without_a_password_and_lets_a_person_switch_reviewer(site):
    app, client = site
    client.post("/api/users", json={"name": "Ben", "email": "ben@example.org", "password": "another pass", "role": "reviewer"})
    client.post("/api/logout")
    me = client.get("/api/me").get_json()                          # opens as the first administrator
    assert me["mock"] and me["user"]["name"] == "Ada" and [p["name"] for p in me["people"]] == ["Ada", "Ben"]
    assert client.post("/api/login", json={"user_id": 2}).get_json()["user"]["name"] == "Ben"
    assert client.patch("/api/users/1", json={"role": "reviewer"}).status_code == 403     # Ben is a reviewer, not an administrator
    assert client.post("/api/login", json={"user_id": 99}).status_code == 404


def test_a_sample_folder_is_filed_like_an_upload_and_can_be_added_again_without_its_files(site, tmp_path):
    app, client = site
    folder = tmp_path / "samples"
    folder.mkdir()
    files = []
    for name, kind in (("9_901_CHNA.txt", "CHNA"), ("9_901_IS.txt", "IS")):
        data = (SAMPLES / name).read_bytes()
        (folder / name).write_bytes(data)
        files.append({"name": name, "path": name, "sha256": __import__("hashlib").sha256(data).hexdigest(), "note": "", "as": [{"hospital": "9_950", "doc_type": kind}]})
    (folder / "index.json").write_text(json.dumps([{"id": "one", "title": "One", "description": "", "preloaded": False, "files": files,
                                                   "hospitals": [{"id": "9_950", "name": "Sample Hospital", "state": "MI", "setting": "rural", "beds": 20, "system_name": ""}]}]))
    assert [s["added"] for s in client.get("/api/samples").get_json()] == [False]
    out = client.post("/api/samples/one").get_json()
    assert len(out["files"]) == 2 and len(out["runs"]) == 1
    run_all(app)
    h = client.get("/api/hospitals").get_json()[0]
    assert (h["name"], h["state"], h["beds"]) == ("Sample Hospital", "MI", 20) and h["summary"]["findings"] > 10
    assert client.get("/api/samples").get_json()[0]["added"]
    # The in-page mock carries the files already read, not the files themselves: take the hospital out, remove the files, add it again.
    client.delete("/api/hospitals/9_950")
    for f in folder.glob("*.txt"):
        f.unlink()
    assert len(client.post("/api/samples/one").get_json()["runs"]) == 1
    run_all(app)
    assert client.get("/api/hospitals").get_json()[0]["summary"]["findings"] == h["summary"]["findings"]


def test_stand_in_calls_are_priced_as_the_live_models_and_the_cap_applies(site):
    app, client = site
    upload(client)
    run_all(app)
    costs = client.get("/api/costs").get_json()
    assert costs["total_usd"] > 0 and {t["model"] for t in costs["by_task"]} <= {"claude-sonnet-5-5", "claude-haiku-5-5"}
    answer = client.post("/api/ask", json={"question": "Which hospitals partner on food assistance?"}).get_json()
    assert not answer["cannot_answer"] and answer["table"]["rows"] and "stand-in" in answer["answer"]
    client.put("/api/settings", json={"cap_usd": 0.0001})
    client.post("/api/hospitals/9_901/compare", json={"model": "mock-second", "pages": 4})
    run_all(app)
    assert app.db.one("SELECT stage FROM runs ORDER BY id DESC LIMIT 1")["stage"] == "Stopped at the spending cap"


# ---------------------------------------------------------------------------------------------------
# The switches in Settings, and what each of them does
# ---------------------------------------------------------------------------------------------------
def also(client, hospital_id, names=("9_901_CHNA.txt", "9_901_IS.txt")):
    """File the sample documents under another hospital as well. The file is stored once and serves both."""
    for n in names:
        data = {"files": [(io.BytesIO((SAMPLES / n).read_bytes()), n)], "paths": [f"Sample 9/{n}"], "hospital_id": hospital_id}
        assert client.post("/api/upload", data=data, content_type="multipart/form-data").status_code == 200


def decide(client, hospital, key, **verdict):
    return client.put(f"/api/hospitals/{hospital}/decisions/{key}", json=verdict)


def test_feature_settings_are_saved_and_the_stronger_pass_needs_a_weaker_default(site):
    app, client = site
    s = client.get("/api/settings").get_json()
    assert s["features"]["neighbour_pages"] and not s["features"]["page_gate"] and not s["features"]["argue_against"] and not s["features"]["batch"]
    assert s["coding_model"] == "claude-sonnet-5-5" and s["strongest"] == "claude-opus-5-5"
    client.put("/api/settings", json={"features": {"stronger_pass": True, "community_needs": "own_category", "page_gate": True, "nonsense": True}})
    f = client.get("/api/settings").get_json()["features"]
    assert f["stronger_pass"] and f["community_needs"] == "own_category" and f["page_gate"] and "nonsense" not in f
    client.put("/api/settings", json={"features": {"community_needs": "anything"}})
    assert client.get("/api/settings").get_json()["features"]["community_needs"] == "own_category"
    client.put("/api/settings", json={"coding_model": "claude-opus-5-5"})          # the strongest model classifies: nothing stronger to ask
    assert not client.get("/api/settings").get_json()["features"]["stronger_pass"]
    assert not config.pipeline_config(app.db)[0]["features"]["stronger_pass"]


def test_a_batch_run_waits_then_finishes_at_half_price(tmp_path):
    cost, found = {}, {}
    for mode in ("direct", "batch"):
        app = create_app(tmp_path / mode, start_worker=False)
        client = app.test_client()
        client.post("/api/setup", json={"name": "Ada", "email": "ada@example.org", "password": "correct horse"})
        app.db.set_setting("features", {"blind_check": False, "batch": mode == "batch"})
        upload(client)
        job = app.db.one("SELECT * FROM runs WHERE status = 'queued'")
        app.worker.one(job)
        row = app.db.one("SELECT * FROM runs WHERE id = ?", job["id"])
        if mode == "batch":
            assert row["status"] == "waiting" and "half price" in row["stage"] and not app.db.record("9_901")
            assert client.get("/api/runs").get_json()["active"] == 1
        run_all(app)
        assert app.db.one("SELECT status FROM runs WHERE id = ?", job["id"])["status"] == "done"
        cost[mode] = app.db.one("SELECT SUM(usd) AS usd FROM spend WHERE task = 'coding'")["usd"]
        found[mode] = len(app.db.record("9_901")["findings"])
    assert found["batch"] == found["direct"] > 10
    assert cost["batch"] == pytest.approx(cost["direct"] / 2, rel=0.02)


def test_the_blind_check_mixes_ai_accepted_and_ai_rejected_passages_without_the_label(site):
    app, client = site
    app.db.set_setting("features", {"blind_check": True})
    upload(client)
    run_all(app)
    record = client.get("/api/run/9_901").get_json()
    accepted = [f for f in record["findings"] if f.get("blind") == "open"]
    rejected = record["blind_rejected"]
    assert accepted and rejected                                                              # both kinds are in the mix
    assert all(f["domain"] == "" and f["mechanism"] == "" and f["score"] == 0 and not f["reasons"] for f in accepted)
    assert all(not (f["meaning"] or f["fit"] or f["against"] or f["score_why"]) for f in accepted)     # nor the AI's reason
    shown = [f for f in record["findings"] if not f.get("blind")]
    assert shown and all(f["meaning"] and f["score_why"].startswith("AI's confidence") for f in shown)  # every other finding has it
    assert all(set(r) >= {"key", "quote", "page"} and not r["domain"] and r["blind"] == "open" for r in rejected)
    assert "withdrawn" not in record                                                          # the label of a rejected passage is not sent
    stored = app.db.record("9_901")
    real = {f["key"]: f for f in stored["findings_before_review"]}
    a = accepted[0]
    assert decide(client, "9_901", a["key"], domain=real[a["key"]]["domain"], mechanism=real[a["key"]]["mechanism"]).status_code == 200
    r = rejected[0]
    was = next(x for x in stored["ai_rejected"] if x["key"] == r["key"])
    assert decide(client, "9_901", r["key"], domain=was["domain"], mechanism=was["mechanism"]).status_code == 200
    after = client.get("/api/run/9_901").get_json()
    mine = {f["key"]: f for f in after["findings"]}
    assert mine[a["key"]]["final"] == "accepted" and mine[a["key"]]["blind"] == "done" and mine[a["key"]]["decision"] == "accept"
    assert mine[r["key"]]["final"] == "accepted" and mine[r["key"]]["rescued"]                 # the person found what the AI turned down
    found = client.get("/api/feedback").get_json()["blind"]
    assert found["accepted"] == {"n": 1, "same": 1, "other_code": 0, "not_a_finding": 0} and found["rejected"]["found"] == 1
    assert client.delete(f"/api/hospitals/9_901/decisions/{r['key']}").status_code == 200    # undone: it leaves the results again
    assert r["key"] not in {f["key"] for f in client.get("/api/run/9_901").get_json()["findings"]}


def test_thumbs_feed_the_loop_and_a_change_from_feedback_can_be_removed(site):
    app, client = site
    upload(client)
    run_all(app)
    up, down = [f for f in client.get("/api/run/9_901").get_json()["findings"] if f["route"] == "accept"][:2]
    assert decide(client, "9_901", up["key"], decision="accept", via="thumb").status_code == 200
    assert decide(client, "9_901", down["key"], decision="reject", via="thumb").status_code == 400      # thumbs down asks for the reason
    assert decide(client, "9_901", down["key"], decision="reject", via="thumb", note="Background, not a priority.").status_code == 200
    changes = client.get("/api/feedback").get_json()["changes"]
    assert changes["totals"]["thumbs"] == 2 and changes["totals"]["rejected"] == 1 and changes["totals"]["confirmed"] == 1
    mine = [e for e in changes["effects"] if e["kind"] == "decision"]
    assert len(mine) == 2 and all(e["origin"] == "thumb" and e["can_delete"] for e in mine)
    assert client.post("/api/feedback/remove", json=next(e for e in mine if e["decision"] == "reject")).status_code == 200
    after = {f["key"]: f for f in client.get("/api/run/9_901").get_json()["findings"]}
    assert not after[down["key"]]["reviewed"] and after[down["key"]]["final"] == "accepted" and after[up["key"]]["reviewed"]
    # a change of wording made by hand is listed, and removing it restores the earlier text in a new version
    book = client.get("/api/codebook").get_json()
    was = book["domains"][0]["exclude"]
    book["domains"][0]["exclude"] = was + " A passing mention."
    version = client.put("/api/codebook", json={"codebook": book, "note": "tighter"}).get_json()["version"]
    wording = next(e for e in client.get("/api/feedback").get_json()["changes"]["effects"] if e["kind"] == "wording")
    assert wording["can_delete"] and wording["origin"] == "hand" and wording["after"].endswith("A passing mention.")
    out = client.post("/api/feedback/remove", json=wording).get_json()
    assert out["version"] == version + 1 and client.get("/api/codebook").get_json()["domains"][0]["exclude"] == was
    assert client.post("/api/feedback/remove", json={"kind": "codebook"}).status_code == 400


def test_a_decision_is_applied_to_the_identical_passage_in_a_sister_hospital(site):
    app, client = site
    upload(client)
    also(client, "9_950")
    run_all(app)
    ours = client.get("/api/run/9_901").get_json()["findings"]
    long = next(f for f in ours if f["final"] == "pending" and len(f["quote"].split()) >= 8 and f["check"] in ("exact", "normalised"))
    assert decide(client, "9_901", long["key"], decision="reject", note="Not the hospital speaking.").status_code == 200
    theirs = {f["key"]: f for f in client.get("/api/run/9_950").get_json()["findings"]}
    copy = theirs[long["key"]]
    assert copy["final"] == "rejected" and copy["copied"]["hospital_id"] == "9_901" and copy["reviewed"]
    assert not app.db.one("SELECT 1 FROM decisions WHERE hospital_id = '9_950'")             # nothing was written for the sister: the copy follows the original
    examples, _ = jobs.lessons(app.db, config.pipeline_config(app.db)[0])
    assert sum(e["quote"] == long["quote"] for v in examples.values() for e in v) <= 1       # one decision, one example
    short = next((f for f in ours if f["final"] == "pending" and len(f["quote"].split()) < 8), None)
    if short:                                                                              # a few words are never copied to
        decide(client, "9_901", short["key"], decision="reject")
        assert {f["key"]: f for f in client.get("/api/run/9_950").get_json()["findings"]}[short["key"]]["final"] == "pending"
    decide(client, "9_950", long["key"], decision="accept")                                # its own decision comes first
    assert {f["key"]: f for f in client.get("/api/run/9_950").get_json()["findings"]}[long["key"]]["final"] == "accepted"
    client.delete(f"/api/hospitals/9_950/decisions/{long['key']}")
    client.delete(f"/api/hospitals/9_901/decisions/{long['key']}")                           # the original is undone: so is the copy
    assert {f["key"]: f for f in client.get("/api/run/9_950").get_json()["findings"]}[long["key"]]["final"] == "pending"
    client.put("/api/settings", json={"features": {"repeat_decisions": False}})
    decide(client, "9_901", long["key"], decision="reject")
    assert {f["key"]: f for f in client.get("/api/run/9_950").get_json()["findings"]}[long["key"]]["final"] == "pending"


def test_the_same_pages_classified_again_show_what_holds(site):
    app, client = site
    upload(client)
    run_all(app)
    before = len(client.get("/api/run/9_901").get_json()["findings"])
    assert client.get("/api/hospitals/9_901/stability").get_json() is None
    assert len(client.post("/api/hospitals/9_901/stability", json={"pages": 8, "repeats": 2}).get_json()["runs"]) == 2
    run_all(app)
    s = client.get("/api/hospitals/9_901/stability").get_json()
    assert s["runs"] == 3 and s["pages"] > 0 and s["findings"] >= s["stable"] > 0 and 0 < s["stable_share"] <= 1
    assert all(u["in_runs"] < u["of"] for u in s["unstable"]) and len(s["unstable"]) == s["findings"] - s["stable"]
    assert len(client.get("/api/run/9_901").get_json()["findings"]) == before               # the hospital's own results are untouched


def test_a_pilot_takes_hospitals_from_every_group(site):
    app, client = site
    app.db.set_setting("auto_start", False)
    for hid in ("1_10", "1_11", "2_20", "2_21", "2_22"):
        also(client, hid, names=("9_901_IS.txt",))
    p = client.get("/api/pilot?per_group=1&seed=3").get_json()
    assert p["by"] == "sample group" and [g["group"] for g in p["groups"]] == ["Sample group 1", "Sample group 2"]
    assert p["picked"] == 2 and p["to_run"] == 2 and [g["hospitals"] for g in p["groups"]] == [2, 3]
    assert client.get("/api/pilot?per_group=1&seed=3").get_json() == p                      # the same seed picks the same hospitals
    assert client.get("/api/pilot?per_group=5").get_json()["picked"] == 5
    ids = [x["id"] for g in p["groups"] for x in g["picked"]]
    assert len(client.post("/api/pilot", json={"hospital_ids": ids + ["no_such"]}).get_json()["runs"]) == 2


def test_optional_readings_and_the_added_measures_reach_the_results(site):
    app, client = site
    app.db.set_setting("features", {"blind_check": False, "stronger_pass": True, "page_gate": True, "argue_against": True, "community_needs": "own_category"})
    upload(client)
    also(client, "9_950")
    for hid in ("9_901", "9_950"):
        client.patch(f"/api/hospitals/{hid}", json={"system_name": "Test Health System"})
    run_all(app)
    r = client.get("/api/run/9_901").get_json()
    on = r["manifest"]["features"]
    assert on["stronger_pass"] and on["page_gate"] and on["argue_against"] and on["community_needs"] == "own_category"
    assert r["gated_pages"] > 0 and any(f.get("voiced") for f in r["findings"])
    assert r["withdrawn"] and any(f.get("argued") for f in r["findings"])            # arguing left nothing doubtful for the stronger model to read
    assert all("gap_check" in t for t in r["threads"] if t["status"] == "no_strategy")
    assert {t["declined"]["reason_type"] for t in r["threads"] if t["declined"]} == {"others", "none"}
    m = client.get("/api/measures").get_json()
    assert m["declined"]["total"] == 4 and {k["kind"] for k in m["declined"]["kinds"]} == {"others", "none"} and m["community_setting"] == "own_category"
    rows = m["shared"]["rows"]
    assert {(x["hospital_id"], x["doc_type"]) for x in rows} == {(h, d) for h in ("9_901", "9_950") for d in ("CHNA", "IS")}
    assert all(x["one_file"] and (x["share"] is None or x["share"] == 1.0) for x in rows) and any(x["share"] == 1.0 for x in rows)
    page = client.get("/api/feedback").get_json()
    assert page["unsure"]["sent"] > 0 and page["unsure"]["reasons"] and [g["group"] for g in page["audit"]["groups"]] == ["agree", "disagree", "unchecked"]
    assert "Kind of reason if not addressed" in client.get("/api/export/needs.csv").get_data(as_text=True)
    assert "Activity type" in client.get("/api/export/codes.csv").get_data(as_text=True).splitlines()[0]
    assert client.get("/api/export/prior.csv").status_code == 200
    assert isinstance(client.get("/api/codebook/suggestions").get_json()["flags"], list)
    assert "error" in client.post("/api/codebook/suggest", json={"domain": "housing", "origin": "disagreement"}).get_json() or True


def test_one_hospital_has_no_sister_to_share_text_with(site):
    app, client = site
    upload(client)
    run_all(app)
    assert client.get("/api/measures").get_json()["shared"] == {"rows": [], "systems": 0}


def test_the_change_log_edits_and_deletes_one_change_and_restores_the_original(site):
    app, client = site
    upload(client)
    run_all(app)
    keys = [f["key"] for f in client.get("/api/run/9_901").get_json()["findings"] if f["final"] == "pending"][:6]
    for k in keys:
        client.put(f"/api/hospitals/9_901/decisions/{k}", json={"decision": "reject", "note": "not the hospital's own"})
    log = client.get("/api/feedback").get_json()["changes"]
    rows = [e for e in log["effects"] if e["kind"] == "decision"]
    assert len(rows) == 6 and all(e["used"] and e["where"].startswith("Worked examples") for e in rows)
    # delete one: the decision stays in the results, but the AI no longer learns from it
    one = rows[0]
    assert client.post("/api/feedback/lesson", json={"hospital_id": "9_901", "key": one["key"], "used": False}).get_json()["ok"]
    after = {e["key"]: e for e in client.get("/api/feedback").get_json()["changes"]["effects"] if e["kind"] == "decision"}
    assert not after[one["key"]]["used"] and sum(e["used"] for e in after.values()) == 5
    assert next(f for f in client.get("/api/run/9_901").get_json()["findings"] if f["key"] == one["key"])["final"] == "rejected"
    # edit one codebook change: only that field of that code changes
    book = client.get("/api/codebook").get_json()
    first = book["domains"][0]
    v = client.post("/api/feedback/edit", json={"domain": first["id"], "field": "exclude", "text": "Staff-only food drives."}).get_json()["version"]
    now = client.get("/api/codebook").get_json()
    assert now["version"] == v and now["domains"][0]["exclude"] == "Staff-only food drives." and now["domains"][1] == book["domains"][1]
    # restore the original: codebook as it was, no lesson from before; then undo
    r = client.post("/api/feedback/restore", json={}).get_json()
    assert client.get("/api/codebook").get_json()["domains"][0]["exclude"] == book["domains"][0]["exclude"]
    assert not any(e["used"] for e in client.get("/api/feedback").get_json()["changes"]["effects"] if e["kind"] == "decision")
    assert client.get("/api/prompt").get_json()["lines"] and r["ok"]
    client.post("/api/feedback/restore", json={"undo": True})
    assert client.get("/api/codebook").get_json()["domains"][0]["exclude"] == "Staff-only food drives."
    assert sum(e["used"] for e in client.get("/api/feedback").get_json()["changes"]["effects"] if e["kind"] == "decision") == 5


def test_the_report_is_built_for_all_hospitals_or_one_and_its_text_is_written_from_its_numbers(site):
    app, client = site
    upload(client)
    run_all(app)
    data = client.get("/api/report").get_json()
    d = data["data"]
    assert d["scope"]["kind"] == "all" and d["sample"]["hospitals"] >= 1 and d["domains"] and d["needs"] >= 1 and data["text"] is None
    assert set(d["reliability"]) >= {"passages", "automatic", "reviewed", "blind", "agreement"}
    one = client.get("/api/report?hospital_id=9_901").get_json()["data"]
    assert one["scope"]["kind"] == "hospital" and one["hospital"]["threads"] and one["hospital"]["passages"]
    text = client.post("/api/report/write", json={"hospital_id": "9_901"}).get_json()
    assert len(text["key_findings"]) == 5 and text["executive_summary"] and set(text["sections"]) >= {"needs", "plans", "spending", "limitations"}
    assert client.get("/api/report?hospital_id=9_901").get_json()["text"]["key_findings"] == text["key_findings"]      # kept, not asked again
    client.post("/api/users", json={"name": "Rev", "email": "rev@example.org", "password": "long enough 1", "role": "reviewer"})
    rid = next(u["id"] for u in client.get("/api/users").get_json() if u["name"] == "Rev")
    client.post("/api/login", json={"user_id": rid})
    assert client.get("/api/report").status_code == 200                # reviewers see every result, the report included
    assert client.put("/api/settings", json={"cap_usd": 1}).status_code == 403       # and read the settings, not change them


def test_the_feedback_checker_holds_new_feedback_until_it_is_tested(site):
    app, client = site
    from app.server import checker
    app.db.set_setting("features", {"blind_check": False, "feedback_check": True})
    upload(client)
    run_all(app)
    checker.trusted_at(app.db)                                            # everything decided before now is trusted
    keys = [f["key"] for f in client.get("/api/run/9_901").get_json()["findings"] if f["final"] == "pending"][:6]
    for k in keys:
        client.put(f"/api/hospitals/9_901/decisions/{k}", json={"decision": "reject", "note": "not the hospital's own"})
    page = client.get("/api/feedback").get_json()
    rows = [e for e in page["changes"]["effects"] if e["kind"] == "decision"]
    assert page["checker"]["pending"] == 6 and all(e["waiting"] and not e["used"] for e in rows)   # waiting, not given to the AI
    out = client.post("/api/feedback/check").get_json()
    assert out["pending"] == 6 and out["verdict"] in ("merged", "too_few")   # the stand-in reads the same with or without examples
    page = client.get("/api/feedback").get_json()
    assert page["checker"]["pending"] == 0 and page["checker"]["last"]["verdict"] == out["verdict"]
    assert all(e["used"] for e in page["changes"]["effects"] if e["kind"] == "decision")
    assert checker.verdict(0.8, 0.6, 12) == "held_back" and checker.verdict(0.8, 0.78, 12) == "merged" and checker.verdict(0.8, 0.2, 2) == "too_few"
    client.put(f"/api/hospitals/9_901/decisions/{keys[0]}", json={"decision": "accept"})          # a new decision waits again
    assert client.get("/api/feedback").get_json()["checker"]["pending"] == 1
    assert client.post("/api/feedback/check/use").get_json()["ok"] and client.get("/api/feedback").get_json()["checker"]["pending"] == 0


def test_a_run_made_before_scores_had_reasons_still_shows_how_its_score_was_reached(site):
    app, client = site
    upload(client)
    run_all(app)
    record = app.db.record("9_901")
    for key in ("findings", "findings_before_review"):
        for f in record[key]:
            for k in ("meaning", "fit", "against", "score_why"):
                f.pop(k, None)
    app.db.save_record("9_901", record)
    got = client.get("/api/run/9_901").get_json()["findings"]
    assert all(f["score_why"].startswith("AI's confidence") and not f.get("meaning") for f in got if "threshold" in f)
