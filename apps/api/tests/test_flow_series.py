"""docs/23, stage 9 (package c): the characterization archetype (A-CHARACTERIZE) and its first exercise,
EXP-1b, "the complementary experiment": shaft speed against frequency at a constant load.

The shape is predicted before the series; the series is one control with at least three values; each point is
a stable window after its value was set (the next value is set when a point is saved); the whole series is
judged against the predicted shape, and the conclusion states the relation as a rate of change.
"""
import pytest
from fastapi.testclient import TestClient

from lab import abilities, app as appmod, brains, contracts
from lab.flow import FlowError, FlowSession, exercises
from lab.flow import teacher as ft
from lab.flow.student_sim import solve


class Clock:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t


PLAN = {"action": "step_series:frequency", "values": [30, 40, 50], "hold": ["load_command"],
        "prediction": {"role": "shaft_speed", "text": "בכל נקודה נמדוד את מהירות הציר"},
        "change_mind": "אם הנקודות לא יסתדרו בקו ישר"}


def _start(shape="linear_up"):
    c = Clock()
    f = FlowSession("EXP-1b", clock=c)
    f.act("task", {"signals": ["frequency_command", "shaft_speed", "load_command"], "reason": "נשנה רק את התדר ונמדוד את המהירות"})
    c.t += 12
    f.act("capture", {"t0": f.engine.now() - 5, "t1": f.engine.now()})
    with pytest.raises(FlowError):                       # the shape is part of this prediction
        f.act("predict", {"text": "המהירות תעלה עם התדר"})
    f.act("predict", {"text": "המהירות תעלה עם התדר", "shape": shape})
    assert f.phase == "test"
    return f, c


def _point(f, c, limit=40):
    """Wait for a stable window after the current value, and save it."""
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


def test_a_series_plan_is_one_control_three_values_and_a_measured_quantity():
    f, c = _start()
    for bad, trig in (({**PLAN, "values": [30, 40]}, "two_variables"),
                      ({**PLAN, "values": [30, 40, 80]}, "two_variables"),                  # outside the control's range
                      ({**PLAN, "hold": ["frequency_command"]}, "two_variables"),
                      ({**PLAN, "prediction": {"role": "frequency_command"}}, "test_without_prediction"),
                      ({**PLAN, "change_mind": ""}, "test_without_prediction")):
        with pytest.raises(FlowError) as e:
            f.act("plan", bad)
        assert e.value.trigger == trig
    f.act("plan", PLAN)
    card = f.rec["plans"][-1]["card"]
    assert [i["kind"] for i in card] == ["series", "equals", "measure", "stable"] and "30, 40, 50" in card[0]["text"]
    assert f.student_view()["records"]["series"] is None          # nothing measured before the confirmation


def test_the_series_runs_point_by_point_and_matches_a_straight_rise():
    f, c = _start()
    f.act("plan", PLAN)
    f.act("confirm", {})
    assert f.phase == "verify" and f.engine.source.model.controls["frequency"] == 30
    t_set = f.rec["plans"][-1]["series"]["applied_t"]
    with pytest.raises(FlowError):                       # a window that starts before the value was set
        f.act("capture", {"t0": t_set - 3, "t1": t_set + 2})
    needs = f.needs()
    assert len(needs) == 3 and needs[0]["text"].endswith("עכשיו")
    w = _point(f, c)
    assert w["x"] == 30 and abs(w["channels"]["speed_rpm"]["mean"] - 868) < 6
    assert f.engine.source.model.controls["frequency"] == 40 and "נקודה 1 מתוך 3" in f.rec["mentor"]["text"]
    _point(f, c)
    _point(f, c)
    v = f.rec["verdicts"][-1]
    assert v["verdict"] == "matches" and v["shape"] == "linear_up" and f.phase == "conclude"
    sv = f.student_view()["records"]["series"]
    assert [p["x"] for p in sv["points"]] == [20, 30, 40, 50] and sv["done"] and abs(sv["fit"]["slope"] - 30) < 1
    labels = [r["label"] for r in f.student_view()["records"]["table"]]
    assert labels[-1] == "נקודה · 50"
    text = "מהירות הציר עלתה מ־568 סל״ד ב־20 Hz ל־1468 סל״ד ב־50 Hz, בערך 30 סל״ד לכל Hz, בקו ישר"
    f.act("conclude", {"text": text, "rows": ["baseline", "series"]})
    f.act("transfer", {"text": "נשאיר קבוע את כל השאר, נמדוד סדרה של נקודות ונשווה את השיפוע בגרף"})
    assert f.rec["ended"] == "done"
    got = {a["id"]: a["score"] for a in abilities.suggest(f)}
    assert got["shape_prediction"] == 2 and got["quantitative_conclusion"] == 2 and got["one_variable"] == 2
    tl = " ".join(x["text"] for x in ft.timeline(f))
    assert "הצורה אומתה" in tl and "הצעת סדרה" in tl


def test_another_shape_is_a_finding_not_a_dead_end():
    f, c = _start(shape="curve_up")
    f.act("plan", PLAN)
    f.act("confirm", {})
    for _ in range(3):
        _point(f, c)
    v = f.rec["verdicts"][-1]
    assert v["verdict"] == "not_yet" and v["shape"] == "linear_up" and f.phase == "conclude"
    assert "ממצא" in f.rec["mentor"]["text"]
    f.act("conclude", {"text": "מהירות הציר עלתה בכל נקודה, מ־568 סל״ד ל־1468 סל״ד, ולא התעקמה כמו שחשבנו", "rows": ["baseline", "series"]})
    got = {a["id"]: a for a in abilities.suggest(f)}
    assert got["shape_prediction"]["score"] == 1 and got["quantitative_conclusion"]["score"] == 1


def test_the_exercise_is_valid_solvable_and_discriminates():
    assert not [p for p in contracts.check_content() if "EXP-1b" in p or "A-CHARACTERIZE" in p or "SC-CHAR" in p]
    ex = exercises()["EXP-1b"]
    assert solve(ex)["ended"] == "done"
    assert solve(ex, wrong=True)["verdict"] != "matches"


def test_no_student_text_leaks_the_relation():
    f, c = _start()
    texts = [f.ex["title"], f.ex["texts"]["task"]] + [f._fill(f.phase_cfg(p).get("prompt", "")) for p in f.active_phases()] + \
            [t["text"] for t in f.archetype["triggers"].values()] + list(f.archetype["hints"])
    for leak in ("30 סל", "לכל הרץ", "בקו ישר עם התדר", "סינכרונית"):
        assert not [t for t in texts if leak in t]


def test_through_the_api_and_after_a_restart():
    t = TestClient(appmod.app)
    live = t.post("/api/teacher/lessons", json={"exercise_id": "EXP-1b", "setup_ack": True, "safety_briefing": False}).json()
    g = TestClient(appmod.app)
    fid = g.post("/api/join", json={"code": live["lesson"]["code"], "label": "קבוצה ס"}).json()["id"]
    assert g.get(f"/api/flows/{fid}").json()["phase"] == "task"
    r = g.post(f"/api/flows/{fid}/plan", json=PLAN)             # a step of another phase: refused with reasons
    assert r.status_code == 409 and r.json()["detail"]["reasons"]
    appmod.FLOWS.pop(fid, None)
    f, c = _start()
    f.act("plan", PLAN)
    f.act("confirm", {})
    _point(f, c)
    again = FlowSession.from_doc(f.to_doc(), {}, clock=c)
    again.engine.samples()
    assert again.rec == f.rec and again.engine.source.model.controls["frequency"] == 40
    _point(again, c)
    _point(again, c)
    assert again.phase == "conclude" and again.rec["verdicts"][-1]["verdict"] == "matches"


def test_the_library_and_the_prep_page():
    t = TestClient(appmod.app)
    lib = {x["id"]: x for x in t.get("/api/teacher/exercises").json()}
    assert lib["EXP-1b"]["kind"] == "inquiry" and lib["EXP-1b"]["archetype_title"] == "אפיון קשר"
    p = t.get("/api/teacher/prep/EXP-1b").json()
    assert len(p["abilities"]) == 4 and all("{" not in x["prompt"] for x in p["phases"])
    assert brains.problems() == [] or not [x for x in brains.problems() if "EXP-1b" in x]
