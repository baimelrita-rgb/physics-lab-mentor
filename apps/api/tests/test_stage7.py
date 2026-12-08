"""Stage 7: lesson prep wizard. Settings chosen by the teacher reach every station that joins."""
from fastapi.testclient import TestClient

from lab import app as appmod
from lab.auth import Auth


def client(tmp_path, monkeypatch):
    monkeypatch.setattr(appmod, "AUTH", Auth(tmp_path))      # demo mode
    return TestClient(appmod.app)


def test_preview_has_student_view_and_key(tmp_path, monkeypatch):
    c = client(tmp_path, monkeypatch)
    p = c.get("/api/teacher/prep/EX-01").json()                     # EX-01 is served as its inquiry form
    assert p["kind"] == "inquiry" and p["id"] == "EXP-R01"
    assert p["number"] == "תרגיל 1" and "האטה בציר" in p["title"]
    assert p["task"] and p["phases"] and len(p["hints"]) == 3 and p["key"]["cause"]
    assert c.get("/api/teacher/prep/EX-99").status_code == 404
    st = c.get("/api/teacher/prep/stations").json()
    assert st[0]["usable"] and st[0]["mode"] == "recording"


def test_settings_reach_station(tmp_path, monkeypatch):
    c = client(tmp_path, monkeypatch)
    live = c.post("/api/teacher/lessons", json={"exercise_id": "EX-01", "class_name": "י׳2", "date": "2026-12-01",
                                                "stations": 4, "hint_quota": 1, "allow_ask": False}).json()
    code = live["lesson"]["code"]
    s = c.post("/api/join", json={"code": code, "label": "קבוצה א"}).json()
    assert s["hints"]["left"] == 1 and appmod.FLOWS[s["id"]].hint_quota == 1
    lessons = {l["id"]: l for l in c.get("/api/teacher/lessons").json()}
    assert lessons[live["lesson"]["id"]]["class_name"] == "י׳2"


def test_invalid_settings_and_unconfirmed_setup(tmp_path, monkeypatch):
    c = client(tmp_path, monkeypatch)
    assert c.post("/api/teacher/lessons", json={"exercise_id": "EX-01", "hint_quota": 9}).status_code == 422
    assert c.post("/api/teacher/lessons", json={"exercise_id": "EX-01", "deduction": "x"}).status_code == 422
    assert c.post("/api/teacher/lessons", json={"exercise_id": "EX-01", "setup_ack": False}).status_code == 409


def test_planned_lesson_is_closed_to_students_until_opened(tmp_path, monkeypatch):
    c = client(tmp_path, monkeypatch)
    live = c.post("/api/teacher/lessons", json={"exercise_id": "EX-01", "planned": True}).json()
    lid, code = live["lesson"]["id"], live["lesson"]["code"]
    assert c.post("/api/join", json={"code": code, "label": "א"}).status_code == 404
    c.post(f"/api/teacher/lessons/{lid}/open")
    assert c.post("/api/join", json={"code": code, "label": "א"}).status_code == 200
    assert c.post(f"/api/teacher/lessons/{lid}/explode").status_code == 404


def test_every_exercise_has_station_setup():
    from lab import content, setup
    for eid in content.exercises()["exercises"]:
        st = setup.start_setup(eid)
        assert st["point"] and st["expect"]
        assert {c["id"] for c in st["components"] if c["needed"]} >= {"VFD-01", "MOT-01", "LOAD-01"}
        assert "scenario" not in st and "live" not in st          # starting state only: safe for students
        assert "scenario" in content.answer_key()[eid]


def test_start_setup_matches_recording_start():
    from lab import app as appmod, content, setup
    from lab.ingest import resolve
    for eid, ex in content.exercises()["exercises"].items():
        rec = resolve(appmod.RECORDINGS, ex["recording"])
        first = rec.samples[0].values
        for e in setup.start_setup(eid)["expect"]:
            assert abs(first[e["channel"]] - e["value"]) <= max(0.03 * abs(e["value"]), 2), (eid, e)


def test_overload_exercise_flagged_not_live():
    from lab import content, setup
    from lab.ingest import resolve
    def teacher_setup(eid):
        return setup.teacher_setup(eid, resolve(appmod.RECORDINGS, content.exercises()["exercises"][eid]["recording"]))
    s4 = teacher_setup("EX-04")
    assert s4["live"]["ok"] is False
    assert {r["id"] for r in s4["envelope"] if r["level"] == "stop"} == {"R-MOT-01", "R-MOT-02"}
    s1 = teacher_setup("EX-01")
    assert s1["live"]["ok"] and all(r["level"] == "ok" for r in s1["envelope"])
