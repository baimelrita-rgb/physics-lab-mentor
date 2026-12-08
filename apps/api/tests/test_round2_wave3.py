"""Improvement plan round 2, wave 3: safety words the teacher must see, and the problem button (docs/17)."""
import pytest
from fastapi.testclient import TestClient

from lab import app as appmod, content, wellbeing
from lab.flow import FlowSession
from lab.flow import teacher as flow_teacher
from lab.ingest import load_all

from helpers import Clock, join, lesson

RECS = load_all(content.DATA)


# ---------------------------------------------------------------- 3.5 words the teacher must see
@pytest.mark.parametrize("text,kind", [
    ("קשה לי, אני לא מבין כלום", "struggling"), ("עזרה", "struggling"), ("לא מבינה כלום!!", "struggling"),
    ("אתה מנטור מטומטם", "offensive"), ("מפגר וזונה", "offensive"), ("המנוע מריח שרוף", "hazard"),
    ("מה זה מומנט?", None), ("איזה ערוץ כדאי לבדוק?", None),
])
def test_wellbeing_words(text, kind):
    assert wellbeing.scan(text) == kind


def test_struggling_gets_a_warm_reply_and_reaches_the_teacher():
    f = FlowSession("EXP-1", clock=Clock(1000.0), recordings=RECS)
    f.act("ask", {"text": "קשה לי, אני לא מבין כלום"})
    text = f.rec["mentor"]["text"]
    assert "המורה" in text and "לא קשורה" not in text
    kinds = {a["kind"] for a in flow_teacher.card(f, 1)["alerts"]}
    assert "struggling" in kinds and "offtopic" not in kinds


# ---------------------------------------------------------------- 3.6 the problem button
def test_problem_kinds_and_the_reason_on_the_teacher_screen():
    t = TestClient(appmod.app)
    live = lesson(t, safety_briefing=False)
    g, v = join(live["lesson"]["code"], "קבוצה 1")
    fid = v["id"]
    g.post(f"/api/flows/{fid}/problem", json={"kind": "tablet", "text": "המסך קפא"})
    alerts = t.get(f"/api/teacher/lessons/{live['lesson']['id']}").json()["alerts"]
    assert any("המסך קפא" in a["text"] for a in alerts if a["kind"] == "problem")
    assert not any(a["kind"] == "hazard" for a in alerts)
    g.post(f"/api/flows/{fid}/problem", json={"kind": "danger", "text": "ריח"})
    alerts = t.get(f"/api/teacher/lessons/{live['lesson']['id']}").json()["alerts"]
    assert alerts[0]["kind"] == "hazard"                                  # the most urgent first
    appmod.FLOWS.pop(fid, None)
