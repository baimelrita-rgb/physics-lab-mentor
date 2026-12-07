"""docs/23, stage 10, package D: the printable prep sheet of an inquiry exercise.

It has the phases as the students get them, the hints, the abilities and the key (teacher only); the minutes
and the first five minutes come from the recording exercise it replaces; the usual confusions from brain 1.
"""
from fastapi.testclient import TestClient

from lab import app as appmod, brains, content
from lab.assessor import texts
from lab.flow import exercises, loader


def _sheet(xid, **params):
    r = TestClient(appmod.app).get(f"/api/teacher/prep/{xid}/sheet", params=params)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    return r.text


def test_the_sheet_of_a_replacement_carries_the_old_facts():
    h = _sheet("EXP-R01", level="G10")
    old = content.exercises()["exercises"]["EX-01"]["meta"]
    assert f"כ־{old['minutes']} דקות" in h and brains.level_tag("G10")["level_label"] in h
    assert content.answer_key()["EX-01"]["prep"]["intro"] in h
    assert "ממתין לאישור" in h                                       # still a draft
    kn = brains.knowledge()
    assert kn["misconceptions"]["M-05"]["short"] in h                # H-CMD is confused with H-LOAD
    assert loader.exercise("EXP-R01")["key"]["conclusion"] in h


def test_every_inquiry_exercise_has_a_sheet():
    for xid in exercises():
        h = _sheet(xid)
        assert "מה קורה בכל שלב" in h and "הרמזים" in h
    h = _sheet("EXP-1")                                              # no recording exercise behind it
    assert texts()["prep_sheet"]["intro"] in h


def test_an_unknown_exercise():
    assert TestClient(appmod.app).get("/api/teacher/prep/NOPE/sheet").status_code == 404
