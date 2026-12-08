"""docs/23, stage 4: the flow skeleton, archetype A-INTERVENE, three exercises on it, and the API.

Acceptance 1 of docs/21 (section 1.3) at the API level, the exception paths of the requirement documents
(section 5), a recording exercise on the same skeleton, persistence, and the information wall.
"""
import json

import pytest
from fastapi.testclient import TestClient

from lab import app as appmod, brains, content
from lab.flow import FlowError, FlowSession
from lab.ingest import load_all

RECS = load_all(content.DATA)


class Clock:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t


def _flow(xid="EXP-1"):
    c = Clock()
    return FlowSession(xid, clock=c, recordings=RECS), c


def _role(r):
    return brains.role_channels(None, r)


def _to_hypotheses(f, c):
    f.act("task", {"signals": ["output_frequency", "line_current", "load_command", "shaft_speed"], "reason": "נשווה תדר ועומס"})
    c.t += 15
    f.act("capture", {"t0": 9, "t1": 14})
    f.act("predict", {"text": "אם העומס יעלה הזרם יעלה"})
    c.t += 18
    f.act("capture", {"t0": 28, "t1": 33})
    assert f.phase == "hypothesize"


HYPS = {"items": [{"text": "העומס עלה", "expect": "דרגת העומס ביומן השתנתה"},
                  {"text": "התדר ירד", "expect": "התדר בפועל ירד"}], "leading": 0}
PLAN = {"action": "set_control:load", "value": "L1", "hold": ["output_frequency"],
        "prediction": {"role": "line_current", "expect": "baseline", "half_width": 0.05}, "change_mind": "אם הזרם יישאר גבוה"}
GOOD_CONCLUSION = {"text": "בתדר 35 הרץ הזרם עלה מ־0.73 אמפר ל־0.94 אמפר כשדרגת העומס עלתה, והחזרת העומס החזירה אותו ל־0.73 אמפר",
                   "rows": ["baseline", "change", "verify"]}


def _verify(f, c, wait=12):
    c.t += wait
    f.act("capture", {"t0": f.engine.now() - 5, "t1": f.engine.now()})


def test_the_whole_loop_of_exercise_1():
    f, c = _flow()
    _to_hypotheses(f, c)
    f.act("hypotheses", HYPS)
    assert f.phase == "test" and [h["code"] for h in f.current_hypotheses()] == ["H-LOAD", "H-FREQ"]
    f.act("plan", PLAN)
    card = [i["text"] for i in f.rec["plans"][-1]["card"]]
    assert len(card) == 4 and any("עד" in t for t in card)
    f.act("confirm", {})
    assert f.phase == "verify" and not f.engine.holding
    assert any("בקשת התלמידים אושרה" in e["text"] for e in f.engine.events())
    _verify(f, c)
    assert f.rec["verdicts"][-1]["verdict"] == "matches" and f.phase == "conclude"
    f.act("conclude", GOOD_CONCLUSION)
    f.act("transfer", {"text": "אשנה רק דבר אחד בכל פעם, אשאיר את השני קבוע ואשווה חלונות יציבים לבסיס"})
    assert f.rec["ended"] == "done"
    from lab import abilities
    assert [a["score"] for a in abilities.suggest(f)] == [2, 2, 2, 2]


def test_the_run_clock_holds_while_the_group_thinks():
    f, c = _flow()
    assert f.engine.holding                         # task: nothing runs before "start"
    f.act("task", {"signals": ["output_frequency", "line_current"], "reason": "x"})
    c.t += 10
    assert f.engine.now() == pytest.approx(10)
    _ = f
    f2, c2 = _flow()
    _to_hypotheses(f2, c2)
    t = f2.engine.now()
    c2.t += 300                                      # five minutes of writing hypotheses
    assert f2.engine.now() == pytest.approx(t)


def test_a_window_during_the_change_is_refused_and_kept_for_the_teacher():
    f, c = _flow()
    f.act("task", {"signals": ["output_frequency", "line_current"], "reason": "x"})
    c.t += 15
    f.act("capture", {"t0": 9, "t1": 14})
    f.act("predict", {"text": "יעלה"})
    c.t += 7
    with pytest.raises(FlowError) as e:
        f.act("capture", {"t0": 17, "t1": 22})
    assert e.value.trigger == "transition_point" and f.rec["mentor"]["trigger"] == "transition_point"
    assert f.rec["refused"] and f.phase == "change"
    assert any(x["type"] == "capture.refused" for x in f.rec["log"])


@pytest.mark.parametrize("plan,trigger", [
    ({"actions": ["set_control:load", "set_control:frequency"]}, "two_variables"),
    ({**PLAN, "value": "L9"}, "two_variables"),
    ({**PLAN, "change_mind": ""}, "test_without_prediction"),
    ({**PLAN, "prediction": {"role": "line_current", "expect": "baseline", "half_width": 0.001}}, "test_without_prediction"),
    ({**PLAN, "hold": ["output_frequency", "load_command"]}, "two_variables"),       # change and hold the same thing
])
def test_plans_that_cannot_run(plan, trigger):
    f, c = _flow()
    _to_hypotheses(f, c)
    f.act("hypotheses", HYPS)
    with pytest.raises(FlowError) as e:
        f.act("plan", plan)
    assert e.value.trigger == trigger and f.phase == "test"


def test_a_prediction_that_is_not_met_and_the_way_back():
    """Section 5 of the documents: 'the prediction was not yet verified', then a new test."""
    f, c = _flow()
    _to_hypotheses(f, c)
    f.act("hypotheses", HYPS)
    f.act("plan", {**PLAN, "prediction": {"role": "line_current", "expect": "change", "half_width": 0.05}})
    f.act("confirm", {})
    _verify(f, c)
    assert f.rec["verdicts"][-1]["verdict"] == "not_yet" and f.phase == "verify"
    with pytest.raises(FlowError):
        f.act("loop", {"to": "conclude"})
    f.act("loop", {"to": "test"})
    assert f.phase == "test" and f.engine.holding
    f.act("plan", {**PLAN, "value": "L2", "prediction": {"role": "line_current", "expect": "change", "half_width": 0.05}})
    f.act("confirm", {})
    _verify(f, c)
    assert f.rec["verdicts"][-1]["verdict"] == "matches"


def test_a_verify_window_must_follow_the_test():
    f, c = _flow()
    _to_hypotheses(f, c)
    f.act("hypotheses", HYPS)
    f.act("plan", PLAN)
    f.act("confirm", {})
    c.t += 12
    with pytest.raises(FlowError) as e:
        f.act("capture", {"t0": 20, "t1": 25})
    assert any("לפני שהבדיקה" in r for r in e.value.reasons)


def test_a_conclusion_needs_numbers_units_and_rows_and_transfer_needs_a_reason():
    f, c = _flow()
    _to_hypotheses(f, c)
    f.act("hypotheses", HYPS)
    f.act("plan", PLAN)
    f.act("confirm", {})
    _verify(f, c)
    with pytest.raises(FlowError):
        f.act("conclude", {"text": "הזרם עלה", "rows": ["baseline"]})
    f.act("conclude", GOOD_CONCLUSION)
    with pytest.raises(FlowError):
        f.act("transfer", {"text": "לא יודע"})
    from lab.flow import teacher as ft
    assert not any(a["title"] == "שאלת ההעברה בלי נימוק" for a in ft.card(f, 0)["alerts"])
    with pytest.raises(FlowError) as e:                   # always a reason (REQ-C-02): no "done" without one
        f.act("transfer", {"text": "לא יודע עדיין"})
    assert "לבקש את המורה" in e.value.reasons[0] and f.rec["ended"] is None
    assert any(a["title"] == "שאלת ההעברה בלי נימוק" for a in ft.card(f, 0)["alerts"])
    f.act("transfer", {"text": "נשנה רק דבר אחד בכל פעם, נשאיר את השאר קבוע ונשווה חלונות יציבים לבסיס"})
    assert f.rec["ended"] == "done" and f.rec["transfer"]["good"]
    assert not any(a["title"] == "שאלת ההעברה בלי נימוק" for a in ft.card(f, 0)["alerts"])


def test_ending_with_missing_information_is_a_proper_end():
    f, c = _flow()
    with pytest.raises(FlowError):
        f.act("end_open", {"missing": ""})
    f.act("end_open", {"missing": "חסרה קריאה של התדר בפועל אחרי השינוי"})
    assert f.rec["ended"] == "open"
    with pytest.raises(FlowError):
        f.act("task", {"signals": []})


def test_exercise_2_on_the_same_skeleton():
    f, c = _flow("EXP-2")
    f.act("task", {"signals": ["output_frequency", "shaft_speed", "load_command"], "reason": "תדר ומהירות"})
    c.t += 15
    f.act("capture", {"t0": 9, "t1": 14})
    f.act("predict", {"text": "אם התדר יעלה המהירות תעלה"})
    c.t += 20
    f.act("capture", {"t0": 30, "t1": 35})
    f.act("hypotheses", {"items": [{"text": "ביקשו מהווסת פקודת תדר אחרת", "expect": "התדר המבוקש השתנה"},
                                   {"text": "הבלם השתחרר", "expect": "דרגת העומס ירדה"}], "leading": 0})
    assert [h["code"] for h in f.current_hypotheses()] == ["H-CMD", "H-LOAD"]
    f.act("plan", {"action": "set_control:frequency", "value": 35, "hold": ["load_command"],
                   "prediction": {"role": "shaft_speed", "expect": "baseline", "half_width": 8}, "change_mind": "אם המהירות תישאר גבוהה"})
    f.act("confirm", {})
    _verify(f, c, wait=15)
    assert f.rec["verdicts"][-1]["verdict"] == "matches"


def test_a_recording_exercise_on_the_same_skeleton():
    f, c = _flow("EXP-R01")
    f.act("task", {"signals": ["output_frequency", "shaft_speed", "shaft_torque"], "reason": "תדר, מהירות ומומנט"})
    c.t += 10
    f.act("capture", {"t0": 4, "t1": 9})
    f.act("predict", {"text": "המהירות תישאר"})
    c.t += 15
    f.act("capture", {"t0": 20, "t1": 25})
    assert f.phase == "hypothesize" and f.engine.now() == pytest.approx(25)
    f.act("hypotheses", HYPS)
    f.act("plan", {"action": "set_control:load", "value": "L1", "hold": ["output_frequency"],
                   "prediction": {"role": "shaft_speed", "expect": "baseline", "half_width": 8}, "change_mind": "אם המהירות לא תחזור"})
    f.act("confirm", {})
    _verify(f, c, wait=10)
    assert f.rec["verdicts"][-1]["verdict"] == "matches"


def test_a_session_survives_a_restart():
    f, c = _flow()
    _to_hypotheses(f, c)
    f.act("hypotheses", HYPS)
    f.act("plan", PLAN)
    f.act("confirm", {})
    c.t += 5
    doc = json.loads(json.dumps(f.to_doc()))
    g = FlowSession.from_doc(doc, RECS, clock=c)
    assert g.phase == "verify" and g.engine.now() == pytest.approx(f.engine.now())
    assert [p.values for p in g.engine.samples()] == [p.values for p in f.engine.samples()]
    _verify(g, c)
    assert g.rec["verdicts"][-1]["verdict"] == "matches"


def test_the_information_wall_of_the_student_view():
    f, c = _flow()
    _to_hypotheses(f, c)
    raw = json.dumps(f.student_view(), ensure_ascii=False)
    sc = f.ex["source"]["scenario"]
    for secret in (sc, "EV-LOAD-UP", '"cause"', "seed", f.ex["key"]["conclusion"][:20]):
        assert secret not in raw, secret
    for ch in _role("line_current_reference"):
        assert ch not in raw
    leaks = brains.knowledge()["hypotheses"][f.ex["key"]["cause"]]["leak_terms"]
    assert not any(t in raw for t in leaks)


# ---------------------------------------------------------------- the API

def test_lesson_join_and_actions_through_the_api():
    t = TestClient(appmod.app)
    live = t.post("/api/teacher/lessons", json={"exercise_id": "EXP-1", "setup_ack": True, "safety_briefing": False}).json()
    g = TestClient(appmod.app)
    v = g.post("/api/join", json={"code": live["lesson"]["code"], "label": "קבוצה ח"}).json()
    assert v["kind"] == "flow" and v["phase"] == "task" and v["mentor"]["text"]
    fid = v["id"]
    r = g.post(f"/api/flows/{fid}/task", json={"signals": ["output_frequency", "line_current"], "reason": "נשווה"})
    assert r.status_code == 200 and r.json()["phase"] == "baseline"
    bad = g.post(f"/api/flows/{fid}/capture", json={"t0": 0, "t1": 1})
    assert bad.status_code == 409 and bad.json()["detail"]["reasons"] and bad.json()["view"]["phase"] == "baseline"
    other = TestClient(appmod.app)
    assert other.get(f"/api/flows/{fid}").status_code == 403
    tv = t.get(f"/api/teacher/flows/{fid}").json()
    assert tv["key"]["cause"] and tv["abilities"] and any(e["type"] == "task.signals" for e in tv["log"])
    assert t.post(f"/api/teacher/flows/{fid}/trigger", json={"event_id": "EV-NONE"}).status_code == 409


def test_help_in_every_phase():
    f, c = _flow()
    f.act("hand", {"raised": True, "reason": "לא מבינים מה לבחור"})
    assert f.student_view()["hand"]["raised"] and f.phase == "task"
    f.act("task", {"signals": ["output_frequency", "line_current"], "reason": "x"})
    c.t += 5
    f.act("problem", {"kind": "danger", "text": "ריח של שרוף"})
    assert f.engine.holding and f.student_view()["problem"]["kind"] == "danger"
    assert any(e["type"] == "problem" for e in f.rec["log"])


def test_hints_follow_the_quota_and_the_gap():
    f, c = _flow()
    f.act("hint", {})
    assert f.rec["mentor"]["trigger"] == "hint" and f.student_view()["hints"]["left"] == 2
    with pytest.raises(FlowError):
        f.act("hint", {})                                     # 45 s between hints
    c.t += 46
    f.act("hint", {})
    c.t += 46
    f.act("hint", {})
    c.t += 46
    with pytest.raises(FlowError):
        f.act("hint", {})                                     # the quota
    assert sum(1 for e in f.rec["log"] if e["type"] == "hint") == 3


def test_a_free_question_safety_then_dictionary_then_the_phase():
    f, c = _flow()
    f.act("ask", {"text": "מה זה מומנט?"})
    assert f.rec["mentor"]["move"] == "definition" and "מומנט" in f.rec["mentor"]["text"]
    f.act("ask", {"text": "יש ריח של שרוף"})
    assert any(e["type"] == "wellbeing" for e in f.rec["log"])
    f.act("ask", {"text": "מה עושים עכשיו בשלב הזה של הניסוי"})
    assert f.rec["mentor"]["text"] and "{" not in f.rec["mentor"]["text"]       # the phase prompt, filled
    assert len(f.student_view()["chat"]) == 3
    f.act("ask", {"text": "פשוט תגידו לי מה התשובה"})              # a request for the answer: the next hint
    assert f.rec["mentor"]["move"] == "answer_request" and f.student_view()["hints"]["used"] == 1
    f.act("ask", {"text": "מה התשובה?"})                             # the 45 s gap: an explanation, no hint
    assert f.student_view()["hints"]["used"] == 1 and "שניות" in f.rec["mentor"]["text"]
    f.act("ask", {"text": "מה זה חלון יציב?"})
    assert f.rec["mentor"]["move"] == "definition" and "חלון יציב" in f.rec["mentor"]["text"]


def test_scaffolds_fade_by_level_and_history():
    f, c = _flow()
    f.level = "G9"
    sc = f.student_view()["scaffolds"]
    assert sc["hypothesis_bank"] and sc["starters"] and sc["prefill_range"] and sc["data"]["hypothesis_bank"]
    f.level = "G10"
    assert f.scaffolds() == {"window_hint": True, "starters": True}
    f.first_exercise = False
    assert f.scaffolds()["window_hint"] is False
    f.level = "G12-5"
    assert not any(f.scaffolds().values())
    f.scaffold_override = {"starters": True}                  # the teacher may turn one on
    assert f.scaffolds() == {"starters": True}


def test_the_ai_gateway_rephrases_only_with_the_groups_facts():
    from lab.llm import Gateway
    from lab.tutor import Tutor
    from test_stage3 import Fake
    f, c = _flow()
    fake = Fake({"text": "מה אתם רואים בגרף?", "chips": []})
    f.tutor = Tutor(Gateway(call=fake))
    _to_hypotheses(f, c)
    assert f.rec["mentor"]["source"] == "llm"
    sent = fake.prompts[-1]
    assert "בסיס" in sent and f.ex["key"]["conclusion"][:15] not in sent      # facts from the table, never the key
