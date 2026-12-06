"""Improvement plan A8, U9: exercise facts, a printable prep sheet for the teacher, a note for the regular teacher."""
from fastapi.testclient import TestClient

from lab import app as appmod, content


def test_every_exercise_has_planning_facts_and_prep_text():
    for eid, ex in content.exercises()["exercises"].items():
        assert ex["meta"]["minutes"] and ex["meta"]["grades"] and ex["meta"]["prior"] is not None, eid
        prep = content.answer_key()[eid]["prep"]
        assert prep["intro"] and prep["expected"], eid


def test_exercise_list_carries_the_facts():
    t = TestClient(appmod.app)
    rows = t.get("/api/teacher/exercises").json()
    row = next(x for x in rows if x["id"] == "EXP-R01")                # EX-01 on the skeleton (docs/23, stage 10)
    assert row["meta_minutes"] and row["goal"] and row["meta_grades"] and row["replaces"] == "EX-01"
    assert any(x["id"] == "EX-01" for x in rows)                        # the replacement is a draft: both listed


def test_an_approved_replacement_takes_the_old_exercise_s_place(monkeypatch):
    from lab.flow import loader
    real = loader.exercises()
    monkeypatch.setattr(loader, "exercises", lambda: {k: ({**v, "status": "approved"} if k == "EXP-R01" else v)
                                                     for k, v in real.items()})
    rows = TestClient(appmod.app).get("/api/teacher/exercises").json()
    assert not any(x["id"] == "EX-01" for x in rows) and any(x["id"] == "EXP-R01" for x in rows)


def test_prep_sheet_is_a_printable_page_for_the_teacher_only():
    t = TestClient(appmod.app)
    r = t.get("/api/teacher/prep/EX-01/sheet")
    assert r.status_code == 200 and "text/html" in r.headers["content-type"]
    assert "דקות" in r.text and "בחמש הדקות הראשונות" in r.text and "בטיחות" in r.text and "1.55" in r.text
    assert t.get("/api/teacher/prep/EX-99/sheet").status_code == 404
    assert "1.55" not in TestClient(appmod.app).get("/api/exercises").text           # students' list has no key


def test_regular_teacher_note_and_groups_still_working():
    t = TestClient(appmod.app)
    live = t.post("/api/teacher/lessons", json={"exercise_id": "EX-01", "setup_ack": True, "safety_briefing": False}).json()
    lid = live["lesson"]["id"]
    TestClient(appmod.app).post("/api/join", json={"code": live["lesson"]["code"], "label": "קבוצה 1"})
    out = t.post(f"/api/teacher/lessons/{lid}/note", json={"text": "קבוצה 1 צריכה חיזוק בקריאת גרף"}).json()
    assert out["lesson"]["note"].startswith("קבוצה 1") and out["working"] == 1
