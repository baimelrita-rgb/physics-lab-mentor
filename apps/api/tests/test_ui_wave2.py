"""UI plan wave 2: pacing by step, discussion snapshots, confirm-all, header badge, 8 steps."""
from fastapi.testclient import TestClient

from lab import app as appmod
from lab.session import STEPS


def _lesson():
    t = TestClient(appmod.app)
    live = t.post("/api/teacher/lessons", json={"exercise_id": "EX-01", "setup_ack": True}).json()
    return t, live["lesson"]["id"], live["lesson"]["code"]


def _join(code, label="g"):
    g = TestClient(appmod.app)
    return g, g.post("/api/join", json={"code": code, "label": label}).json()["id"]


def test_eight_steps():
    assert len(STEPS) == 8 and STEPS[-2] == "בדיקה חוזרת"


def test_pace_holds_class_and_late_joiners():
    t, lid, code = _lesson()
    g, sid = _join(code)
    assert t.post(f"/api/teacher/lessons/{lid}/pace", json={"step": 0}).json()["pace_limit"] == 0
    assert g.get(f"/api/sessions/{sid}").json()["held"] is True
    g.post(f"/api/sessions/{sid}/safety_ack")
    g.post(f"/api/sessions/{sid}/theory", json={"choice": 0})
    r = g.post(f"/api/sessions/{sid}/advance")
    assert r.status_code == 409 and "held" in r.text
    g2, sid2 = _join(code, "late")
    assert appmod.SESSIONS[sid2].pace_limit == 0
    t.post(f"/api/teacher/lessons/{lid}/pace", json={"step": -1})
    assert g.post(f"/api/sessions/{sid}/advance").json()["state"] == "PREDICT"
    assert t.post(f"/api/teacher/lessons/{lid}/pace", json={"step": 99}).status_code == 422


def test_snapshots_are_kept_without_names():
    t, lid, code = _lesson()
    _, sid = _join(code, "קבוצה סודית")
    live = t.post(f"/api/teacher/lessons/{lid}/snapshots", json={"session_id": sid, "text": "המומנט עלה"}).json()
    snap = live["snapshots"][0]
    assert snap["text"] == "המומנט עלה" and "label" not in snap
    t.post(f"/api/teacher/lessons/{lid}/snapshots", json={"session_id": sid, "text": "המומנט עלה"})   # no duplicates
    assert len(t.get(f"/api/teacher/lessons/{lid}").json()["snapshots"]) == 1
    assert t.delete(f"/api/teacher/lessons/{lid}/snapshots/{snap['id']}").json()["snapshots"] == []
    assert t.post(f"/api/teacher/lessons/{lid}/snapshots", json={"session_id": "nope", "text": "x"}).status_code == 422


def test_confirm_all_lists_groups_to_review():
    t, lid, code = _lesson()
    _join(code, "early")
    res = t.post(f"/api/teacher/lessons/{lid}/confirm_all").json()["confirm_result"]
    assert res["confirmed"] == [] and res["review"][0]["label"] == "early"


def test_header_badge_counts_groups_that_need_the_teacher():
    t, lid, code = _lesson()
    g, sid = _join(code)
    row = lambda: next(x for x in t.get("/api/teacher/lessons").json() if x["id"] == lid)
    assert row()["attention"] == 0
    g.post(f"/api/sessions/{sid}/hand", json={"raised": True})
    assert row()["attention"] == 1 and row()["safety"] == 0
