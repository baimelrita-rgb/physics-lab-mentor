"""docs/23, stage 9 (packages a, b): the archetypes of a physical fault and of a measurement fault.

Acceptance 3 of docs/21 (section 1.3): the teacher starts the event, a row after the protection acted is
questioned, the independent source is revealed only after a prediction, and missing data ends as an open
finding for the teacher. Acceptance 4: two paths on the same record get different questions, naming a
sensor fault with no independent reading gets a follow-up question, and a qualified conclusion is accepted.
"""
import pytest
from fastapi.testclient import TestClient

from lab import abilities, app as appmod, brains
from lab.flow import FlowError, FlowSession, exercises
from lab.flow import teacher as ft
from lab.flow.student_sim import solve


class Clock:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t


def _start(xid, signals=("line_current", "drive_state", "output_frequency")):
    c = Clock()
    f = FlowSession(xid, clock=c)
    f.act("task", {"signals": list(signals), "reason": "נשווה כל מוליך לפני ובזמן השינוי"})
    c.t += 10
    f.act("capture", {"t0": 4, "t1": 9})
    f.act("predict", {"text": "שלושת הזרמים יישארו קרובים זה לזה"})
    assert f.phase == "change"
    return f, c


def _exp3_to_test(f, c):
    f.engine.trigger("EV-PHASE-LOSS")
    tf = f.engine.now()
    c.t += 3
    return tf


HYPS = {"items": [{"text": "באחד המוליכים לא עבר זרם", "expect": "גם המודד העצמאי יראה קרוב לאפס"},
                  {"text": "החיישן התקלקל", "expect": "המודד העצמאי יראה זרם רגיל"}], "leading": 0}


def _plan(f, instance, t, expect, half=0.05):
    f.act("plan", {"action": "reveal_source:clamp_meter", "instance": instance, "t": t,
                   "prediction": {"text": "המודד העצמאי יראה את הערך הזה באותו רגע", "expect": expect, "half_width": half},
                   "change_mind": "אם המודד יראה ערך אחר"})


def test_exp3_a_row_after_the_stop_is_questioned_and_the_moment_before_is_saved():
    f, c = _start("EXP-3")
    assert "מצב הווסת" in f.rec["mentor"]["text"] and "{" not in f.rec["mentor"]["text"]
    tf = _exp3_to_test(f, c)
    with pytest.raises(FlowError) as e:                     # after the drive blocked: all three are zero
        f.act("capture", {"t": tf + 1.0})
    assert e.value.trigger == "after_trip_only" and "עדיין" in f.rec["mentor"]["text"]
    with pytest.raises(FlowError):                          # before the event: nothing changed yet
        f.act("capture", {"t": tf - 1.0})
    f.act("capture", {"t": tf + 0.2})
    assert f.phase == "hypothesize" and f.rec["snapshots"][-1]["role"] == "change"
    tl = [x["mark"] for x in ft.timeline(f) if x["mark"]]
    assert "early" in tl and "correction" in tl
    assert abilities.RULES["event_order"](f)[0] == 1


def test_exp3_the_independent_source_needs_the_same_conductor_and_moment_and_a_prediction():
    f, c = _start("EXP-3")
    tf = _exp3_to_test(f, c)
    f.act("capture", {"t": tf + 0.2})
    f.act("hypotheses", HYPS)
    t = f.rec["snapshots"][-1]["t"]
    with pytest.raises(FlowError) as e:                      # another conductor: it moved less
        _plan(f, "U", t, "change")
    assert e.value.trigger == "mismatch_pair"
    with pytest.raises(FlowError) as e:                      # a moment that was not saved
        _plan(f, "V", t + 2.0, "change")
    assert e.value.trigger == "mismatch_pair"
    with pytest.raises(FlowError) as e:                      # no prediction before the reveal
        f.act("plan", {"action": "reveal_source:clamp_meter", "instance": "V", "t": t, "prediction": {"half_width": 0.05}, "change_mind": "x"})
    assert e.value.trigger == "test_without_prediction"
    assert not f.rec.get("reveals")                           # nothing was revealed by the refused plans
    _plan(f, "V", t, "change")
    view = f.student_view()
    assert not view["records"]["reveals"]                     # the information wall: not before the confirmation
    f.act("confirm", {})
    r = f.rec["reveals"][-1]
    assert r["instance"] == "V" and abs(r["value"]) < 0.05 and r["t"] == t
    assert f.rec["verdicts"][-1]["verdict"] == "matches" and f.phase == "conclude"
    assert f.student_view()["records"]["reveals"][0]["text"].endswith("A")
    assert abilities.RULES["matched_comparison"](f)[0] == 1


def test_exp3_an_open_ending_with_the_missing_reading_goes_to_the_teacher():
    f, c = _start("EXP-3")
    tf = _exp3_to_test(f, c)
    f.act("capture", {"t": tf + 0.2})
    f.act("end_open", {"missing": "חסרה מדידת זרם עצמאית במוליך V לפני העצירה"})
    assert f.rec["ended"] == "open" and ft.card(f, 1)["finished"]


def test_exp3_the_teacher_card_waits_for_the_event():
    f, c = _start("EXP-3")
    al = [a for a in ft.card(f, 1)["alerts"] if a["kind"] == "trigger"]
    assert al and al[0]["event"] == "EV-PHASE-LOSS"
    f.engine.trigger("EV-PHASE-LOSS")
    assert not [a for a in ft.card(f, 1)["alerts"] if a["kind"] == "trigger"]


def _exp4_to_hypotheses():
    f, c = _start("EXP-4", ("line_current", "drive_state"))
    c.t += 8
    f.act("capture", {"t": f.engine.now()})
    assert f.phase == "hypothesize"
    return f, c


def test_exp4_naming_a_sensor_fault_without_an_independent_reading_gets_a_question():
    f, c = _exp4_to_hypotheses()
    f.act("hypotheses", {"items": [{"text": "החיישן התקלקל", "expect": "המודד יראה זרם רגיל"},
                                   {"text": "הזרם באמת עלה", "expect": "גם המודד יראה עלייה"}], "leading": 0})
    said = [e for e in f.rec["log"] if e["type"] == "mentor.said" and e.get("trigger") == "claims_name"]
    assert said and f.rec["mentor"]["text"].startswith(said[0]["text"]) and f.phase == "test"   # a question, not a stop
    g, d = _exp4_to_hypotheses()
    g.act("hypotheses", {"items": [{"text": "הזרם באמת עלה", "expect": "גם המודד יראה עלייה"},
                                   {"text": "החיישן התקלקל", "expect": "המודד יראה זרם רגיל"}], "leading": 0})
    assert not [e for e in g.rec["log"] if e.get("trigger") == "claims_name"]


def test_exp4_two_paths_on_the_same_record_get_different_feedback():
    out = {}
    for expect in ("baseline", "change"):
        f, c = _exp4_to_hypotheses()
        f.act("hypotheses", HYPS)
        _plan(f, "V", f.rec["snapshots"][-1]["t"], expect, half=0.1)
        f.act("confirm", {})
        out[expect] = (f.rec["verdicts"][-1]["verdict"], f.rec["mentor"]["text"], f.student_view()["actions"]["loops"])
    assert out["baseline"][0] == "matches" and out["change"][0] == "not_yet"
    assert out["baseline"][1] != out["change"][1] and "test" in out["change"][2]


def test_exp4_recheck_at_another_moment_then_a_qualified_conclusion():
    f, c = _exp4_to_hypotheses()
    f.act("hypotheses", HYPS)
    t = f.rec["snapshots"][-1]["t"]
    _plan(f, "V", t, "baseline", half=0.1)
    f.act("confirm", {})
    assert f.phase == "verify"                               # one moment is not enough: a recheck is needed
    with pytest.raises(FlowError):
        f.act("recheck", {"t": t, "text": "שוב קרוב לבסיס"})
    c.t += 5
    f.act("capture", {"t": f.engine.now()})
    with pytest.raises(FlowError):                           # a prediction first
        f.act("recheck", {"t": f.rec["snapshots"][-1]["t"]})
    f.act("recheck", {"t": f.rec["snapshots"][-1]["t"], "text": "אם הפער נמשך, המודד יישאר קרוב לבסיס"})
    assert f.reveal_times() == 2 and f.phase == "conclude"
    text = "קריאת הזרם של V בעמדה עלתה מ־0.73 אמפר ל־1.33 אמפר, והמודד העצמאי מדד 0.73 אמפר בשני רגעים"
    with pytest.raises(FlowError) as e:                      # a conclusion wider than the data: one question
        f.act("conclude", {"text": text + ", ולכן הוכחנו בוודאות באיזה רכיב התקלה", "rows": ["baseline", "change", "reveal"]})
    assert e.value.trigger == "overclaim"
    f.act("conclude", {"text": text + ". מהשוואה זו עוד אי אפשר לקבוע איפה נוצר הפער", "rows": ["baseline", "change", "reveal"]})
    f.act("transfer", {"text": "הייתי בודק במקור עצמאי באותו ערוץ ובאותו רגע אם הזרם עלה באמת"})
    assert f.rec["ended"] == "done"
    assert [a["score"] for a in abilities.suggest(f)] == [2, 2, 2, 2]


def test_both_exercises_are_solvable_and_discriminate():
    for xid in ("EXP-3", "EXP-4"):
        ex = exercises()[xid]
        assert solve(ex)["ended"] == "done"
        assert solve(ex, wrong=True)["verdict"] != "matches"


def test_no_student_text_of_the_fault_exercises_leaks_the_cause():
    for xid in ("EXP-3", "EXP-4"):
        f, c = _start(xid)
        cause = exercises()[xid]["key"]["cause"]
        leaks = brains.knowledge()["hypotheses"][cause]["leak_terms"]
        texts = [f.ex["title"], f.ex["texts"]["task"]] + [f._fill(f.phase_cfg(p).get("prompt", "")) for p in f.active_phases()] + \
                [t["text"] for t in f.archetype["triggers"].values()] + list(f.archetype["hints"])
        assert not [w for w in leaks for t in texts if w in t], xid


def test_through_the_api_and_after_a_restart():
    t = TestClient(appmod.app)
    live = t.post("/api/teacher/lessons", json={"exercise_id": "EXP-3", "setup_ack": True, "safety_briefing": False}).json()
    g = TestClient(appmod.app)
    fid = g.post("/api/join", json={"code": live["lesson"]["code"], "label": "קבוצה ל"}).json()["id"]
    v = g.get(f"/api/flows/{fid}").json()
    assert v["exercise"]["dt"] == 0.1 and v["capture"] is None
    f = appmod.FLOWS[fid]
    doc = f.to_doc()
    again = FlowSession.from_doc(doc, {}, clock=f.clock)
    assert again.rec == f.rec and again.engine.source.dt == 0.1
    r = g.post(f"/api/flows/{fid}/recheck", json={"t": 1})       # a step of another phase: refused with reasons
    assert r.status_code == 409 and r.json()["detail"]["reasons"]
    appmod.FLOWS.pop(fid, None)


def test_the_library_and_the_prep_page_of_the_fault_exercises():
    t = TestClient(appmod.app)
    lib = {x["id"]: x for x in t.get("/api/teacher/exercises").json()}
    for xid, title in (("EXP-3", "תקלה בעמדה"), ("EXP-4", "תקלת מדידה")):
        assert lib[xid]["kind"] == "inquiry" and lib[xid]["archetype_title"] == title
        p = t.get(f"/api/teacher/prep/{xid}").json()
        assert len(p["abilities"]) == 4
        assert all("{" not in x["prompt"] for x in p["phases"])
    assert t.get("/api/teacher/prep/EXP-3").json()["events"][0]["when"] == "כשהמורה מפעיל/ה"
