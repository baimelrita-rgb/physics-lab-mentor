"""docs/23, stage 9: the teacher's additional test scenario (requirement document 1: "the teacher can open an
additional test scenario or end with 'the cause was not verified yet'"; docs/21 section 11, REQ-R-03).

The scenarios are data in the exercise (`extra_scenarios`): a change of controls (a simulation), or a recorded
continuation only the teacher can open (a recording). The group goes back to planning a test, and the run
clock runs so it sees the new conditions; what it recorded so far stays.
"""
import copy

import pytest

from lab import brains, content, contracts, tests_plan
from lab.flow import FlowError, FlowSession, exercises
from lab.flow import teacher as ft
from lab.ingest import load_all

REC = load_all(content.DATA)


class Clock:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t


def _window(f, c, limit=80):
    n = len(f.rec["windows"])
    for _ in range(limit):
        c.t += 1
        now = f.engine.now()
        try:
            f.act("capture", {"t0": now - 5, "t1": now})
        except FlowError:
            continue
        if len(f.rec["windows"]) > n:
            return f.rec["windows"][-1]
    raise AssertionError("no stable window")


def _to_test(xid, signals):
    c = Clock()
    f = FlowSession(xid, clock=c, recordings=REC)
    f.act("task", {"signals": signals, "reason": "נשווה את הגדלים לאורך ההרצה"})
    _window(f, c)
    f.act("predict", {"text": "משהו ישתנה"})
    _window(f, c)
    f.act("hypotheses", {"items": [{"text": "העומס עלה", "expect": "המומנט יעלה"}, {"text": "התדר ירד", "expect": "התדר ירד"}], "leading": 0})
    assert f.phase == "test"
    return f, c


def _not_yet(f, c, plan):
    f.act("plan", plan)
    f.act("confirm", {})
    _window(f, c)
    assert f.phase == "verify" and f.rec["verdicts"][-1]["verdict"] != "matches"


def test_a_simulation_scenario_changes_a_control_and_the_group_tests_again():
    f, c = _to_test("EXP-1", ["output_frequency", "line_current", "load_command"])
    sc = {s["id"]: s for s in ft.scenarios(f)}
    assert sc["X-FREQ-45"]["can"] and "45" in sc["X-FREQ-45"]["title"]
    # a test that does not undo the cause: not a match, the group turns to the teacher
    _not_yet(f, c, {"action": "set_control:frequency", "value": 35, "hold": ["load_command"],
                    "prediction": {"role": "line_current", "expect": "baseline", "half_width": 0.03}, "change_mind": "אם הזרם לא יחזור"})
    ft.act(f, "scenario", {"scenario": "X-FREQ-45"}, by="rita")
    assert f.phase == "test" and not f.engine.holding                 # the group watches the new conditions
    assert f.rec["mentor"]["label"] == "תרחיש בדיקה נוסף" and "נפתח תרחיש בדיקה נוסף" in f.rec["mentor"]["text"]
    assert f.rec["extra"][0]["id"] == "X-FREQ-45"
    c.t += 15
    assert abs(f.engine.samples()[-1].values["f_drive_hz"] - 45) < 0.5
    assert {s["id"]: s for s in ft.scenarios(f)}["X-FREQ-45"]["why"] == "התרחיש כבר נפתח"
    with pytest.raises(FlowError):
        ft.act(f, "scenario", {"scenario": "X-FREQ-45"})
    # the new test: return the load, at the new frequency
    f.act("plan", {"action": "set_control:load", "value": "L1", "hold": ["output_frequency"],
                   "prediction": {"role": "line_current", "expect": "baseline", "half_width": 0.03}, "change_mind": "אם הזרם לא יחזור"})
    f.act("confirm", {})
    _window(f, c)
    assert f.phase in ("verify", "conclude")
    texts = [e["text"] for e in ft.detail(f)["timeline"]]
    assert any("תרחיש בדיקה נוסף: אותה בדיקה בתדר 45 הרץ" in t for t in texts)


def test_a_recorded_continuation_only_the_teacher_opens():
    f, c = _to_test("EXP-R01", ["output_frequency", "shaft_speed", "shaft_torque"])
    acts = {a["ref"]: a for a in tests_plan.actions_for(f.ex, f.station)}
    assert acts["set_control:load"]["values"] == ["L1"]               # the tablet does not offer it
    _not_yet(f, c, {"action": "set_control:frequency", "value": "50", "hold": ["shaft_torque"],
                    "prediction": {"role": "shaft_speed", "expect": "baseline", "half_width": 8}, "change_mind": "אם המהירות לא תחזור"})
    t0 = f.engine.now()
    ft.act(f, "scenario", {"scenario": "X-SECOND-RUN"})
    assert "הקלטה נוספת" in f.rec["mentor"]["text"]
    c.t += 25
    speeds = [p.values["speed_rpm"] for p in f.engine.samples(t0)]
    assert max(speeds) > 1460 and min(speeds) < 1430                 # N03_LOAD_STEP: steady, then the step
    # the restart replays the recorded continuation
    again = FlowSession.from_doc(f.to_doc(), REC, clock=c)
    assert [p.values["speed_rpm"] for p in again.engine.samples()] == [p.values["speed_rpm"] for p in f.engine.samples()]
    assert again.engine.events("student")[-1]["text"] == "הרצה מוקלטת נוספת"


def test_when_a_scenario_can_open_and_a_conclusion_before_it_is_not_the_last_word():
    f, c = _to_test("EXP-1", ["output_frequency", "line_current", "load_command"])
    g = FlowSession("EXP-1", clock=Clock(), recordings=REC)
    assert not ft.scenarios(g)[0]["can"]                              # before the hypotheses: not yet
    with pytest.raises(FlowError):
        ft.act(g, "scenario", {"scenario": "X-FREQ-45"})
    with pytest.raises(FlowError):
        ft.act(f, "scenario", {"scenario": "NO-SUCH"})
    f.act("plan", {"action": "set_control:load", "value": "L1", "hold": ["output_frequency"],
                   "prediction": {"role": "line_current", "expect": "baseline", "half_width": 0.03}, "change_mind": "אם הזרם לא יחזור"})
    f.act("confirm", {})
    _window(f, c)
    assert f.phase == "conclude"
    f.act("conclude", {"text": "בתדר 35 הרץ הזרם עלה ל־0.94 A כשהעומס עלה, וחזר ל־0.73 A כשהעומס חזר", "rows": ["baseline", "change", "verify"]})
    assert f.rec["conclusion"]["ok"]
    ft.act(f, "scenario", {"scenario": "X-FREQ-45"})
    assert f.phase == "test" and f.rec["conclusion"] is None
    assert any(e["type"] == "conclusion" for e in f.rec["log"])      # the earlier conclusion stays in the log


def test_the_scenarios_are_in_the_data_and_checked():
    for xid in ("EXP-1", "EXP-R01"):
        assert not [p for p in contracts.check_content() if xid in p]
        assert exercises()[xid]["extra_scenarios"]
    loaded = {k: contracts._load_dir(k) for k in contracts.DIRS}
    path, ex = loaded["exercise"]["EXP-1"]
    ex = copy.deepcopy(ex)
    ex["extra_scenarios"] = {"A": {"title": "x", "set": {"speed": 3}}, "B": {"title": "y", "branch": {"run": "N02_50HZ"}},
                             "C": {"title": "z"}}
    loaded["exercise"]["EXP-1"] = (path, ex)
    path, rx = loaded["exercise"]["EXP-R01"]
    rx = copy.deepcopy(rx)
    rx["extra_scenarios"] = {"D": {"title": "w", "set": {"load": "L2"}}}
    loaded["exercise"]["EXP-R01"] = (path, rx)
    probs = contracts.check_docs(loaded)
    assert any("scenario A" in p and "speed" in p for p in probs)
    assert any("scenario B" in p and "recorded branch" in p for p in probs)
    assert any("scenario C" in p for p in probs)
    assert any("scenario D" in p and "no recorded branch" in p for p in probs)


def test_no_student_text_of_a_scenario_leaks_the_answer():
    kn = brains.knowledge()["hypotheses"]
    for xid, ex in exercises().items():
        leaks = (kn.get((ex.get("key") or {}).get("cause", "")) or {}).get("leak_terms", [])
        for sc in (ex.get("extra_scenarios") or {}).values():
            for text in (sc.get("student_text", ""), sc.get("log", ""), ft.SCENARIO_SAYS):
                assert not [w for w in leaks if w in text], (xid, text)
