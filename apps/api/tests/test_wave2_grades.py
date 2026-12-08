"""Improvement plan U8: the teacher confirms every ability, grades can be locked (also for a group that has not
finished), and the export can be per student, in a form a grade book can take."""
import csv
import io

import pytest
from fastapi.testclient import TestClient

from helpers import join, lesson
from lab import abilities
from lab import app as appmod


def _group(members=()):
    t = TestClient(appmod.app)
    live = lesson(t, safety_briefing=False)
    _, view = join(live["lesson"]["code"], "קבוצה 1")
    return t, live["lesson"]["id"], view["id"]


def _ids(sid):
    return [a["id"] for a in abilities.suggest(appmod.FLOWS[sid])]


def test_teacher_scores_every_ability():
    t, lid, sid = _group()
    ids = _ids(sid)
    r = t.post(f"/api/teacher/flows/{sid}/act/abilities", json={"scores": {ids[0]: 1}, "text": "ראיתי בעמדה"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "FLOW_REFUSED"
    r = t.post(f"/api/teacher/flows/{sid}/act/abilities", json={"scores": {i: 3 for i in ids}, "text": "ראיתי בעמדה"})
    assert r.status_code == 409
    r = t.post(f"/api/teacher/flows/{sid}/act/abilities", json={"scores": {i: 1 for i in ids}, "text": "ראיתי בעמדה שהם הבינו"})
    assert r.status_code == 200
    rub = t.get(f"/api/teacher/flows/{sid}").json()["rubric"]
    assert rub["confirmed"] and rub["total"] == len(ids) and rub["note"] == "ראיתי בעמדה שהם הבינו"


def test_a_changed_score_needs_a_note():
    t, lid, sid = _group()
    r = t.post(f"/api/teacher/flows/{sid}/act/abilities", json={"scores": {i: 1 for i in _ids(sid)}, "text": ""})
    assert r.status_code == 409


def test_lock_works_for_a_group_that_has_not_finished():
    t, lid, sid = _group()
    ids = _ids(sid)
    r = t.post(f"/api/teacher/flows/{sid}/act/lock", json={"locked": True})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "FLOW_REFUSED"         # confirm first
    zeros = {i: 0 for i in ids}
    assert t.post(f"/api/teacher/flows/{sid}/act/abilities", json={"scores": zeros, "text": "לא סיימו"}).status_code == 200
    assert t.post(f"/api/teacher/flows/{sid}/act/lock", json={"locked": True}).status_code == 200
    d = t.get(f"/api/teacher/flows/{sid}").json()
    assert d["locked"] is True and d["finished"] is False and d["rubric"]["total"] == 0
    assert t.post(f"/api/teacher/flows/{sid}/act/abilities", json={"scores": zeros, "text": "x"}).status_code == 409
    assert t.post(f"/api/teacher/flows/{sid}/act/lock", json={"locked": False}).status_code == 200
    assert t.get(f"/api/teacher/flows/{sid}").json()["locked"] is False
    assert t.post(f"/api/teacher/flows/{sid}/act/abilities", json={"scores": zeros, "text": "x"}).status_code == 200


def test_export_by_student_and_by_group():
    t = TestClient(appmod.app)
    t.post("/api/teacher/roster", json={"class_name": "ג׳1", "names": ["דנה ש.", "עומר ל."]})
    ids = [x["id"] for x in t.get("/api/teacher/roster", params={"class_name": "ג׳1"}).json()]
    live = lesson(t, safety_briefing=False, class_name="ג׳1")
    join(live["lesson"]["code"], "קבוצה 1", ids)
    lid = live["lesson"]["id"]
    group = t.get(f"/api/teacher/lessons/{lid}/export.csv?by=group")
    assert group.status_code == 200 and "סה״כ (מתוך 8)" in group.text and "קבוצה 1" in group.text
    rows = list(csv.reader(io.StringIO(t.get(f"/api/teacher/lessons/{lid}/export.csv?by=student").text.lstrip("\ufeff"))))
    assert rows[0][:2] == ["שם", "כיתה"] and "ציון (מתוך 8)" in rows[0] and "סה״כ (מתוך 8)" not in rows[0]
    assert sorted(r[0] for r in rows[1:]) == ["דנה ש.", "עומר ל."] and rows[1][1] == "ג׳1"      # a row per student
    assert t.get(f"/api/teacher/lessons/{lid}/export.csv?by=nope").status_code == 422
