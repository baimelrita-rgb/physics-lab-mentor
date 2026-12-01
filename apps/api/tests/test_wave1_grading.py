"""Improvement plan wave 1 · a rubric teachers can trust (A4, L1, L2). The scenarios are the ones
the ten teachers hit: "חחח" got 8/8, a backwards prediction got 2, M-01 landed on the best group."""
import pytest

from lab import content, grading, teacher
from lab.session import GuardError

from test_stage1 import Clock, new, recs  # noqa: F401  (fixture)


def _run_ex01(recs, prediction, hypothesis, reason="התדר נשאר והמומנט עלה", hint_before_hyp=False, recheck=True):
    s, clock = new(recs)
    s.answer_theory(s.key["check_answer"]); s.advance()
    s.submit_prediction(prediction); s.advance()
    clock.t = 30; s.advance()
    if hint_before_hyp:
        s.request_hint() if hasattr(s, "request_hint") else s.teacher_hint()
    s.choose_hypothesis(hypothesis); s.advance()
    s.open_channel("f_drive_hz"); s.open_channel("torque_nm")
    ids = [s.add_reading("f_drive_hz", 5)["id"], s.add_reading("f_drive_hz", 20)["id"], s.add_reading("torque_nm", 20)["id"]]
    s.advance()
    fb = s.submit_reason(reason, ids)
    if fb["passed"] and recheck:
        clock.t = 60; s.add_reading("torque_nm", 30); s.advance(); s.submit_exit("כי העומס גדל וההחלקה גדלה")
    return s


def test_perfect_group_gets_full_marks_with_reasons(recs):
    s = _run_ex01(recs, {"speed_rpm": "down", "f_drive_hz": "same"}, "H-LOAD")
    d = grading.rubric_detail(s)
    assert [x["score"] for x in d] == [2, 2, 2, 2]
    assert all(x["why"] for x in d)


def test_backwards_prediction_and_wrong_hypothesis_score_zero_on_aspect_1(recs):
    s, clock = new(recs)
    s.answer_theory(s.key["check_answer"]); s.advance()
    s.submit_prediction({"speed_rpm": "up", "f_drive_hz": "up"}); s.advance()
    clock.t = 30; s.advance()
    s.choose_hypothesis("H-CMD"); s.advance()
    assert grading.rubric(s)[0] == 0


def test_right_hypothesis_after_a_hint_is_one(recs):
    s = _run_ex01(recs, {"speed_rpm": "down"}, "H-LOAD", hint_before_hyp=True)
    score, why = grading.rubric_detail(s)[0].values()
    assert score == 1 and "רמז" in why


def test_a_prediction_is_not_judged_right_or_wrong(recs):
    """Round 2, 3.3: the screen tells the group there is no wrong prediction, so the grade agrees."""
    s = _run_ex01(recs, {"speed_rpm": "up"}, "H-LOAD")
    assert grading.rubric(s)[0] == 2


@pytest.mark.parametrize("text", ["חחח", "לא יודעים חחח", "כן כן"])
def test_a_reason_must_be_words(recs, text):
    s, clock = new(recs)
    s.answer_theory(s.key["check_answer"]); s.advance()
    s.submit_prediction({"speed_rpm": "down"}); s.advance()
    clock.t = 30; s.advance(); s.choose_hypothesis("H-LOAD"); s.advance()
    s.open_channel("f_drive_hz")
    ids = [s.add_reading("f_drive_hz", t)["id"] for t in (5, 20)]
    s.advance()
    with pytest.raises(GuardError):
        s.submit_reason(text, ids)


def test_short_real_reason_passes():
    assert grading.is_reason("המומנט עלה") and not grading.is_reason("חחח")


def test_insufficient_with_haha_on_the_missing_channel_is_not_valid(recs):
    """Yossi's group: EX-02, "אין די ראיות", one missing V reading, reason "חחח" → was 8/8."""
    e = content.exercises()["exercises"]["EX-02"]
    s, clock = new(recs, "EX-02")
    s.answer_theory(s.key["check_answer"]); s.advance()
    s.submit_prediction({e["predict"]["channels"][0]: "down"}); s.advance()
    clock.t = 200; s.advance()
    s.choose_hypothesis("H-INSUFFICIENT"); s.advance()
    if "i_v_rms_a" not in s.open_channels:
        s.open_channel("i_v_rms_a")
    rid = s.add_reading("i_v_rms_a", 15)["id"]
    s.advance()
    fb = s.submit_reason("חחח", [rid])
    assert fb["passed"] is False
    r = grading.rubric(s)
    assert r[3] == 0 and sum(x or 0 for x in r) <= 4        # was 8/8 in the study


def test_insufficient_naming_the_gap_is_valid(recs):
    e = content.exercises()["exercises"]["EX-02"]
    s, clock = new(recs, "EX-02")
    s.answer_theory(s.key["check_answer"]); s.advance()
    s.submit_prediction({e["predict"]["channels"][0]: "down"}); s.advance()
    clock.t = 200; s.advance()
    s.choose_hypothesis("H-INSUFFICIENT"); s.advance()
    if "i_v_rms_a" not in s.open_channels:
        s.open_channel("i_v_rms_a")
    rid = s.add_reading("i_v_rms_a", 15)["id"]
    s.advance()
    assert s.submit_reason("ערוץ V ריק, חסר נתון בשניות האלה", [rid])["passed"] is True


def test_total_shows_the_deduction(recs):
    s = _run_ex01(recs, {"speed_rpm": "down"}, "H-LOAD")
    s.hint_sources += ["student", "student"]
    t = grading.total([2, 2, 2, 0], s, "per_hint")
    assert t == {"sum": 6, "deduction": 2, "total": 4, "formula": "6 − 2 רמזים = 4"}


def test_card_carries_reasons_and_formula(recs):
    s = _run_ex01(recs, {"speed_rpm": "down"}, "H-LOAD")
    c = teacher.card(s, 1)
    assert len(c["rubric_why"]) == 4 and c["total_formula"] == "8"


@pytest.mark.parametrize("text,m01", [
    ("התדר ירד", True), ("המהירות ירדה כי התדר ירד", True),
    ("התדר לא ירד, המומנט עלה", False), ("המהירות ירדה, התדר נשאר 50 הרץ", False),
])
def test_m01_respects_negation(text, m01):
    from lab.ai_provider import says_frequency_dropped
    assert says_frequency_dropped(text) is m01


def test_m01_not_attached_to_a_group_that_shows_steady_frequency(recs):
    s = _run_ex01(recs, {"speed_rpm": "down"}, "H-LOAD", reason="המהירות ירדה והתדר נשאר 50, המומנט עלה")
    s.attempts[-1]["classification"] = {"misconception": "M-01", "intent": "hypothesis"}   # a careless classifier
    assert "M-01" not in teacher.misconceptions_of(s)
