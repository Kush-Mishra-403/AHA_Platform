# Runs once inside the web page, in the shareable mock. It starts the same server the live version uses,
# with the stand-in in place of the AI model, and hands the page two functions: `handle` answers one request,
# and `pump` runs the queued hospitals to the end. There is no network and no second thread in here.
import base64
import io
import json
import os
import sys

os.environ.update(CT_PROVIDER="mock", CT_STANDALONE="1", CT_DATA="/srv/data", CT_SECRET="mock")
sys.path[:0] = ["/srv/lib", "/srv/app"]

from werkzeug.test import Client  # noqa: E402

from app.server import jobs  # noqa: E402
from app.server.app import create_app  # noqa: E402

app = create_app(start_worker=False)
client = Client(app)
steps = []
jobs.on_progress = lambda run_id, stage, done, total: steps.append({"run": run_id, "stage": stage, "done": done, "total": total})


def handle(method, path, body, form):
    """One request, as the web app would send it to a server. `form` carries uploaded files, base64-encoded."""
    options = {}
    if form:
        sent = json.loads(form)
        data = {}
        for key, value in sent["fields"]:
            data.setdefault(key, []).append(value)
        for f in sent["files"]:
            data.setdefault(f["field"], []).append((io.BytesIO(base64.b64decode(f["b64"])), f["name"]))
        options = {"data": data, "content_type": "multipart/form-data"}
    elif body:
        options = {"data": body, "content_type": "application/json"}
    response = client.open(path, method=method, **options)
    return json.dumps({"status": response.status_code, "type": response.content_type or "", "text": response.get_data(as_text=True)})


def pump():
    """Run every queued hospital. Returns the steps each run went through, so the page can play them back."""
    steps.clear()
    ran = []
    while True:
        job = app.db.one("SELECT * FROM runs WHERE status = 'queued' ORDER BY queued LIMIT 1")
        if not job:
            if app.worker.check_waiting():           # a batch is back: its run goes on
                continue
            break
        app.worker.one(job)
        ran.append(job["id"])
    return json.dumps({"runs": ran, "steps": steps})
