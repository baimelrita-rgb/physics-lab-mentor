"""UI plan wave 1: "we need the teacher" (hand) reaches the teacher's card first, and the urgency order."""
from lab import app as appmod, lessons

import helpers


def _lesson_and_group():
    from fastapi.testclient import TestClient
    t = TestClient(appmod.app)
    live = helpers.lesson(t)
    g, s = helpers.join(live["lesson"]["code"], "קבוצה 1")
    return t, g, live["lesson"]["id"], s["id"]


def test_hand_raise_reaches_teacher_first_and_is_cleared():
    t, g, lid, sid = _lesson_and_group()
    assert not g.get(f"/api/flows/{sid}").json()["hand"]
    assert g.post(f"/api/flows/{sid}/hand", json={"raised": True}).json()["hand"]["raised"] is True
    live = t.get(f"/api/teacher/lessons/{lid}").json()
    card = live["cards"][0]
    assert card["flag"] == "מבקשים את המורה" and card["hand_since"] is not None
    assert live["attention"] == [sid] and any(a["kind"] == "hand" for a in card["alerts"])
    t.post(f"/api/teacher/sessions/{sid}/hand_done")
    card = t.get(f"/api/teacher/lessons/{lid}").json()["cards"][0]
    assert card["hand_since"] is None and card["flag"] != "מבקשים את המורה"
    log = [e["type"] for e in appmod.FLOWS[sid].rec["log"] if "hand" in e["type"]]
    assert log == ["hand", "teacher.hand_done"]


def test_student_can_lower_own_hand():
    _, g, _, sid = _lesson_and_group()
    g.post(f"/api/flows/{sid}/hand", json={"raised": True})
    assert not g.post(f"/api/flows/{sid}/hand", json={"raised": False}).json()["hand"]


def test_safety_still_outranks_hand():
    assert lessons.URGENCY["hazard"] < lessons.URGENCY["safety"] < lessons.URGENCY["hand"] < lessons.URGENCY["stuck"]
