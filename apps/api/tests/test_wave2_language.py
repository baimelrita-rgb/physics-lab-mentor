"""Improvement plan U10: no internal codes in what teachers read on the live screen."""
import re

from fastapi.testclient import TestClient

from lab import app as appmod, teacher
from test_stage1 import _to_evidence, recs  # noqa: F401  (fixture)


def test_alert_titles_and_texts_have_no_internal_codes(recs):
    s, _ = _to_evidence(recs, "H-FREQ")
    ids = [s.add_reading("speed_rpm", 5)["id"], s.add_reading("speed_rpm", 20)["id"]]
    s.advance(); s.submit_reason("המהירות ירדה כי התדר ירד", ids)
    for a in teacher.alerts(s):
        text = a["title"] + " " + a["text"] + " " + a["suggest"]
        assert not re.search(r"\b(EX|M|H|K|R)-[A-Z0-9]+", text), text


def test_exercise_names_the_teacher_sees_are_titles_not_codes():
    t = TestClient(appmod.app)
    live = t.post("/api/teacher/lessons", json={"exercise_id": "EX-01", "setup_ack": True}).json()
    assert live["lesson"]["title"] and "EX-" not in live["lesson"]["title"]
