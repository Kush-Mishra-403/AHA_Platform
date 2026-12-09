"""Real examples for the mock: a few real hospitals, with their public documents and the results of a real run.

    python mock/build/real_examples.py export          # from the live tool's data folder into mock/real/ (needs the live data)
    (mock/build/seed.py loads mock/real/ by itself)

mock/real/ holds, for each hospital: its rows from the live database (hospital, files, documents, the runs under the current
codebook with what they spent, and the stored result), the text of every page, and the page pictures with word positions.
The original files are not kept: a run reads the stored page text.
"""
from __future__ import annotations

import io
import json
import shutil
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent          # the mock/ folder
REPO = HERE.parent
REAL = HERE / "real"
LIVE = REPO / "real" / "data"
HOSPITALS = ["1_190", "8_58", "3_202"]     # a combined file fetched from the web, two text files, a scan with its Form 990
LIVE_CODEBOOK = 2                          # the version of the revised codebook in the live tool; it is version 1 in the mock


def smaller(png: bytes) -> bytes:
    """A page picture in 48 colours: a third of the size, and still easy to read."""
    from PIL import Image
    out = io.BytesIO()
    Image.open(io.BytesIO(png)).convert("RGB").quantize(colors=48).save(out, format="PNG", optimize=True)
    return out.getvalue()


def export() -> None:
    db = sqlite3.connect(f"file:{LIVE / 'app.db'}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    rows = lambda sql, *a: [dict(r) for r in db.execute(sql, a)]
    shutil.rmtree(REAL, ignore_errors=True)
    (REAL / "text").mkdir(parents=True)
    out = []
    for hid in HOSPITALS:
        hospital = rows("SELECT * FROM hospitals WHERE id = ?", hid)[0]
        documents = rows("SELECT * FROM documents WHERE hospital_id = ?", hid)
        file_ids = sorted({d["file_id"] for d in documents})
        files = rows(f"SELECT * FROM files WHERE id IN ({','.join('?' * len(file_ids))})", *file_ids)
        runs = rows("SELECT * FROM runs WHERE hospital_id = ? AND kind = 'main' AND status = 'done' AND codebook_version = ? ORDER BY id", hid, LIVE_CODEBOOK)
        record = rows("SELECT * FROM records WHERE hospital_id = ? AND kind = 'main'", hid)[0]
        assert record["codebook_version"] == LIVE_CODEBOOK and record["run_id"] in {r["id"] for r in runs}, hid
        spend = rows(f"SELECT * FROM spend WHERE run_id IN ({','.join('?' * len(runs))})", *[r["id"] for r in runs])
        for f in files:
            f["uploaded_by"] = None
            text = LIVE / "text" / f"{f['id']}.txt"
            if text.exists():
                shutil.copy2(text, REAL / "text" / text.name)
            pages = LIVE / "pages" / str(f["id"])
            if pages.is_dir():
                target = REAL / "pages" / str(f["id"])
                target.mkdir(parents=True, exist_ok=True)
                for p in pages.iterdir():
                    (target / p.name).write_bytes(smaller(p.read_bytes()) if p.suffix == ".png" else p.read_bytes())
        for r in runs:
            r["by"] = None
        out.append({"hospital": hospital, "files": files, "documents": documents, "runs": runs, "record": record, "spend": spend})
        print(f"{hid} {hospital['name']}: {len(files)} files, {len(runs)} runs, ${sum(s['usd'] for s in spend):.4f} spent")
    (REAL / "real.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    size = sum(p.stat().st_size for p in REAL.rglob("*") if p.is_file())
    print(f"written: {REAL} ({size / 1e6:.1f} MB)")


def load(db, data: Path) -> list[str]:
    """Put the real examples into a freshly made mock data folder, before anything else, so they come first."""
    if not (REAL / "real.json").exists():
        return []
    added = []
    for i, h in enumerate(json.loads((REAL / "real.json").read_text(encoding="utf-8"))):
        hospital = {**h["hospital"], "created": 1.0 + i}                    # first in the list, in this order
        db.run(f"INSERT INTO hospitals ({', '.join(hospital)}) VALUES ({', '.join('?' * len(hospital))})", *hospital.values())
        file_ids, run_ids = {}, {}
        for f in h["files"]:
            old = f["id"]
            row = {k: v for k, v in f.items() if k != "id"}
            file_ids[old] = db.run(f"INSERT INTO files ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", *row.values())
            if (REAL / "text" / f"{old}.txt").exists():
                (data / "text").mkdir(parents=True, exist_ok=True)
                shutil.copy2(REAL / "text" / f"{old}.txt", data / "text" / f"{file_ids[old]}.txt")
            if (REAL / "pages" / str(old)).is_dir():
                shutil.copytree(REAL / "pages" / str(old), data / "pages" / str(file_ids[old]), dirs_exist_ok=True)
        for d in h["documents"]:
            db.run("INSERT INTO documents (hospital_id, file_id, doc_type, note) VALUES (?, ?, ?, ?)", d["hospital_id"], file_ids[d["file_id"]], d["doc_type"], d["note"])
        for r in h["runs"]:
            row = {k: v for k, v in r.items() if k != "id"}
            row["codebook_version"] = 1
            run_ids[r["id"]] = db.run(f"INSERT INTO runs ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", *row.values())
        for s in h["spend"]:
            db.run("INSERT INTO spend (at, run_id, hospital_id, task, model, usd) VALUES (?, ?, ?, ?, ?, ?)", s["at"], run_ids[s["run_id"]], s["hospital_id"], s["task"], s["model"], s["usd"])
        record = json.loads(h["record"]["record"])
        for doc in record["documents"]:
            doc["file_id"] = file_ids.get(doc.get("file_id"), doc.get("file_id"))
        record["manifest"]["codebook_version"] = 1
        record["codebook"]["version"] = 1
        for group in ("findings", "findings_before_review"):
            for f in record[group]:
                f["codebook_version"] = 1
        db.run("INSERT INTO records (hospital_id, kind, record, codebook_version, run_id, at) VALUES (?, 'main', ?, 1, ?, ?)",
               h["hospital"]["id"], json.dumps(record), run_ids[h["record"]["run_id"]], h["record"]["at"])
        added.append(h["hospital"]["id"])
    return added


if __name__ == "__main__":
    if sys.argv[1:] == ["export"]:
        export()
    else:
        sys.exit(__doc__)
