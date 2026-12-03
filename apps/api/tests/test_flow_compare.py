"""docs/23, stage 9 (package c, part 2): comparison with a reference (A-REFERENCE, EXP-5) and comparison of two
runs (A-COMPARE-RUNS, EXP-6).

A reference comparison takes a saved row, a quantity of it and the entry of the reference document (the
motor's nameplate) that describes THE SAME quantity in the same unit; the category (below, near, above) is
predicted before the value shows, and two different quantities are compared. Two runs are compared side by
side: a stable window in each, the conditions that must stay equal checked, and a direction predicted for each
quantity before run B starts.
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


def _window(f, c, limit=60):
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


# ---------------------------------------------------------------- A-REFERENCE
def _ref_start():
    c = Clock()
    f = FlowSession("EXP-5", clock=c)
    f.act("task", {"signals": ["shaft_torque", "shaft_speed", "line_current"], "reason": "נשווה את המומנט והמהירות ללוחית"})
    _window(f, c)
    f.act("predict", {"text": "המומנט יעלה"})
    assert f.phase == "change"
    _window(f, c)
    assert f.phase == "test"
    return f, c


def REF(role="shaft_torque", entry="rated_torque", expect="below", row="change"):
    return {"action": "reveal_source:nameplate", "row": row, "role": role, "entry": entry,
            "prediction": {"expect": expect, "text": "לפי המדידה"}, "change_mind": "אם היחס ייצא אחר"}


def test_a_reference_must_describe_the_same_quantity_in_the_same_unit():
    f, c = _ref_start()
    for bad in (REF(entry="rated_speed"), REF(entry="rated_power")):
        with pytest.raises(FlowError) as e:
            f.act("plan", bad)
        assert e.value.trigger == "wrong_reference"
    refused = [x["reasons"][0] for x in f.rec["log"] if x["type"] == "plan.refused"]
    assert "rpm" in refused[0] and "N·m" in refused[0] and "ההספק המכני" in refused[1]
    with pytest.raises(FlowError) as e:              # no category predicted: no reveal
        f.act("plan", {**REF(), "prediction": {"text": "x"}})
    assert e.value.trigger == "test_without_prediction"
    with pytest.raises(FlowError):                   # a row that was not saved
        f.act("plan", REF(row="verify"))
    f.act("plan", REF())
    card = " ".join(i["text"] for i in f.rec["plans"][-1]["card"])
    assert "2.58" not in card and "ייחשף" in card       # the rated value shows only after the confirmation


def test_two_quantities_are_compared_and_a_wrong_category_is_a_finding():
    f, c = _ref_start()
    f.act("plan", REF(expect="above"))
    f.act("confirm", {})
    v = f.rec["verdicts"][-1]
    assert v["verdict"] == "not_yet" and v["category"] == "below" and 0.55 < v["ratio"] < 0.65
    assert f.phase == "test" and "גודל נוסף" in f.rec["mentor"]["text"]
    assert f.needs()[0]["ok"] and not f.needs()[1]["ok"]
    f.act("plan", REF(role="shaft_speed", entry="rated_speed", expect="near"))
    f.act("confirm", {})
    assert f.rec["verdicts"][-1]["verdict"] == "matches" and f.phase == "conclude"
    rows = f.student_view()["records"]["references"]
    assert [r["percent"] for r in rows][0] == 60 and rows[1]["category"] == "קרוב לערך הנקוב" and rows[0]["matches"] is False
    f.act("conclude", {"text": "המומנט אחרי השינוי היה 1.55 N·m מול 2.58 N·m על הלוחית, כ־60 אחוזים מהנקוב",
                       "rows": ["change", "reference"]})
    s = {a["id"]: a["score"] for a in abilities.suggest(f)}
    assert s["reference_choice"] == 2 and s["reference_conclusion"] == 2 and s["prediction_first"] == 2


def test_a_corrected_reference_choice_scores_one():
    f, c = _ref_start()
    with pytest.raises(FlowError):
        f.act("plan", REF(entry="rated_frequency"))
    f.act("plan", REF())
    f.act("confirm", {})
    assert {a["id"]: a["score"] for a in abilities.suggest(f)}["reference_choice"] == 1


# ---------------------------------------------------------------- A-COMPARE-RUNS
def _runs_start():
    c = Clock()
    f = FlowSession("EXP-6", clock=c)
    f.act("task", {"signals": ["shaft_speed", "output_frequency", "shaft_torque", "line_current", "load_command"],
                   "reason": "נשווה את אותם גדלים בשתי ההרצות"})
    _window(f, c)
    f.act("predict", {"text": "משהו ישתנה בהרצה ב׳"})
    assert f.phase == "test"
    return f, c


RUNS = {"action": "compare_runs:B", "change_mind": "אם גודל ישתנה בכיוון אחר",
        "prediction": {"directions": {"shaft_speed": "up", "shaft_torque": "same", "line_current": "same"}, "text": "המהירות תעלה"}}


def test_run_b_needs_directions_first_and_its_setting_comes_from_the_exercise():
    f, c = _runs_start()
    with pytest.raises(FlowError) as e:
        f.act("plan", {**RUNS, "prediction": {"directions": {"shaft_speed": "up"}}})
    assert e.value.trigger == "test_without_prediction"
    with pytest.raises(FlowError):                       # a level is not a direction
        f.act("plan", {**RUNS, "prediction": {"directions": {"shaft_speed": "up", "load_command": "up"}}})
    f.act("plan", RUNS)
    card = [i["text"] for i in f.rec["plans"][-1]["card"]]
    assert "50" not in " ".join(card) and any("הרצה א׳" in t for t in card)   # the group is not told the new value
    f.act("confirm", {})
    assert f.phase == "verify" and f.engine.source.model.controls["frequency"] == 50
    assert f.student_view()["events"][-1]["text"] == "הרצה ב׳ התחילה"
    with pytest.raises(FlowError) as e:                  # a window that starts before run B
        f.act("capture", {"t0": f.engine.now() - 5, "t1": f.engine.now()})
    assert any("לפני שהרצה ב׳ התחילה" in r for r in e.value.reasons)


def test_the_runs_are_compared_side_by_side():
    f, c = _runs_start()
    f.act("plan", RUNS)
    f.act("confirm", {})
    _window(f, c)
    v = f.rec["verdicts"][-1]
    assert v["verdict"] == "matches" and v["directions"]["shaft_speed"] == "up" and v["directions"]["line_current"] == "same"
    assert v["checks"][0]["condition"] and "L1 ← L1" in v["checks"][0]["text"]
    assert f.phase == "conclude"
    assert [r["label"] for r in f.student_view()["records"]["table"]] == ["הרצה א׳", "הרצה ב׳"]
    f.act("conclude", {"text": "המהירות עלתה מ 718 rpm ל 1468 rpm והזרם נשאר 0.73 A בשתי ההרצות", "rows": ["baseline", "run_b"]})
    s = {a["id"]: a["score"] for a in abilities.suggest(f)}
    assert s["parallel_comparison"] >= 1 and s["conclusion_with_units"] == 2


def test_a_wrong_direction_is_a_finding():
    f, c = _runs_start()
    f.act("plan", {**RUNS, "prediction": {"directions": {"shaft_speed": "up", "line_current": "up"}}})
    f.act("confirm", {})
    _window(f, c)
    assert f.rec["verdicts"][-1]["verdict"] == "not_yet" and f.phase == "conclude"
    assert "ממצא" in f.rec["mentor"]["text"]


# ---------------------------------------------------------------- both
@pytest.mark.parametrize("xid", ["EXP-5", "EXP-6"])
def test_the_exercises_are_valid_solvable_and_discriminate(xid):
    assert not [p for p in contracts.check_content() if xid in p or "A-REFERENCE" in p or "A-COMPARE" in p]
    ex = exercises()[xid]
    assert solve(ex)["ended"] == "done"
    assert solve(ex, wrong=True)["verdict"] != "matches"


def test_no_student_text_leaks_the_answer():
    for xid, leaks in (("EXP-5", ("60%", "מתחת לעומס", "1.55", "בתוך הערכים הנקובים")),
                       ("EXP-6", ("50 Hz", "התדר", "1,468", "המהירות עולה"))):
        f = FlowSession(xid, clock=Clock())
        texts = [f.ex["title"], f.ex["texts"]["task"]] + [f._fill(f.phase_cfg(p).get("prompt", "")) for p in f.active_phases()] + \
                [t["text"] for t in f.archetype["triggers"].values()] + list(f.archetype["hints"]) + \
                [t.get("text", "") for t in f.student_view()["actions"]["tests"]] + [r.get("text", "") for r in (f.ex.get("runs") or {}).values()]
        for leak in leaks:
            assert not [t for t in texts if leak in t], (xid, leak)


def test_through_the_api_the_timeline_and_after_a_restart():
    t = TestClient(appmod.app)
    for xid in ("EXP-5", "EXP-6"):
        live = t.post("/api/teacher/lessons", json={"exercise_id": xid, "setup_ack": True, "safety_briefing": False}).json()
        g = TestClient(appmod.app)
        fid = g.post("/api/join", json={"code": live["lesson"]["code"], "label": "קבוצה ה"}).json()["id"]
        v = g.get(f"/api/flows/{fid}").json()
        assert v["phase"] == "task" and (v["reference_names"] if xid == "EXP-5" else v["directions"])
        appmod.FLOWS.pop(fid, None)
    f, c = _runs_start()
    f.act("plan", RUNS)
    f.act("confirm", {})
    again = FlowSession.from_doc(f.to_doc(), {}, clock=c)
    again.engine.samples()
    assert again.rec == f.rec and again.engine.source.model.controls["frequency"] == 50
    _window(again, c)
    assert again.phase == "conclude"
    texts = [e["text"] for e in ft.detail(again)["timeline"]]
    assert any(x.startswith("תחזית להרצה ב׳") for x in texts) and "הכיוונים שנחזו אומתו" in texts
    r, c2 = _ref_start()
    r.act("plan", REF())
    r.act("confirm", {})
    assert any(x.startswith("השוואה ללוחית: מומנט 60%") for x in (e["text"] for e in ft.detail(r)["timeline"]))


def test_the_library_and_the_prep_page():
    t = TestClient(appmod.app)
    lib = {x["id"]: x for x in t.get("/api/teacher/exercises").json()}
    assert lib["EXP-5"]["archetype_title"] == "השוואה לערך הנקוב" and lib["EXP-6"]["archetype_title"] == "השוואה בין הרצות"
    for xid in ("EXP-5", "EXP-6"):
        p = t.get(f"/api/teacher/prep/{xid}").json()
        assert len(p["abilities"]) == 4 and all(a and "_" not in str(a) for a in p["abilities"])
    assert not [x for x in brains.problems() if "EXP-5" in x or "EXP-6" in x]
