"""A lesson end to end over the API (code, join, the key hidden from the tablet, pause, a teacher message), and the
safety envelope of the recordings."""
import json

from fastapi.testclient import TestClient

from lab import app as appmod

import helpers


def test_api_lesson_join_and_answer_wall():
    c = TestClient(appmod.app)
    live = helpers.lesson(c)
    code, lid = live["lesson"]["code"], live["lesson"]["id"]
    tab, st = helpers.join(code, "קבוצה א")
    assert st["label"] == "קבוצה א"
    assert c.post("/api/join", json={"code": "000000x", "label": "x"}).status_code == 404
    cards = c.get(f"/api/teacher/lessons/{lid}").json()["cards"]
    assert cards[0]["id"] == st["id"]
    key = appmod.FLOWS[st["id"]].ex["key"]
    det = c.get(f"/api/teacher/flows/{st['id']}").json()
    assert key["cause"] in json.dumps(det, ensure_ascii=False)           # the teacher sees the key
    student = json.dumps(tab.get(f"/api/flows/{st['id']}").json(), ensure_ascii=False)
    assert key["cause"] not in student and '"cause"' not in student          # the tablet does not
    if key.get("conclusion") not in (None, "-"):
        assert key["conclusion"] not in student
    c.post(f"/api/teacher/lessons/{lid}/pause")
    assert tab.get(f"/api/flows/{st['id']}").json()["paused"] is True
    c.post(f"/api/teacher/lessons/{lid}/resume")
    c.post(f"/api/teacher/sessions/{st['id']}/message", json={"text": "בדקו את תדר היציאה"})
    assert "בדקו את תדר היציאה" in json.dumps(tab.get(f"/api/flows/{st['id']}").json(), ensure_ascii=False)


def test_envelope_only_in_overload_recording(recs):
    from lab import envelope
    from lab.ingest import resolve
    hits = {name: envelope.for_recording(resolve(recs, name)) for name in
            ["E01", "E02", "E03", "E04", "N01_25HZ", "N02_50HZ", "N03_LOAD_STEP"]}
    assert all(not v for k, v in hits.items() if k != "E04")
    stops = {(e["rule"], e["t"]) for e in hits["E04"] if e["level"] == "stop"}
    assert stops == {("R-MOT-01", 16), ("R-MOT-02", 16)}
