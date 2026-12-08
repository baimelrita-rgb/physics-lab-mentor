"""MVP package 1 + 6: SQLite store, per-group locks, migration from JSON files, backup."""
import concurrent.futures as cf
import json
import sqlite3

from fastapi.testclient import TestClient

from lab import app as appmod, content
from lab.flow import FlowSession
from lab.ingest import load_all
from lab.lessons import Lesson
from lab.store import Store

import helpers


def _flow(label="עמדה"):
    return FlowSession("EXP-1", label=label, recordings=load_all(content.DATA))


def test_parallel_actions_on_one_group_never_fail():
    live = helpers.lesson()
    tab, view = helpers.join(live["lesson"]["code"], "קבוצה מקבילית")
    fid = view["id"]

    def hint(_):
        return tab.post(f"/api/flows/{fid}/hint", json={}).status_code

    with cf.ThreadPoolExecutor(16) as ex:
        results = list(ex.map(hint, range(30)))
    assert set(results) <= {200, 409}                                   # refusals, never a 500
    f = appmod.FLOWS[fid]
    assert f.hints_used() == results.count(200) <= len(f.hints)
    row = appmod.STORE.db.execute("SELECT data FROM sessions WHERE id = ?", (fid,)).fetchone()
    assert len([e for e in json.loads(row[0])["rec"]["log"] if e["type"] == "hint"]) == f.hints_used()


def test_a_group_answers_only_to_its_own_tablet():
    live = helpers.lesson()
    _, view = helpers.join(live["lesson"]["code"], "קבוצה נעולה")
    assert TestClient(appmod.app).get(f"/api/flows/{view['id']}").status_code == 403
    assert len(appmod.FLOWS[view["id"]].token) >= 32                    # the token is the secret, not the id


def test_flows_and_lessons_survive_a_restart_and_old_rows_are_skipped(tmp_path):
    store = Store(tmp_path)
    f = _flow("קבוצה שנשמרה")
    lesson = Lesson("EXP-1")
    lesson.session_ids.append(f.id)
    f.lesson_id = lesson.id
    store.save_session(f)
    store.save_lesson(lesson)
    # a recording-lesson group and its lesson, from before the skeleton
    store.db.execute("INSERT INTO sessions (id, tenant_id, lesson_id, data, updated) VALUES ('old', 'default', 'oldl', ?, 0)",
                     (json.dumps({"id": "old", "exercise_id": "EX-01", "state": "CLOSED"}),))
    old = Lesson("EX-01")
    old.session_ids.append("old")
    store.save_lesson(old)
    lessons, flows = Store(tmp_path).load(load_all(content.DATA))
    assert set(flows) == {f.id} and flows[f.id].label == "קבוצה שנשמרה"
    assert set(lessons) == {lesson.id} and lessons[lesson.id].session_ids == [f.id]


def test_json_folders_are_imported_once(tmp_path):
    f = _flow()
    (tmp_path / "sessions").mkdir()
    (tmp_path / "sessions" / f"{f.id}.json").write_text(json.dumps(f.to_doc(), ensure_ascii=False), encoding="utf-8")
    store = Store(tmp_path)
    assert f.id in store.load(load_all(content.DATA))[1] and (tmp_path / "sessions.migrated").is_dir()
    assert f.id in Store(tmp_path).load(load_all(content.DATA))[1]


def test_online_backup(tmp_path):
    store = Store(tmp_path / "a")
    store.save_session(_flow())
    store.backup(tmp_path / "b" / "copy.db")
    assert sqlite3.connect(tmp_path / "b" / "copy.db").execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 1
