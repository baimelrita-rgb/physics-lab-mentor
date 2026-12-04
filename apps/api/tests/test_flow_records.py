"""docs/23, stage 9 (package d, part 2): data quality on the skeleton. EX-02 (an empty current channel, EXP-R02)
and EX-03 (a speed reading that stays put while the frequency rises, EXP-R03), in the archetype of a
measurement fault. The independent check is the data record of a channel at a saved moment (brain 2,
`records`): measured at that moment, missing, or measured earlier. A category is predicted before the record
shows, and the record is checked again at another moment.
"""
import copy

import pytest

from lab import abilities, brains, content, contracts
from lab.flow import FlowError, FlowSession, exercises
from lab.flow import teacher as ft
from lab.flow.student_sim import solve
from lab.ingest import load_all

REC = load_all(content.DATA)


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


def _to_test(xid, signals, at, hyps):
    c = Clock()
    f = FlowSession(xid, clock=c, recordings=REC)
    f.act("task", {"signals": signals, "reason": "נשווה את הקריאות לאורך ההרצה"})
    _window(f, c)
    f.act("predict", {"text": "נחפש שינוי באחד הערוצים"})
    assert f.phase == "change"
    c.t += at - f.engine.now()
    f.act("capture", {"t": at})
    assert f.phase == "hypothesize"
    f.act("hypotheses", {"items": hyps, "leading": 0})
    assert f.phase == "test"
    return f, c


def R02():
    return _to_test("EXP-R02", ["line_current", "shaft_speed"], 14,
                    [{"text": "חסרים נתונים בערוץ V", "expect": "הרשומה תראה שלא נמדד ערך"},
                     {"text": "לא עבר זרם במוליך V", "expect": "הזרם במוליכים האחרים ישתנה"}])


def PLAN(channel="i_v_rms_a", t=14, expect="missing"):
    return {"action": "reveal_source:data_record", "channel": channel, "t": t,
            "prediction": {"expect": expect, "text": "אם רק המדידה לא הגיעה"}, "change_mind": "אם הרשומה תראה ערך שנמדד"}


def test_an_empty_reading_is_a_change_and_the_record_needs_a_prediction_first():
    f, c = R02()
    assert f.rec["snapshots"][-1]["values"]["i_v_rms_a"]["value"] is None
    with pytest.raises(FlowError) as e:                      # a channel the group did not choose
        f.act("plan", PLAN(channel="torque_nm"))
    assert e.value.trigger == "mismatch_pair"
    with pytest.raises(FlowError):                           # a moment that was not saved
        f.act("plan", PLAN(t=30))
    with pytest.raises(FlowError) as e:                      # no category: no reveal
        f.act("plan", PLAN(expect="zero"))
    assert e.value.trigger == "test_without_prediction"
    f.act("plan", PLAN())
    card = " ".join(i["text"] for i in f.rec["plans"][-1]["card"])
    assert "רשומת הנתונים" in card and "אין ערך" in card and "התחזית שלכם: אין ערך ברשומה" in card


def test_the_record_then_a_recheck_at_another_moment():
    f, c = R02()
    f.act("plan", PLAN())
    f.act("confirm", {})
    v = f.rec["verdicts"][-1]
    assert v["verdict"] == "matches" and "אין ערך ברשומה" in v["checks"][1]["text"]
    assert f.rec["mentor"]["text"].startswith("מה אומרת הרשומה")            # the exercise's words for the trigger
    assert f.phase == "verify"
    assert [n["text"] for n in f.needs() if not n["ok"]] == ["בדיקה חוזרת ברשומה, ברגע אחר"]
    c.t += 3
    t = f.engine.now()
    f.act("capture", {"t": t})
    with pytest.raises(FlowError) as e:                      # the recheck asks for a category too
        f.act("recheck", {"t": t, "text": "גם כאן"})
    assert e.value.trigger == "test_without_prediction"
    f.act("recheck", {"t": t, "expect": "missing", "text": "הערוץ עדיין ריק"})
    assert f.reveal_times() == 2 and f.phase == "conclude"
    view = f.student_view()
    rows = view["records"]["reveals"]
    assert rows[0]["record"] and rows[0]["station_text"] == "אין ערך" and rows[1]["recheck"]
    texts = [e["text"] for e in ft.detail(f)["timeline"]]
    assert any(x.startswith("רשומת הנתונים של זרם קו V") and "תחזית: אין ערך ברשומה" in x for x in texts)
    f.act("conclude", {"text": "בערוץ V לא נרשם ערך, והזרם ב־U וב־W נשאר 0.73 A כמו בבסיס", "rows": ["baseline", "change", "reveal"]})
    s = {a["id"]: a["score"] for a in abilities.suggest(f)}
    assert s["independent_check"] == 2 and s["recheck_other_time"] == 2


def test_a_wrong_category_is_a_finding_and_a_restart_keeps_the_record():
    f, c = R02()
    f.act("plan", PLAN(expect="ok"))
    f.act("confirm", {})
    assert f.rec["verdicts"][-1]["verdict"] == "not_yet" and "הרשומה" in f.rec["mentor"]["text"]
    again = FlowSession.from_doc(f.to_doc(), REC, clock=c)
    assert again.rec == f.rec and again.student_view()["records"]["reveals"][0]["text"] == "אין ערך ברשומה"


def test_ex03_the_record_tells_how_old_the_speed_reading_was():
    f, c = _to_test("EXP-R03", ["output_frequency", "shaft_speed"], 15,
                    [{"text": "הקריאה של המהירות ישנה", "expect": "הרשומה תראה שנמדדה קודם"},
                     {"text": "העומס עצר את המנוע", "expect": "המומנט יעלה"}])
    f.act("plan", PLAN(channel="speed_rpm", t=15, expect="stale"))
    card = " ".join(i["text"] for i in f.rec["plans"][-1]["card"])
    assert "717 rpm" in card and "לפני הרגע הזה" not in card            # the age shows only after the confirmation
    f.act("confirm", {})
    v = f.rec["verdicts"][-1]
    assert v["verdict"] == "matches" and "6 s" in v["checks"][1]["text"]
    rows = f.student_view()["records"]["reveals"]
    assert rows[0]["text"].startswith("נמדד קודם") and rows[0]["station_text"] == "717 rpm"


@pytest.mark.parametrize("xid", ["EXP-R02", "EXP-R03"])
def test_the_exercises_are_valid_solvable_and_discriminate(xid):
    assert not [p for p in contracts.check_content() if xid in p or "ST-MOT-VFD" in p]
    ex = exercises()[xid]
    r = solve(ex, recordings=REC)
    assert r["ended"] == "done" and r["verdict"] == "matches"
    assert solve(ex, recordings=REC, wrong=True)["verdict"] != "matches"


def test_no_student_text_leaks_the_answer():
    kn = brains.knowledge()["hypotheses"]
    for xid, code in (("EXP-R02", "H-MISSING"), ("EXP-R03", "H-STALE")):
        f = FlowSession(xid, clock=Clock(), recordings=REC)
        texts = [f.ex["title"], f.ex["texts"]["task"], *f.hints] + [f._fill(f.phase_cfg(p).get("prompt", "")) for p in f.active_phases()] + \
                [t.get("label", "") for t in f.student_view()["actions"]["tests"]] + \
                [c["name"] for t in f.student_view()["actions"]["tests"] for c in t.get("categories", [])]
        for leak in kn[code]["leak_terms"]:
            assert not [t for t in texts if leak in t], (xid, leak)


def test_the_exercise_words_replace_the_archetype_words():
    f = FlowSession("EXP-R02", clock=Clock(), recordings=REC)
    assert f.phase_cfg("test")["title"] == "רשומת הנתונים" and "רשומת הנתונים" in f.phase_cfg("test")["prompt"]
    assert f.phase_cfg("test")["steps"] == f.archetype["phases"]["test"]["steps"]     # only words change
    assert f.hints[0] != f.archetype["hints"][0] and "מכשיר" not in " ".join(f.hints)
    assert "{state}" not in f._fill(f.phase_cfg("change")["prompt"])
    assert ft.phase_titles("EXP-R02")[4] == "רשומת הנתונים"


def test_the_contracts_check_the_record_and_the_overrides():
    loaded = {k: contracts._load_dir(k) for k in contracts.DIRS}
    path, ex = loaded["exercise"]["EXP-R02"]
    ex = copy.deepcopy(ex)
    ex["actions"]["allow"] = ["reveal_source:log_book"]
    ex["phases"]["test"]["steps"] = []
    ex["triggers"]["no_such_trigger"] = {"text": "x"}
    loaded["exercise"]["EXP-R02"] = (path, ex)
    spath, st = loaded["station"]["ST-MOT-VFD"]
    st = copy.deepcopy(st)
    del st["records"]["data_record"]["categories"]["stale"]
    loaded["station"]["ST-MOT-VFD"] = (spath, st)
    probs = contracts.check_docs(loaded)
    assert any("no_such_trigger" in p for p in probs)
    assert any("log_book" in p for p in probs) and any("EXP-R02" in p and "steps" in p for p in probs)
    assert any("ST-MOT-VFD" in p and "stale" in p for p in probs)
