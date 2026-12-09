"""The live version's database: one SQLite file. Everything a person does is kept here.

Model answers are not in this file. The pipeline's gateway saves them on disk under the data
folder's `state/`, keyed by a fingerprint of the request, so a recompute after a review decision
costs nothing.
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, email TEXT UNIQUE NOT NULL, role TEXT NOT NULL DEFAULT 'reviewer',
  pass_hash TEXT NOT NULL, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS hospitals (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, state TEXT DEFAULT '', setting TEXT DEFAULT '', beds INTEGER DEFAULT 0,
  system_name TEXT DEFAULT '', created REAL NOT NULL);
-- One stored file. The same file can serve two hospitals, or be both the CHNA and the IS of one.
CREATE TABLE IF NOT EXISTS files (
  id INTEGER PRIMARY KEY, sha256 TEXT UNIQUE NOT NULL, filename TEXT NOT NULL, kind TEXT NOT NULL, bytes INTEGER NOT NULL,
  pages INTEGER DEFAULT 0, source TEXT DEFAULT 'upload', source_url TEXT DEFAULT '', status TEXT DEFAULT 'stored',
  info TEXT DEFAULT '{}', uploaded_by INTEGER, at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS documents (
  id INTEGER PRIMARY KEY, hospital_id TEXT NOT NULL REFERENCES hospitals(id) ON DELETE CASCADE,
  file_id INTEGER NOT NULL REFERENCES files(id), doc_type TEXT NOT NULL, note TEXT DEFAULT '',
  UNIQUE (hospital_id, doc_type));
CREATE TABLE IF NOT EXISTS runs (
  id INTEGER PRIMARY KEY, hospital_id TEXT NOT NULL REFERENCES hospitals(id) ON DELETE CASCADE, kind TEXT NOT NULL DEFAULT 'main',
  status TEXT NOT NULL DEFAULT 'queued', stage TEXT DEFAULT '', done INTEGER DEFAULT 0, total INTEGER DEFAULT 0,
  spent REAL DEFAULT 0, codebook_version INTEGER, models TEXT DEFAULT '{}', error TEXT DEFAULT '',
  queued REAL NOT NULL, started REAL, finished REAL, by INTEGER, options TEXT DEFAULT '{}');
-- The latest finished record of each kind for a hospital ('main', or 'compare:<model>').
CREATE TABLE IF NOT EXISTS records (
  hospital_id TEXT NOT NULL REFERENCES hospitals(id) ON DELETE CASCADE, kind TEXT NOT NULL, record TEXT NOT NULL,
  codebook_version INTEGER, run_id INTEGER, at REAL NOT NULL, PRIMARY KEY (hospital_id, kind));
-- pass 1 is the review that counts. pass 2 is a second reviewer who does not see pass 1.
CREATE TABLE IF NOT EXISTS decisions (
  id INTEGER PRIMARY KEY, hospital_id TEXT NOT NULL REFERENCES hospitals(id) ON DELETE CASCADE, finding_key TEXT NOT NULL,
  pass INTEGER NOT NULL DEFAULT 1, decision TEXT NOT NULL, domain TEXT, mechanism TEXT, note TEXT DEFAULT '',
  reviewer INTEGER, at REAL NOT NULL, snapshot TEXT DEFAULT '{}', UNIQUE (hospital_id, finding_key, pass));
CREATE TABLE IF NOT EXISTS notes (
  id INTEGER PRIMARY KEY, hospital_id TEXT NOT NULL REFERENCES hospitals(id) ON DELETE CASCADE, finding_key TEXT NOT NULL,
  text TEXT NOT NULL, discuss INTEGER NOT NULL DEFAULT 0, resolved INTEGER NOT NULL DEFAULT 0, by INTEGER, at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS codebook_versions (
  version INTEGER PRIMARY KEY, codebook TEXT NOT NULL, note TEXT DEFAULT '', by INTEGER, at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS suggestions (
  id INTEGER PRIMARY KEY, domain TEXT NOT NULL, field TEXT NOT NULL, draft TEXT NOT NULL, reason TEXT DEFAULT '',
  based_on TEXT DEFAULT '[]', status TEXT NOT NULL DEFAULT 'open', by INTEGER, at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS human_codes (
  hospital_id TEXT PRIMARY KEY REFERENCES hospitals(id) ON DELETE CASCADE, filename TEXT, rows TEXT NOT NULL, by INTEGER, at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS spend (
  id INTEGER PRIMARY KEY, at REAL NOT NULL, run_id INTEGER, hospital_id TEXT, task TEXT, model TEXT, usd REAL NOT NULL);
CREATE TABLE IF NOT EXISTS audit (
  id INTEGER PRIMARY KEY, at REAL NOT NULL, by INTEGER, who TEXT DEFAULT '', action TEXT NOT NULL, hospital_id TEXT DEFAULT '',
  detail TEXT DEFAULT '{}');
CREATE TABLE IF NOT EXISTS questions (
  id INTEGER PRIMARY KEY, at REAL NOT NULL, by INTEGER, question TEXT NOT NULL, answer TEXT NOT NULL, usd REAL DEFAULT 0);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
-- Passages a reviewer classified without being shown the AI's answer, with what each of the two chose.
CREATE TABLE IF NOT EXISTS unprompted (
  hospital_id TEXT NOT NULL REFERENCES hospitals(id) ON DELETE CASCADE, finding_key TEXT NOT NULL, ai_domain TEXT, ai_mechanism TEXT,
  domain TEXT, mechanism TEXT, reviewer INTEGER, at REAL NOT NULL, PRIMARY KEY (hospital_id, finding_key));
-- The blind check: passages a reviewer classified without the AI's label. `source` says where each came from: a random
-- share of the AI-accepted passages, or of the AI-rejected ones. The reviewer is not told which.
CREATE TABLE IF NOT EXISTS blind (
  hospital_id TEXT NOT NULL REFERENCES hospitals(id) ON DELETE CASCADE, finding_key TEXT NOT NULL, source TEXT NOT NULL,
  ai_domain TEXT, ai_mechanism TEXT, domain TEXT, mechanism TEXT, reviewer INTEGER, at REAL NOT NULL, PRIMARY KEY (hospital_id, finding_key));
-- Review decisions kept as results but no longer given to the AI as lessons: removed from the change log one by one.
CREATE TABLE IF NOT EXISTS lesson_skip (
  hospital_id TEXT NOT NULL REFERENCES hospitals(id) ON DELETE CASCADE, finding_key TEXT NOT NULL, by INTEGER, at REAL NOT NULL,
  PRIMARY KEY (hospital_id, finding_key));
-- Each test of waiting feedback by the feedback checker, and what it found.
CREATE TABLE IF NOT EXISTS feedback_checks (
  id INTEGER PRIMARY KEY, at REAL NOT NULL, by INTEGER, reason TEXT, pending INTEGER, tested INTEGER,
  trusted_score REAL, candidate_score REAL, verdict TEXT NOT NULL, usd REAL DEFAULT 0, note TEXT DEFAULT '');
-- Passages chosen for a second review, after a first reviewer decided them. The second reviewer sees only these.
CREATE TABLE IF NOT EXISTS second_review (
  hospital_id TEXT NOT NULL REFERENCES hospitals(id) ON DELETE CASCADE, finding_key TEXT NOT NULL, chosen_by INTEGER, at REAL NOT NULL,
  how TEXT NOT NULL DEFAULT 'chosen', PRIMARY KEY (hospital_id, finding_key));
CREATE INDEX IF NOT EXISTS decisions_hospital ON decisions (hospital_id, pass);
INSERT OR IGNORE INTO blind (hospital_id, finding_key, source, ai_domain, ai_mechanism, domain, mechanism, reviewer, at)
  SELECT hospital_id, finding_key, 'unsure', ai_domain, ai_mechanism, domain, mechanism, reviewer, at FROM unprompted;
CREATE INDEX IF NOT EXISTS spend_at ON spend (at);
CREATE INDEX IF NOT EXISTS audit_at ON audit (at);
"""


class DB:
    """A small wrapper: one connection per thread, rows as dicts, JSON columns decoded on request."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._local = threading.local()
        self.write = threading.RLock()                 # SQLite takes one writer at a time
        with self.write:
            self.conn.executescript(SCHEMA)
            for table, column, kind in (("decisions", "via", "TEXT DEFAULT ''"), ("suggestions", "origin", "TEXT DEFAULT 'review'")):
                if column not in {r[1] for r in self.conn.execute(f"PRAGMA table_info({table})")}:      # a database made by an earlier version
                    self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")
            self.conn.commit()

    @property
    def conn(self) -> sqlite3.Connection:
        c = getattr(self._local, "conn", None)
        if c is None:
            c = sqlite3.connect(self.path, timeout=30, check_same_thread=False)
            c.row_factory = sqlite3.Row
            # WAL lets pages be read while a run writes. The mock keeps one plain file, which can be copied and opened anywhere.
            c.execute(f"PRAGMA journal_mode={'DELETE' if os.environ.get('CT_PROVIDER') == 'mock' else 'WAL'}")
            c.execute("PRAGMA foreign_keys=ON")
            self._local.conn = c
        return c

    def all(self, sql: str, *args) -> list[dict]:
        return [dict(r) for r in self.conn.execute(sql, args).fetchall()]

    def one(self, sql: str, *args) -> dict | None:
        r = self.conn.execute(sql, args).fetchone()
        return dict(r) if r else None

    def run(self, sql: str, *args) -> int:
        with self.write:
            cur = self.conn.execute(sql, args)
            self.conn.commit()
            return cur.lastrowid

    # -- settings -------------------------------------------------------------------------
    def setting(self, key: str, default=None):
        r = self.one("SELECT value FROM settings WHERE key = ?", key)
        return json.loads(r["value"]) if r else default

    def set_setting(self, key: str, value) -> None:
        self.run("INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                 key, json.dumps(value))

    # -- audit: every change a person makes -------------------------------------------------
    def log(self, user: dict | None, action: str, hospital_id: str = "", **detail) -> None:
        self.run("INSERT INTO audit (at, by, who, action, hospital_id, detail) VALUES (?, ?, ?, ?, ?, ?)",
                 time.time(), user and user["id"], (user or {}).get("name", "system"), action, hospital_id,
                 json.dumps(detail, ensure_ascii=False))

    # -- codebook ---------------------------------------------------------------------------
    def codebook(self, version: int | None = None) -> dict | None:
        r = (self.one("SELECT codebook FROM codebook_versions WHERE version = ?", version) if version
             else self.one("SELECT codebook FROM codebook_versions ORDER BY version DESC LIMIT 1"))
        return json.loads(r["codebook"]) if r else None

    def save_codebook(self, codebook: dict, note: str, user: dict | None) -> int:
        latest = self.one("SELECT MAX(version) AS v FROM codebook_versions")["v"] or 0
        codebook = {**codebook, "version": latest + 1}
        self.run("INSERT INTO codebook_versions (version, codebook, note, by, at) VALUES (?, ?, ?, ?, ?)",
                 latest + 1, json.dumps(codebook, ensure_ascii=False), note, user and user["id"], time.time())
        return latest + 1

    # -- records ----------------------------------------------------------------------------
    def record(self, hospital_id: str, kind: str = "main") -> dict | None:
        r = self.one("SELECT record FROM records WHERE hospital_id = ? AND kind = ?", hospital_id, kind)
        return json.loads(r["record"]) if r else None

    def save_record(self, hospital_id: str, record: dict, kind: str = "main", run_id: int | None = None) -> None:
        self.run("INSERT INTO records (hospital_id, kind, record, codebook_version, run_id, at) VALUES (?, ?, ?, ?, ?, ?) "
                 "ON CONFLICT(hospital_id, kind) DO UPDATE SET record = excluded.record, codebook_version = excluded.codebook_version, "
                 "run_id = COALESCE(excluded.run_id, records.run_id), at = excluded.at",
                 hospital_id, kind, json.dumps(record, ensure_ascii=False), record.get("manifest", {}).get("codebook_version"),
                 run_id, time.time())

    def decisions(self, hospital_id: str, which: int = 1) -> dict[str, dict]:
        rows = self.all("SELECT d.*, u.name AS reviewer_name FROM decisions d LEFT JOIN users u ON u.id = d.reviewer "
                        "WHERE hospital_id = ? AND pass = ?", hospital_id, which)
        out = {}
        for r in rows:
            d = {"decision": r["decision"], "reviewer": r["reviewer_name"] or "", "note": r["note"], "at": r["at"], "via": r.get("via") or ""}
            if r["domain"]:
                d["domain"] = r["domain"]
            if r["mechanism"]:
                d["mechanism"] = r["mechanism"]
            out[r["finding_key"]] = d
        return out
