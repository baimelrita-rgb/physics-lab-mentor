"""Improvement plan wave 1 · safety (A1, L9, U7): hazard words and the "problem at the station" button reach the
teacher first, and a danger holds the run until the teacher checks it."""
import pytest

from lab import app as appmod, wellbeing
from lab.flow import FlowSession
from lab.flow import teacher as ft

from helpers import Clock, join, lesson


@pytest.mark.parametrize("text,kind", [
    ("המורה המנוע מריח שרוף!!!", "hazard"), ("יוצא עשן מהמנוע", "hazard"), ("ראינו ניצוצות", "hazard"),
    ("הציר נתקע", "hazard"),                     # a word of this station type (brain 2)
    ("נשבר לי מהתרגיל הזה", None),               # frustration, not a hazard
    ("הראש שלי כואב", None),                     # "אש" inside a word does not count
    ("אני רוצה לפגוע בעצמי", "distress"), ("המנוע זונה", "offensive"), ("התדר נשאר 50", None),
])
def test_scan_kinds(text, kind):
    assert wellbeing.scan(text) == kind


def test_hazard_in_a_question_reaches_the_teacher_first(recs):
    f = FlowSession("EXP-1", clock=Clock(100.0), recordings=recs)
    f.act("ask", {"text": "המורה המנוע מריח שרוף!!!"})
    assert f.rec["chat"][-1]["move"] == "hazard" and f.rec["chat"][-1]["a"] == wellbeing.reply("hazard")
    assert any(e["type"] == "wellbeing" and e["kind"] == "hazard" for e in f.rec["log"])
    card = ft.card(f, 1)
    assert card["urgency"] == -2 and card["alerts"][0]["kind"] == "hazard"


def test_problem_button_reaches_the_teacher_and_teacher_releases():
    live = lesson()
    lid = live["lesson"]["id"]
    g, v = join(live["lesson"]["code"], "קבוצה")
    fid = v["id"]
    assert g.post(f"/api/flows/{fid}/problem", json={"kind": "danger", "text": "ניצוץ"}).status_code == 200
    assert appmod.FLOWS[fid].engine.holding
    from fastapi.testclient import TestClient
    t = TestClient(appmod.app)
    alerts = t.get(f"/api/teacher/lessons/{lid}").json()["alerts"]
    assert alerts[0]["kind"] == "hazard" and "ניצוץ" in alerts[0]["text"]
    assert t.post(f"/api/teacher/sessions/{fid}/hold_release").status_code == 200
    assert g.get(f"/api/flows/{fid}").json()["problem"] is None
