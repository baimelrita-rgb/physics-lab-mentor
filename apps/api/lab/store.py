"""Persistent state in SQLite (one file: <STATE_DIR>/lab.db, WAL mode).

Groups (inquiry sessions of the flow skeleton, docs/21) and lessons are stored as JSON documents in rows, with the columns the server
filters on (tenant, lesson, code, owner) kept as real columns. Every write is a single
transaction, so a crash never leaves a half-written record, and parallel requests on the
same session cannot corrupt it (the app also takes a lock per session).

The first start after an upgrade imports the old one-JSON-file-per-record folders
(sessions/, lessons/) and renames them to *.migrated.
Times are wall-clock seconds, so they stay valid across restarts.
Rows of the recording lessons that came before the skeleton (docs/23, stage 10) stay in the file and are not
loaded: the product owner decided not to keep them in the reports.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from dataclasses import fields
from pathlib import Path

from .lessons import Lesson

DEFAULT_TENANT = "default"
SCHEMA_VERSION = 1

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS lessons (
    id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL DEFAULT 'default',
    owner TEXT NOT NULL DEFAULT '',
    code TEXT NOT NULL,
    closed INTEGER NOT NULL DEFAULT 0,
    data TEXT NOT NULL,
    updated REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS lessons_tenant ON lessons (tenant_id, owner);
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL DEFAULT 'default',
    lesson_id TEXT,
    data TEXT NOT NULL,
    updated REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS sessions_lesson ON sessions (lesson_id);
"""


class Store:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.path = self.root / "lab.db"
        self._lock = threading.Lock()
        self.db = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.executescript(SCHEMA)
        self.db.execute("INSERT OR IGNORE INTO meta VALUES ('schema_version', ?)", (str(SCHEMA_VERSION),))
        self._import_json_folders()

    # ---------- writes ----------
    def save_session(self, s, tenant_id: str = DEFAULT_TENANT):
        """One group: an inquiry session of the flow skeleton."""
        doc = json.dumps(s.to_doc(), ensure_ascii=False)
        with self._lock:
            self.db.execute("INSERT OR REPLACE INTO sessions (id, tenant_id, lesson_id, data, updated) VALUES (?, ?, ?, ?, ?)",
                            (s.id, getattr(s, "tenant_id", tenant_id) or tenant_id, s.lesson_id, doc, time.time()))

    def save_lesson(self, lesson: Lesson):
        data = {f.name: getattr(lesson, f.name) for f in fields(lesson) if f.name != "clock"}
        with self._lock:
            self.db.execute("INSERT OR REPLACE INTO lessons (id, tenant_id, owner, code, closed, data, updated) "
                            "VALUES (?, ?, ?, ?, ?, ?, ?)",
                            (lesson.id, getattr(lesson, "tenant_id", DEFAULT_TENANT), lesson.owner, lesson.code,
                             int(lesson.closed), json.dumps(data, ensure_ascii=False), time.time()))

    # ---------- reads ----------
    def delete_lesson(self, lesson_id: str, session_ids: list[str]):
        """Removes a lesson and its sessions (used to replace the demo class)."""
        with self._lock:
            self.db.executemany("DELETE FROM sessions WHERE id = ?", [(i,) for i in session_ids])
            self.db.execute("DELETE FROM lessons WHERE id = ?", (lesson_id,))

    def load(self, recordings: dict, *, tutor=None) -> tuple[dict, dict]:
        """(lessons, flows). Only lessons of inquiry exercises load, with their groups."""
        from .flow import FlowSession, is_inquiry
        flows, lessons = {}, {}
        for (raw,) in self.db.execute("SELECT data FROM sessions ORDER BY updated"):
            d = json.loads(raw)
            if d.get("kind") != "flow":
                continue                            # a recording-lesson group from before the skeleton
            try:
                f = FlowSession.from_doc(d, recordings)
            except (KeyError, ValueError):
                continue                            # its exercise left the content: keep the row, skip the run
            f.tutor = tutor
            flows[f.id] = f
        known = {f.name for f in fields(Lesson)}
        for (raw,) in self.db.execute("SELECT data FROM lessons ORDER BY updated"):
            d = json.loads(raw)
            if not is_inquiry(d.get("exercise_id", "")):
                continue
            lesson = Lesson(d["exercise_id"], clock=time.time)
            for k, v in d.items():
                if k in known:
                    setattr(lesson, k, v)
            lesson.session_ids = [i for i in lesson.session_ids if i in flows]
            lessons[lesson.id] = lesson
        self.flows = flows
        return lessons, flows

    # ---------- maintenance ----------
    def purge(self, cutoff: float) -> tuple[list[str], list[str]]:
        """Retention (decision, Dec 2026: one year): lessons with no activity since `cutoff` go with all their
        groups, and so does a group with no lesson and no activity since then. Returns the ids removed."""
        with self._lock:
            lessons = [r[0] for r in self.db.execute("SELECT id FROM lessons WHERE updated < ?", (cutoff,))]
            sessions = [r[0] for r in self.db.execute(
                "SELECT id FROM sessions WHERE updated < ? AND (lesson_id IS NULL OR lesson_id NOT IN "
                "(SELECT id FROM lessons WHERE updated >= ?))", (cutoff, cutoff))]
            sessions += [r[0] for r in self.db.execute(
                "SELECT id FROM sessions WHERE lesson_id IN (SELECT id FROM lessons WHERE updated < ?)", (cutoff,))
                if r[0] not in sessions]
            self.db.executemany("DELETE FROM sessions WHERE id = ?", [(i,) for i in sessions])
            self.db.executemany("DELETE FROM lessons WHERE id = ?", [(i,) for i in lessons])
        return lessons, sessions

    def backup(self, target: Path):
        """Consistent copy of the database while the server runs (SQLite online backup)."""
        target = Path(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        dst = sqlite3.connect(target)
        with self._lock:
            self.db.backup(dst)
        dst.close()

    def _import_json_folders(self):
        """One-time import of the old JSON-file store."""
        for kind in ("sessions", "lessons"):
            folder = self.root / kind
            if not folder.is_dir():
                continue
            files = sorted(folder.glob("*.json"))
            with self._lock:
                for p in files:
                    d = json.loads(p.read_text(encoding="utf-8"))
                    if kind == "sessions":
                        self.db.execute("INSERT OR IGNORE INTO sessions (id, tenant_id, lesson_id, data, updated) "
                                        "VALUES (?, ?, ?, ?, ?)",
                                        (d["id"], DEFAULT_TENANT, d.get("lesson_id"), json.dumps(d, ensure_ascii=False),
                                         p.stat().st_mtime))
                    else:
                        self.db.execute("INSERT OR IGNORE INTO lessons (id, tenant_id, owner, code, closed, data, updated) "
                                        "VALUES (?, ?, ?, ?, ?, ?, ?)",
                                        (d["id"], DEFAULT_TENANT, d.get("owner", ""), d["code"], int(d.get("closed", False)),
                                         json.dumps(d, ensure_ascii=False), p.stat().st_mtime))
            folder.rename(folder.with_name(kind + ".migrated"))
