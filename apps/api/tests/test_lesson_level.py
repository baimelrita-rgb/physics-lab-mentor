"""docs/20, wave B (docs/23, stage 10, package B): the class level on the teacher's screens and in the reports.

The lesson shows its level; the teacher can change it mid-lesson and every group follows (a substitute cannot);
the grade export, the class report, the students' reports, the classes list and the coordinator's trend carry
the level; a class's level is its last lesson's, and a period with two levels says so. A lesson saved without
a level says "לא נקבעה" rather than pretending the default was chosen.
"""
from fastapi.testclient import TestClient

from lab import app as appmod
from lab import brains


def _open(t, **kw):
    return t.post("/api/teacher/lessons", json={"exercise_id": "EXP-1", "setup_ack": True, **kw}).json()


def test_the_live_lesson_and_the_list_show_the_level():
    t = TestClient(appmod.app)
    live = _open(t, level="G9", class_name="ט׳4")
    assert live["lesson"]["level"] == "G9" and live["lesson"]["level_label"] == brains.level("G9")["label"]
    row = next(x for x in t.get("/api/teacher/lessons").json() if x["id"] == live["lesson"]["id"])
    assert row["level_label"] == brains.level("G9")["label"]
    old = _open(t)
    assert old["lesson"]["level"] == "" and old["lesson"]["level_label"] == "לא נקבעה"


def test_the_teacher_changes_the_level_and_the_groups_follow():
    t = TestClient(appmod.app)
    live = _open(t, level="G9", class_name="ט׳5")
    lid = live["lesson"]["id"]
    g = TestClient(appmod.app)
    fid = g.post("/api/join", json={"code": live["lesson"]["code"], "label": "קבוצה ר"}).json()["id"]
    before = {x["term"] for x in g.get(f"/api/flows/{fid}").json()["glossary"]}
    assert "מהירות סינכרונית" not in before
    assert t.post(f"/api/teacher/lessons/{lid}/level", json={"level": "G99"}).status_code == 422
    r = t.post(f"/api/teacher/lessons/{lid}/level", json={"level": "G11-5"})
    assert r.status_code == 200 and r.json()["lesson"]["level"] == "G11-5"
    assert appmod.LESSONS[lid].level == "G11-5" and appmod.FLOWS[fid].level == "G11-5"
    after = {x["term"] for x in g.get(f"/api/flows/{fid}").json()["glossary"]}
    assert "מהירות סינכרונית" in after                                       # the glossary of the new level
    ev = [e for e in appmod.FLOWS[fid].rec["log"] if e["type"] == "teacher.level"]
    assert ev and ev[-1]["from"] == "G9" and ev[-1]["to"] == "G11-5"
    appmod.FLOWS.pop(fid, None)


def test_the_export_and_the_class_report_carry_the_level():
    t = TestClient(appmod.app)
    a = _open(t, level="G10", class_name="י׳7", date="2026-10-01")
    TestClient(appmod.app).post("/api/join", json={"code": a["lesson"]["code"], "label": "קבוצה 1"})
    csv = t.get(f"/api/teacher/lessons/{a['lesson']['id']}/export.csv").text
    head = csv.lstrip("﻿").splitlines()[0].split(",")
    assert "רמה" in head and brains.level("G10")["label"] in csv
    rep = t.get("/api/teacher/class", params={"name": "י׳7"}).json()
    assert rep["level"] == "G10" and rep["mixed_levels"] == []
    assert rep["lessons"][0]["level_label"] == brains.level("G10")["label"]
    _open(t, level="G9", class_name="י׳7", date="2026-10-08")
    rep = t.get("/api/teacher/class", params={"name": "י׳7"}).json()
    assert rep["level"] == "G9"                                               # the class is its last lesson's level
    assert set(rep["mixed_levels"]) == {brains.level("G9")["label"], brains.level("G10")["label"]}
    cls = next(c for c in t.get("/api/teacher/classes").json() if c["name"] == "י׳7")
    assert cls["level"] == "G9"


def test_the_prep_sheet_names_the_level():
    t = TestClient(appmod.app)
    page = t.get("/api/teacher/prep/EX-01/sheet", params={"level": "G9"}).text
    assert "רמה: " + brains.level("G9")["label"] in page
    assert "רמה:" not in t.get("/api/teacher/prep/EX-01/sheet").text
