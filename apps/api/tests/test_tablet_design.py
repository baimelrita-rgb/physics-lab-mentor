"""New tablet design (Dec 2026): station check before the exercise, and the data behind the "i" buttons."""
from fastapi.testclient import TestClient

from lab import app as appmod, brains, content, teacher
from lab.setup import station_check


def _lesson_group(**opts):
    t = TestClient(appmod.app)
    live = t.post("/api/teacher/lessons", json={"exercise_id": "EX-01", "setup_ack": True, **opts}).json()
    g = TestClient(appmod.app)
    s = g.post("/api/join", json={"code": live["lesson"]["code"], "label": "קבוצה 1"}).json()
    return t, g, live["lesson"]["id"], s


def test_check_items_come_from_the_starting_point():
    items = {i["key"]: i for i in station_check("EX-01")}
    assert items["f_drive_hz"]["expect"] == "50 Hz"          # operating point B
    assert items["speed_rpm"]["expect"] == "≈ 1,468 rpm"
    assert items["torque_nm"]["expect"] == "0.65 N·m"       # a setting on that channel
    assert items["motor_temp_c"]["expect"] == "≈ 37 °C"     # a fixed value in the station brain
    assert all(i["info"] and i["display"] for i in items.values())
    assert {i["key"]: i["expect"] for i in station_check("EX-03")}["f_drive_hz"] == "25 Hz"   # operating point A


def test_lesson_with_station_check_gates_step_one_and_calls_the_teacher():
    t, g, lid, s = _lesson_group(station_check=True, safety_briefing=False)
    sid = s["id"]
    assert s["station_check"]["required"] is True and s["station_check"]["done"] is False
    assert g.post(f"/api/sessions/{sid}/theory", json={"choice": 0}).status_code == 409
    v = g.post(f"/api/sessions/{sid}/station_check", json={"key": "speed_rpm", "result": "bad"}).json()
    assert v["hand"] is True
    card = t.get(f"/api/teacher/lessons/{lid}").json()["cards"][0]
    assert any(a["kind"] == "station_check" and "מהירות ציר" in a["text"] for a in card["alerts"])
    for i in s["station_check"]["items"]:
        v = g.post(f"/api/sessions/{sid}/station_check", json={"key": i["key"], "result": "ok"}).json()
    assert v["station_check"]["done"] is True
    card = t.get(f"/api/teacher/lessons/{lid}").json()["cards"][0]
    assert not any(a["kind"] == "station_check" for a in card["alerts"])
    assert g.post(f"/api/sessions/{sid}/theory", json={"choice": 0}).status_code == 200


def test_station_check_off_by_default_and_refuses_unknown_keys():
    _, g, _, s = _lesson_group(safety_briefing=False)
    assert s["station_check"]["required"] is False and len(s["station_check"]["items"]) == 4
    assert g.post(f"/api/sessions/{s['id']}/station_check", json={"key": "nope", "result": "ok"}).status_code == 409
    assert g.post(f"/api/sessions/{s['id']}/theory", json={"choice": 0}).status_code == 200


def test_explanations_never_reveal_an_answer():
    leaks = [t for k in content.answer_key().values() for t in k.get("leak_terms", [])]
    texts = [h.get("explain", "") for h in brains.knowledge()["hypotheses"].values()]
    texts += [c.get("info", "") for c in content.channel_index().values()]
    texts += [b.get("why", "") for b in brains.station("ST-MOT-VFD")["safety"]["briefing"]]
    texts += [i.get("info", "") for i in brains.station("ST-MOT-VFD")["station_check"]]
    assert all(texts)
    for text in texts:
        assert not any(t in text for t in leaks), text


def test_student_view_carries_the_explanations():
    _, _, _, s = _lesson_group(safety_briefing=False)
    assert all(h["explain"] for h in s["exercise"]["hypotheses"])
    assert all(c["info"] for g in s["groups"] for c in g["channels"])
