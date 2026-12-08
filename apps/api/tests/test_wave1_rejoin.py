"""Improvement plan wave 1 · A3, U13: coming back with the same name continues the group."""
from fastapi.testclient import TestClient

from lab import app as appmod


def _lesson():
    t = TestClient(appmod.app)
    live = t.post("/api/teacher/lessons", json={"exercise_id": "EX-01", "setup_ack": True, "safety_briefing": False}).json()
    return t, live["lesson"]["code"], live["lesson"]["id"]


def test_same_name_is_not_a_new_group():
    t, code, lid = _lesson()
    g = TestClient(appmod.app)
    first = g.post("/api/join", json={"code": code, "label": "קבוצה 1"}).json()
    assert g.post(f"/api/flows/{first['id']}/hand", json={"raised": True, "reason": "צריך עזרה"}).status_code == 200
    again = TestClient(appmod.app)                                     # a fresh tablet: no cookie
    r = again.post("/api/join", json={"code": code, "label": " קבוצה  1"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "GROUP_EXISTS"
    r = again.post("/api/join", json={"code": code, "label": "קבוצה 1", "resume": True})
    assert r.status_code == 200 and r.json()["id"] == first["id"] and r.json()["hand"]["raised"] is True
    assert len(t.get(f"/api/teacher/lessons/{lid}").json()["cards"]) == 1
    assert g.post(f"/api/flows/{first['id']}/hint", json={}).status_code == 403    # the old tablet was released
    assert again.post(f"/api/flows/{first['id']}/hint", json={}).status_code == 200


def test_a_different_name_is_a_new_group():
    t, code, lid = _lesson()
    TestClient(appmod.app).post("/api/join", json={"code": code, "label": "קבוצה 1"})
    assert TestClient(appmod.app).post("/api/join", json={"code": code, "label": "קבוצה 2"}).status_code == 200
    assert len(t.get(f"/api/teacher/lessons/{lid}").json()["cards"]) == 2


def test_card_shows_the_phases():
    t, code, lid = _lesson()
    TestClient(appmod.app).post("/api/join", json={"code": code, "label": "קבוצה 1"})
    card = t.get(f"/api/teacher/lessons/{lid}").json()["cards"][0]
    assert card["phase_n"] == 1 and card["phases_total"] > 1 and card["phase_label"] and card["step"] == 0
