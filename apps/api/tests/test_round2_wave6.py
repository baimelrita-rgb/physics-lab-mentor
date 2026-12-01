"""Improvement plan round 2, wave 6: reports, the coordinator, content (docs/17)."""
import csv
import io

import pytest
from fastapi.testclient import TestClient

from lab import app as appmod, content
from test_wave2_roles import _login, accounts  # noqa: F401


def _keep(path):
    return path.read_bytes() if path.exists() else None


@pytest.fixture()
def snapshot():
    """Accounts and content changes made here must not leak into the test files that run after this one."""
    paths = [appmod.AUTH.dir / "teachers.json", content.overrides_file()]
    saved = {p: _keep(p) for p in paths}
    yield
    for p, b in saved.items():
        if b is None:
            p.unlink(missing_ok=True)
        else:
            p.write_bytes(b)
    content.reload()


def test_export_by_student_has_aspects_exit_and_absent_students(snapshot):
    t = _login("r6teacher", "teacher")
    t.post("/api/teacher/roster", json={"class_name": "ו׳1", "names": ["אנה א.", "בני ב.", "גלי ג."]})
    ids = [x["id"] for x in t.get("/api/teacher/roster", params={"class_name": "ו׳1"}).json()]
    live = t.post("/api/teacher/lessons", json={"exercise_id": "EX-01", "setup_ack": True, "class_name": "ו׳1"}).json()
    TestClient(appmod.app).post("/api/join", json={"code": live["lesson"]["code"], "label": "קבוצה 1", "members": ids[:2]})
    rows = list(csv.reader(io.StringIO(t.get(f"/api/teacher/lessons/{live['lesson']['id']}/export.csv?by=student").text.lstrip("﻿"))))
    head = rows[0]
    assert "ניכוי רמזים" in head and "שאלת יציאה" in head and any("מתוך 2" in h for h in head)
    absent = [r for r in rows[1:] if "לא נכח/ה" in r]
    assert [r[0] for r in absent] == ["גלי ג."]


def test_users_add_change_and_turn_off(snapshot):
    coord = _login("r6coord", "content_admin")
    r = coord.post("/api/teacher/users", json={"username": "newsub", "name": "שירה", "role": "substitute"}).json()
    assert len(r["password"]) >= 8
    c = TestClient(appmod.app)
    assert c.post("/api/auth/login", json={"username": "newsub", "password": r["password"]}).status_code == 200
    rows = coord.patch("/api/teacher/users/newsub", json={"role": "teacher"}).json()
    assert next(u for u in rows if u["username"] == "newsub")["role"] == "teacher"
    coord.patch("/api/teacher/users/newsub", json={"active": False})
    assert TestClient(appmod.app).post("/api/auth/login", json={"username": "newsub", "password": r["password"]}).status_code != 200
    assert c.get("/api/teacher/lessons").status_code == 401          # the open session ends too
    assert coord.patch("/api/teacher/users/r6coord", json={"active": False}).status_code == 409
    assert _login("r6plain", "teacher").get("/api/teacher/users").status_code == 403


def test_two_step_content_approval(snapshot):
    coord = _login("r6coord2", "content_admin")
    teach = _login("r6teach2", "teacher")
    assert coord.post("/api/teacher/content-review", json={"on": True}).json()["review"]
    before = content.exercises()["exercises"]["EX-01"]["exit_question"]
    r = teach.put("/api/teacher/content/EX-01", json={"changes": {"exit_question": "מה למדתם היום על החלקה?"}}).json()
    assert r["pending"] and content.exercises()["exercises"]["EX-01"]["exit_question"] == before   # students keep the old
    assert any(p["path"] == "exit_question" for p in r["exercise"]["pending"])
    coord.post("/api/teacher/content/EX-01/approve")
    assert content.exercises()["exercises"]["EX-01"]["exit_question"] == "מה למדתם היום על החלקה?"
    coord.post("/api/teacher/content-review", json={"on": False})
    coord.post("/api/teacher/content/EX-01/revert")


def test_exercise_details_are_editable(snapshot):
    coord = _login("r6coord3", "content_admin")
    r = coord.put("/api/teacher/content/EX-01", json={"changes": {"meta.minutes": "40"}}).json()
    assert r["saved"] and content.exercises()["exercises"]["EX-01"]["meta"]["minutes"] == "40"
    coord.post("/api/teacher/content/EX-01/revert")


def test_a_safety_threshold_is_approved_with_who_checked(snapshot):
    coord = _login("r6coord4", "content_admin")
    assert coord.post("/api/teacher/safety-limits/R-MOT-01/approve", json={"note": ""}).status_code == 422
    rows = coord.post("/api/teacher/safety-limits/R-MOT-01/approve", json={"note": "נבדק מול לוחית המנוע עם תלם"}).json()
    r = next(x for x in rows if x["id"] == "R-MOT-01")
    assert r["status"] == "approved" and r["approved_by"] and "תלם" in r["note"]
    assert _login("r6t4", "teacher").post("/api/teacher/safety-limits/R-MOT-02/approve", json={"note": "x"}).status_code == 403


def test_each_knowledge_card_has_its_own_aspects():
    cards = content.exercises()["knowledge_cards"]
    assert len({tuple(c["aspects"]) for c in cards.values()}) > 1
