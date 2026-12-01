"""UI plan wave 1: "we need the teacher" (hand), urgency order, manifest served."""
from fastapi.testclient import TestClient

from lab import app as appmod, teacher


def _lesson_and_group():
    t = TestClient(appmod.app)
    live = t.post("/api/teacher/lessons", json={"exercise_id": "EX-01", "setup_ack": True}).json()
    g = TestClient(appmod.app)
    s = g.post("/api/join", json={"code": live["lesson"]["code"], "label": "קבוצה 1"}).json()
    return t, g, live["lesson"]["id"], s["id"]


def test_hand_raise_reaches_teacher_first_and_is_cleared():
    t, g, lid, sid = _lesson_and_group()
    assert g.get(f"/api/sessions/{sid}").json()["hand"] is False
    assert g.post(f"/api/sessions/{sid}/hand", json={"raised": True}).json()["hand"] is True
    card = t.get(f"/api/teacher/lessons/{lid}").json()["cards"][0]
    assert card["flag"] == "יד מורמת" and card["urgency"] == -1 and card["hand_since"] is not None
    assert any(a["kind"] == "hand" for a in card["alerts"])
    t.post(f"/api/teacher/sessions/{sid}/hand_done")
    card = t.get(f"/api/teacher/lessons/{lid}").json()["cards"][0]
    assert card["hand_since"] is None and card["flag"] != "יד מורמת"
    s = appmod.SESSIONS[sid]
    assert [e["type"] for e in s.events if "hand" in e["type"]] == ["student.hand_raised", "teacher.hand_done"]


def test_student_can_lower_own_hand():
    _, g, _, sid = _lesson_and_group()
    g.post(f"/api/sessions/{sid}/hand", json={"raised": True})
    assert g.post(f"/api/sessions/{sid}/hand", json={"raised": False}).json()["hand"] is False


def test_safety_still_outranks_hand():
    assert teacher.URGENCY["safety"] < teacher.URGENCY["hand"] < teacher.URGENCY["stuck"]


def test_way_home_only_in_practice():
    """The tablet shows "back to home" in practice without a lesson, never to a group in a lesson."""
    _, g, _, sid = _lesson_and_group()
    assert g.get(f"/api/sessions/{sid}").json()["practice"] is False
    p = TestClient(appmod.app)
    assert p.post("/api/sessions", json={"exercise_id": "EX-01"}).json()["practice"] is True
