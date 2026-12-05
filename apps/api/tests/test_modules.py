"""docs/23, stage 10: the lesson modules (docs/21, section 15). The registry is data (content/modules.yaml): a
module is on or off for a lesson, with a default by the exercise's source or the class level, and a few are
always on. A module that was already a lesson setting keeps that setting as its source of truth.
"""
import pytest
from fastapi.testclient import TestClient

from lab import app as appmod
from lab import modules
from lab.flow import FlowError, FlowSession
from tests.test_flow import RECS, Clock


def test_the_registry_and_its_defaults():
    reg = modules.registry()
    assert {"read_aloud", "ai_why", "free_question", "hint_gap", "hand", "problem", "wellbeing", "safety_briefing"} <= set(reg)
    assert all(m.get("title") and m.get("group") in modules.groups() for m in reg.values())
    assert modules.default("safety_briefing", "EXP-1") is False             # a simulation
    assert modules.default("safety_briefing", "EX-01") is False             # a recording (an older exercise)
    assert modules.default("simple_view", "EXP-1", "G9") is True             # the level's simple display
    assert modules.default("simple_view", "EXP-1", "G12-5") is False
    on = modules.resolve({"wellbeing": False, "problem": False, "hand": False}, "EXP-1")
    assert on["wellbeing"] and on["problem"] and not on["hand"]              # locked modules stay on


def test_a_lesson_keeps_the_modules_and_the_old_settings_follow_them():
    t = TestClient(appmod.app)
    assert t.post("/api/teacher/lessons", json={"exercise_id": "EXP-1", "setup_ack": True, "modules": {"nope": True}}).status_code == 422
    opts = t.get("/api/teacher/modules?exercise_id=EXP-1&level=G9").json()
    by = {m["id"]: m for m in opts["modules"]}
    assert by["simple_view"]["default"] and by["wellbeing"]["locked"] and opts["groups"]
    live = t.post("/api/teacher/lessons", json={"exercise_id": "EXP-1", "setup_ack": True, "level": "G10",
                                                "modules": {"free_question": False, "hand": False, "ai_why": False,
                                                            "safety_briefing": False, "simple_view": True}}).json()
    lesson = appmod.LESSONS[live["lesson"]["id"]]
    assert lesson.allow_ask is False and lesson.simple_view is True and lesson.safety_briefing is False
    assert lesson.modules["hand"] is False and lesson.modules["read_aloud"] is True and lesson.modules["wellbeing"] is True
    # an older client without modules: the old fields still decide
    old = t.post("/api/teacher/lessons", json={"exercise_id": "EXP-1", "setup_ack": True, "allow_ask": False}).json()
    assert modules.lesson_modules(appmod.LESSONS[old["lesson"]["id"]])["free_question"] is False


def test_the_tablet_follows_the_lesson():
    t = TestClient(appmod.app)
    live = t.post("/api/teacher/lessons", json={"exercise_id": "EXP-1", "setup_ack": True,
                                                "modules": {"free_question": False, "hand": False, "ai_why": False,
                                                            "read_aloud": False, "hint_gap": False}}).json()
    g = TestClient(appmod.app)
    v = g.post("/api/join", json={"code": live["lesson"]["code"], "label": "קבוצה מ"}).json()
    fid = v["id"]
    assert v["modules"] == {"read_aloud": False, "large_text": True, "ai_why": False, "free_question": False, "hand": False, "glossary": True}
    assert g.post(f"/api/flows/{fid}/ask", json={"text": "מה זה זרם?"}).status_code == 409
    assert g.post(f"/api/flows/{fid}/hand", json={"raised": True}).status_code == 409
    assert g.post(f"/api/flows/{fid}/hint", json={}).status_code == 200
    r = g.post(f"/api/flows/{fid}/hint", json={})                            # no 45 s gap in this lesson
    assert r.status_code == 200 and r.json()["hints"]["wait"] == 0
    assert not r.json()["mentor"]["why"]                                      # no "why" under the mentor
    assert g.post(f"/api/flows/{fid}/problem", json={"kind": "other"}).status_code == 200    # always on
    appmod.FLOWS.pop(fid, None)


def test_a_session_without_a_lesson_and_an_old_saved_session_have_the_defaults():
    f = FlowSession("EXP-1", clock=Clock(), recordings=RECS)
    assert f.modules["hand"] and f.modules["free_question"] and f.module("hint_gap")
    d = f.to_doc()
    d["modules"] = []                                                         # saved before modules
    again = FlowSession.from_doc(d, RECS, clock=Clock())
    assert again.modules == f.modules
    f.modules["free_question"] = False
    with pytest.raises(FlowError):
        f.act("ask", {"text": "מה זה זרם?"})
