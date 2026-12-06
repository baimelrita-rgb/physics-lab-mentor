"""docs/23, stage 10, package D: the assessment assistant for inquiry groups and for a student over time.

The group report goes by the group's own abilities (its notes may name only them); the student report reads
the inquiry lessons too. Every report has a deterministic draft, used with no key and on any failure, and no
name of the class reaches the model or the report.
"""
from fastapi.testclient import TestClient

from lab import abilities, assessor
from lab import app as appmod
from lab.ai_provider import SimulatedProvider
from lab.flow import FlowSession
from lab.llm import Gateway
from test_stage3 import Fake
from tests.test_flow import RECS, Clock


def _group():
    f = FlowSession("EXP-1", clock=Clock(), recordings=RECS)
    f.rec["hypotheses"].append({"items": [{"text": "ביקשו מהווסת תדר אחר", "expect": "x", "code": "H-CMD"},
                                          {"text": "העומס עלה", "expect": "y", "code": "H-LOAD"}], "leading": 0, "t_run": 0, "at": 0})
    f.rec["ended"] = "done"
    return f


def test_the_draft_goes_by_the_group_s_abilities():
    f = _group()
    facts = assessor.flow_facts(f)
    titles = [a["title"] for a in abilities.suggest(f)]
    assert facts["aspects"] == titles and facts["rubric_max"] == 8
    assert facts["misconceptions"] and facts["final_hypothesis"]
    res = assessor.flow_assessment(None, f)
    assert res["source"] == "draft" and res["report"]["question_to_ask"].endswith("?")
    assert {n["aspect"] for n in res["report"]["aspect_notes"]} <= set(titles)
    assert assessor.validate_report("assess", res["report"], facts, []) == []


def test_a_note_on_an_aspect_the_group_was_not_graded_on_is_refused():
    f = _group()
    t = abilities.suggest(f)[0]["title"]
    good = {"summary": "הקבוצה שמרה מדידות.", "strengths": [], "gaps": [], "comment_for_grade": "עבודה סבירה.",
            "aspect_notes": [{"aspect": t, "suggested_score": 1, "agree_with_rubric": True, "note": "מדידה אחת"}],
            "parent_explanation": "הקבוצה התחילה לעבוד כמו מדענים.", "question_to_ask": "איזו מדידה הכי שכנעה אתכם?"}
    assert assessor.flow_assessment(Gateway(call=Fake(good)), f)["source"] == "llm"
    bad = {**good, "aspect_notes": [{"aspect": "איכות ראיה", "suggested_score": 1, "agree_with_rubric": True, "note": "x"}]}
    res = assessor.flow_assessment(Gateway(call=Fake(bad, bad)), f)
    assert res["source"] == "draft" and "aspect_score" in res["failures"]


def test_the_simulated_provider_and_the_endpoints():
    assert assessor.flow_assessment(Gateway(provider=SimulatedProvider()), _group())["source"] == "llm"
    t = TestClient(appmod.app)
    ids = [s["id"] for s in t.post("/api/teacher/roster", json={"class_name": "י׳ עוזר", "names": ["רון כהן"]}).json()["students"]]
    live = t.post("/api/teacher/lessons", json={"exercise_id": "EXP-1", "setup_ack": True, "class_name": "י׳ עוזר"}).json()
    fid = TestClient(appmod.app).post("/api/join", json={"code": live["lesson"]["code"], "label": "קבוצה ר",
                                                        "members": ids}).json()["id"]
    appmod.FLOWS[fid].rec["ended"] = "done"
    r = t.get(f"/api/teacher/flows/{fid}/assist").json()
    assert r["report"]["question_to_ask"].endswith("?") and "רון" not in str(r)
    st = t.get(f"/api/teacher/students/{ids[0]}/assist", params={"class_name": "י׳ עוזר"}).json()
    assert "ניסויי חקר בכיתה: 1" in st["report"]["summary"]                  # the inquiry lesson is read
    appmod.FLOWS.pop(fid, None)
