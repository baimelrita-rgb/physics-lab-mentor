"""Improvement plan U10: no internal codes in what teachers read on the live screen."""
import re

from fastapi.testclient import TestClient

from lab import app as appmod
from lab.flow import teacher as flow_teacher

from helpers import join, lesson

CODE = re.compile(r"\b(EX|EXP|M|H|K|R)-[A-Z0-9]+")


def test_alert_titles_and_texts_have_no_internal_codes():
    live = lesson(class_name="י׳ קודים")
    _, v = join(live["lesson"]["code"], "קבוצה ק")
    f = appmod.FLOWS[v["id"]]
    f.act("hand", {"raised": True, "reason": "צריך עזרה"})
    f.act("problem", {"kind": "danger", "text": "ריח של שרוף"})
    f.rec["log"] = [dict(e, at=e["at"] - flow_teacher.STUCK_S - 60) if e["type"] == "phase.entered" else e
                    for e in f.rec["log"]]
    alerts = TestClient(appmod.app).get(f"/api/teacher/lessons/{live['lesson']['id']}").json()["alerts"]
    assert {a["kind"] for a in alerts} >= {"hand", "hazard", "stuck"}
    for a in alerts:
        text = a["title"] + " " + a["text"] + " " + a["suggest"]
        assert not CODE.search(text), text
    appmod.FLOWS.pop(f.id, None)


def test_exercise_names_the_teacher_sees_are_titles_not_codes():
    live = lesson(exercise_id="EX-01")                    # an old id opens the inquiry exercise that replaced it
    assert live["lesson"]["exercise_id"] == "EXP-R01"
    assert live["lesson"]["title"] and not CODE.search(live["lesson"]["title"])
