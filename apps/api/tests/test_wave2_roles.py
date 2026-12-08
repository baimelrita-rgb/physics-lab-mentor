"""Improvement plan A7: coordinator, teacher and substitute; classes by school year; the coordinator's trend report."""
import datetime

import pytest
from fastapi.testclient import TestClient

from lab import app as appmod, classview
from lab.lessons import Lesson

from helpers import login as _login


def test_school_year_starts_in_september():
    mk = lambda d: Lesson("EXP-1", clock=lambda: 0.0, date=d)
    assert classview.school_year(mk("2026-09-01")) == "2026/27"
    assert classview.school_year(mk("2027-06-30")) == "2026/27"
    assert classview.school_year(mk("2026-08-31")) == "2025/26"


def test_a_substitute_runs_lessons_but_not_rosters_or_students(accounts):
    c = _login("sub1", "substitute")
    assert c.get("/api/auth/me").json()["role_label"] == "מחליף/ה"
    assert c.post("/api/teacher/lessons", json={"exercise_id": "EXP-1", "setup_ack": True}).status_code == 200
    assert c.get("/api/teacher/students", params={"class_name": "x"}).status_code == 403
    assert c.post("/api/teacher/generator2", json={"archetype": "A-INTERVENE", "station": "x"}).status_code == 403
    assert c.post("/api/teacher/roster", json={"class_name": "x", "names": ["א"]}).status_code == 403
    assert c.get("/api/auth/me").json()["can_approve"] is False


def test_trend_report_is_for_the_coordinator_only(accounts):
    t = _login("coord1", "content_admin")
    live = t.post("/api/teacher/lessons", json={"exercise_id": "EXP-1", "setup_ack": True, "class_name": "י׳9", "date": "2026-10-05"}).json()
    sid = TestClient(appmod.app).post("/api/join", json={"code": live["lesson"]["code"], "label": "קבוצה 1"}).json()["id"]
    assert not any(r["class_name"] == "י׳9" for r in t.get("/api/teacher/trend").json())   # round 2: unfinished groups do not count
    appmod.FLOWS[sid].act("end_open", {"missing": "עוד מדידה"})
    rep = t.get("/api/teacher/trend").json()
    row = next(r for r in rep if r["class_name"] == "י׳9")
    assert row["year"] == "2026/27" and row["lessons"][0]["groups"] == 1 and "קבוצה" not in str(rep)
    assert row["teacher"] == "coord1" and row["abilities"]
    assert _login("teach1", "teacher").get("/api/teacher/trend").status_code == 403
    assert t.get("/api/teacher/class", params={"name": "י׳9", "year": "2025/26"}).json()["lessons"] == []


def test_a_substitute_does_not_change_the_class_level(accounts):
    """docs/20, B1: the level is the regular teacher's decision."""
    appmod.AUTH.add_teacher("sublv", "sublv", "password-sublv", role="substitute")
    c = TestClient(appmod.app)
    c.post("/api/auth/login", json={"username": "sublv", "password": "password-sublv"})
    lid = c.post("/api/teacher/lessons", json={"exercise_id": "EXP-1", "setup_ack": True, "level": "G10"}).json()["lesson"]["id"]
    assert c.post(f"/api/teacher/lessons/{lid}/level", json={"level": "G9"}).status_code == 403
    code = c.get(f"/api/teacher/lessons/{lid}").json()["lesson"]["code"]
    fid = TestClient(appmod.app).post("/api/join", json={"code": code, "label": "קבוצה ת"}).json()["id"]
    assert c.get(f"/api/teacher/flows/{fid}/assist").status_code == 403          # assessment is the teacher's (stage 10, D)
    appmod.FLOWS.pop(fid, None)


def test_the_trend_has_a_row_per_level(accounts):
    """docs/20, B4: a class that changed level is not averaged across levels."""
    coord = _login("coordlv", "content_admin")
    for level, date in (("G10", "2026-10-05"), ("G11-5", "2026-10-12")):
        live = coord.post("/api/teacher/lessons", json={"exercise_id": "EXP-1", "setup_ack": True, "class_name": "י״א8",
                                                        "date": date, "level": level}).json()
        sid = TestClient(appmod.app).post("/api/join", json={"code": live["lesson"]["code"], "label": "ק"}).json()["id"]
        appmod.FLOWS[sid].act("end_open", {"missing": "עוד מדידה"})
    rows = [r for r in coord.get("/api/teacher/trend").json() if r["class_name"] == "י״א8"]
    assert sorted(r["level"] for r in rows) == ["G10", "G11-5"] and all(len(r["lessons"]) == 1 for r in rows)
