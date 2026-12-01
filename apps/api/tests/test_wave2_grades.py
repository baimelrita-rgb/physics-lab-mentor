"""Improvement plan U8: a changed score carries a reason, grades can be locked (also for a group that has not
finished), and the export can be per student, in a form a grade book can take."""
import csv
import io

from fastapi.testclient import TestClient

from lab import app as appmod


def _group(members=()):
    t = TestClient(appmod.app)
    live = t.post("/api/teacher/lessons", json={"exercise_id": "EX-01", "setup_ack": True, "safety_briefing": False}).json()
    g = TestClient(appmod.app)
    s = g.post("/api/join", json={"code": live["lesson"]["code"], "label": "קבוצה 1"}).json()
    return t, live["lesson"]["id"], s["id"]


def test_a_changed_score_needs_a_note():
    t, lid, sid = _group()
    scores = [1, 1, 1, 1]                      # the system has not judged anything yet: any score is the teacher's own
    r = t.post(f"/api/teacher/sessions/{sid}/scores", json={"scores": scores, "note": ""})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "SCORE_REFUSED"
    assert t.post(f"/api/teacher/sessions/{sid}/scores", json={"scores": scores, "note": "ראיתי בעמדה שהם הבינו"}).status_code == 200


def test_lock_works_for_a_group_that_has_not_finished():
    t, lid, sid = _group()
    # Round 2, 3.4: unjudged aspects are not silently turned into 0; the teacher confirms first.
    r = t.post(f"/api/teacher/sessions/{sid}/lock", json={"locked": True})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "CONFIRM_FIRST"
    t.post(f"/api/teacher/sessions/{sid}/scores", json={"scores": [0, 0, 0, 0], "note": "לא סיימו"})
    d = t.post(f"/api/teacher/sessions/{sid}/lock", json={"locked": True}).json()
    assert d["locked"] is True and d["finished"] is False and d["confirmed_scores"] == [0, 0, 0, 0]
    r = t.post(f"/api/teacher/sessions/{sid}/scores", json={"scores": [0, 0, 0, 0], "note": "x"})
    assert r.status_code == 409
    assert t.post(f"/api/teacher/sessions/{sid}/lock", json={"locked": False}).json()["locked"] is False
    assert t.post(f"/api/teacher/sessions/{sid}/scores", json={"scores": [0, 0, 0, 0], "note": "x"}).status_code == 200


def test_export_by_student_and_by_group():
    t = TestClient(appmod.app)
    t.post("/api/teacher/roster", json={"class_name": "ג׳1", "names": ["דנה ש.", "עומר ל."]})
    ids = [x["id"] for x in t.get("/api/teacher/roster", params={"class_name": "ג׳1"}).json()]
    live = t.post("/api/teacher/lessons", json={"exercise_id": "EX-01", "setup_ack": True, "safety_briefing": False,
                                                "class_name": "ג׳1"}).json()
    g = TestClient(appmod.app)
    g.post("/api/join", json={"code": live["lesson"]["code"], "label": "קבוצה 1", "members": ids})
    lid = live["lesson"]["id"]
    group = t.get(f"/api/teacher/lessons/{lid}/export.csv?by=group")
    assert group.status_code == 200 and "סה״כ (מתוך 8)" in group.text and "גרסת תוכן" in group.text
    rows = list(csv.reader(io.StringIO(t.get(f"/api/teacher/lessons/{lid}/export.csv?by=student").text.lstrip("\ufeff"))))
    assert rows[0][:2] == ["שם", "כיתה"] and "ציון (מתוך 8)" in rows[0] and "גרסת תוכן" not in rows[0]
    assert sorted(r[0] for r in rows[1:]) == ["דנה ש.", "עומר ל."] and rows[1][1] == "ג׳1"      # a row per student
    assert t.get(f"/api/teacher/lessons/{lid}/export.csv?by=nope").status_code == 422
