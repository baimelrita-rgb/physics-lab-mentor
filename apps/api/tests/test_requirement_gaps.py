"""Requirements that worked but had no test (docs/25): REQ-H-03, V-02, G-02, G-05, M-07, R-07."""
import copy

import pytest
from fastapi.testclient import TestClient

from lab import app as appmod, tests_plan
from lab.flow import FlowError, FlowSession, teacher as ft
from tests.test_flow import HYPS, PLAN, RECS, _flow, _to_hypotheses, _verify


def _confirmed(plan=PLAN):
    f, c = _flow()
    _to_hypotheses(f, c)
    f.act("hypotheses", HYPS)
    f.act("plan", plan)
    f.act("confirm", {})
    return f, c


def test_h03_the_first_hypotheses_and_every_correction_are_kept():
    f, c = _confirmed({**PLAN, "prediction": {"role": "line_current", "expect": "change", "half_width": 0.05}})
    _verify(f, c)
    assert f.rec["verdicts"][-1]["verdict"] == "not_yet"
    f.act("loop", {"to": "hypothesize"})
    f.act("hypotheses", {"items": [{"text": "העומס עלה", "expect": "דרגת העומס ביומן השתנתה"},
                                   {"text": "הרשת השתנתה", "expect": "מתח הרשת השתנה"}], "leading": 0})
    assert len(f.rec["hypotheses"]) == 2 and f.rec["hypotheses"][0]["items"][1]["text"] == "התדר ירד"   # the first is kept
    marks = [x["mark"] for x in ft.timeline(f) if x["type"] == "hypotheses.saved"]
    assert marks == [None, "correction"]


def test_v02_a_test_whose_conditions_did_not_hold_is_invalid():
    f, c = _confirmed()
    plan = f.rec["plans"][-1]
    hold = next(i for i in plan["card"] if i["kind"] in ("range", "equals"))
    _verify(f, c)
    w = copy.deepcopy(f.rec["windows"][-1])
    w["channels"][hold["channel"]]["mean"] = (hold["hi"] + 10) if hold["kind"] == "range" else "L2"
    v = tests_plan.verdict(f, plan, w)
    assert v["verdict"] == "invalid" and v["text"].startswith("תנאי הבדיקה לא התקיימו")
    del w["channels"][hold["channel"]]                         # a channel of the conditions is missing
    v = tests_plan.verdict(f, plan, w)
    assert v["verdict"] == "invalid" and v["text"].startswith("הבדיקה לא תקפה עדיין: חסר")
    w = copy.deepcopy(f.rec["windows"][-1]); w["stable"] = False; w["reasons"] = ["הערכים עוד משתנים"]
    assert tests_plan.verdict(f, plan, w)["text"] == "הבדיקה לא תקפה עדיין: הערכים עוד משתנים"


def test_g02_fixed_triggers_single_signal_and_result():
    f, c = _flow()
    f.act("task", {"signals": ["line_current"], "reason": "נסתכל על הזרם"})
    assert f.rec["mentor"]["trigger"] == "single_signal_reason"
    f, c = _confirmed()
    _verify(f, c)
    assert any(e["type"] == "mentor.said" and e.get("trigger") == "result_arrived" for e in f.rec["log"])


def test_g05_missing_information_names_the_measurement():
    f, c = _flow()
    f.act("task", {"signals": ["line_current"], "reason": "נסתכל על הזרם"})
    assert "תדר בפועל" in f.rec["mentor"]["text"] or "מהירות" in f.rec["mentor"]["text"]   # names the missing signals
    f, c = _confirmed()
    plan = f.rec["plans"][-1]
    hold = next(i for i in plan["card"] if i["kind"] in ("range", "equals"))
    _verify(f, c)
    w = copy.deepcopy(f.rec["windows"][-1]); del w["channels"][hold["channel"]]
    name = tests_plan.measure.channel_meta(f.station, hold["channel"])["name"]
    assert name in tests_plan.verdict(f, plan, w)["text"]
    with pytest.raises(FlowError) as e:
        f.act("end_open", {"missing": ""})
    assert e.value.trigger == "missing_info" and "איזו מדידה" in e.value.reasons[0]


def test_m07_a_saved_row_keeps_source_and_value_kind():
    f = FlowSession("EXP-3", recordings=RECS)
    from lab import measure
    pts = [type("P", (), {"t": 1.0, "values": {"i_u_rms_a": 0.7, "f_set_hz": 35.0}, "quality": {}, "age": {}})()]
    snap = measure.snapshot(f.station, pts, ["i_u_rms_a", "f_set_hz"], 1.0)
    assert snap.values["i_u_rms_a"]["source"] == "station" and snap.values["i_u_rms_a"]["value_kind"] == "rms"
    assert snap.values["f_set_hz"]["source"] == "command"


def test_r07_every_exercise_is_ready_before_the_lesson():
    from lab.flow import exercises
    t = TestClient(appmod.app)
    for xid in exercises():
        r = t.get(f"/api/teacher/prep/{xid}").json()["ready"]
        assert len(r) == 5 and all(x["ok"] for x in r), (xid, r)
