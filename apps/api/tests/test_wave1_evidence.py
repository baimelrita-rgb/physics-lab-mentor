"""Improvement plan wave 1 · evidence (L4, L5, L6). Scenarios from the study: groups looped between
reason and evidence with one fixed message, could not see that the data contradicted them, and
saved the same reading twice to reach "two readings"."""
from fastapi.testclient import TestClient

from lab import app as appmod
from lab import grading
from lab.guidance import missing_message
from test_stage1 import _to_evidence, new, recs  # noqa: F401  (fixture)


def _reason(s, text, ids):
    s.advance()
    return s.submit_reason(text, ids)


def test_same_reading_saved_once(recs):
    s, _ = _to_evidence(recs)
    s.open_channel("torque_nm")
    a = s.add_reading("torque_nm", 20)
    b = s.add_reading("torque_nm", 20)
    assert a["id"] == b["id"] and len(s.readings) == 1
    assert s.student_view()["min_readings"] == 2


def test_missing_message_gets_clearer_and_never_names_the_cause(recs):
    s, _ = _to_evidence(recs)
    s.open_channel("f_drive_hz")
    msgs = []
    for _ in range(3):
        ids = [s.add_reading("f_drive_hz", 5)["id"], s.add_reading("f_drive_hz", 20)["id"]]
        msgs.append(_reason(s, "התדר נשאר אותו דבר כל הזמן", ids)["message"])
    assert "חסרה עוד ראיה אחת" in msgs[0] and "מסלול האנרגיה" not in msgs[0]
    assert "ברשימת הערוצים" in msgs[1] and "מסלול האנרגיה" not in msgs[1]   # round 3: only what is on the screen
    assert "בשניות 16–22" in msgs[2] and "מומנט" in msgs[2]
    for m in msgs:
        assert not any(t in m for t in s.key["leak_terms"])


def test_missing_message_falls_back_when_it_would_leak():
    item = {"any_of": ["torque_nm"], "window": [16, 22], "label": "x"}
    assert missing_message([item], 3, "ST-MOT-VFD", ["מומנט"]) == "חסרה עוד ראיה אחת."


def test_redirect_for_an_open_channel_asks_what_it_shows(recs):
    s, _ = _to_evidence(recs, "H-FREQ")
    s.open_channel("f_drive_hz")
    ids = [s.add_reading("speed_rpm", 5)["id"], s.add_reading("speed_rpm", 20)["id"]]
    msg = _reason(s, "המהירות ירדה כי התדר ירד", ids)["message"]
    assert msg.startswith("פתחתם את תדר יציאה") or "פתחתם את" in msg


def test_redirect_unchanged_when_channel_not_open(recs):
    s, _ = _to_evidence(recs, "H-FREQ")
    ids = [s.add_reading("speed_rpm", 5)["id"], s.add_reading("speed_rpm", 20)["id"]]
    assert "איזה ערוץ מראה את תדר היציאה" in _reason(s, "המהירות ירדה כי התדר ירד", ids)["message"]


def test_contradiction_question_and_credit_for_changing(recs):
    s, clock = new(recs)
    s.advance(); s.submit_prediction({"f_drive_hz": "down"}); s.advance()   # a wrong prediction
    clock.t = 30; s.advance(); s.choose_hypothesis("H-FREQ"); s.advance()
    s.open_channel("f_drive_hz", "down")              # expected the frequency to drop; it stays
    c = s.student_view()["contradiction"]
    assert c and "ציפיתם לירידה" in c["text"] and "לא נמדד שינוי" in c["text"]
    s.choose_hypothesis("H-LOAD")                     # change without a hint
    assert s.student_view()["contradiction"] is None
    s.open_channel("torque_nm")
    ids = [s.add_reading("f_drive_hz", 5)["id"], s.add_reading("f_drive_hz", 20)["id"], s.add_reading("torque_nm", 20)["id"]]
    assert _reason(s, "התדר נשאר והמומנט עלה", ids)["passed"]
    score, why = grading.rubric_detail(s)[0].values()
    assert score == 2 and "סתירה" in why


def test_no_contradiction_when_expectation_matches_or_unsure(recs):
    s, _ = _to_evidence(recs)
    s.open_channel("f_drive_hz", "same")
    s.open_channel("torque_nm", "unsure")
    assert s.student_view()["contradiction"] is None


def test_keep_hypothesis_route():
    c = TestClient(appmod.app)
    sid = c.post("/api/sessions", json={"exercise_id": "EX-01"}).json()["id"]
    r = c.post(f"/api/sessions/{sid}/contradiction/keep")
    assert r.status_code == 200 and r.json()["contradiction"] is None


def test_direction_matches_prediction_checks(recs):
    s, _ = _to_evidence(recs)
    assert s.direction("f_drive_hz") == "same" and s.direction("speed_rpm") == "down"


def test_wrong_hypothesis_is_not_a_closed_loop(recs):
    """Owner's test: keeping a hypothesis the data rejects returned the same redirect forever.
    Second time the group hears it may change the hypothesis; third time, the channel and seconds."""
    s, _ = _to_evidence(recs, "H-FREQ")
    ids = [s.add_reading("speed_rpm", 5)["id"], s.add_reading("speed_rpm", 20)["id"]]
    msgs = [_reason(s, "המהירות ירדה כי התדר ירד", ids)["message"] for _ in range(3)]
    assert "שנו השערה" not in msgs[0]
    assert "שנו השערה" in msgs[1] and "בשניות" not in msgs[1]
    assert "שנו השערה" in msgs[2] and "תדר יציאה בשניות 0–10" in msgs[2]
    for m in msgs:
        assert not any(t in m for t in s.key["leak_terms"])


def test_feedback_stays_while_writing_the_next_reason(recs):
    s, _ = _to_evidence(recs, "H-FREQ")
    ids = [s.add_reading("speed_rpm", 5)["id"], s.add_reading("speed_rpm", 20)["id"]]
    _reason(s, "המהירות ירדה כי התדר ירד", ids)
    s.advance()
    assert s.state == "REASON" and s.student_view()["feedback"]["passed"] is False


def test_teacher_sees_a_group_that_keeps_being_rejected(recs):
    from lab import teacher
    s, _ = _to_evidence(recs, "H-FREQ")
    ids = [s.add_reading("speed_rpm", 5)["id"], s.add_reading("speed_rpm", 20)["id"]]
    for i in range(3):
        assert not any(a["kind"] == "loop" for a in teacher.alerts(s))
        _reason(s, "המהירות ירדה כי התדר ירד", ids)
    loop = [a for a in teacher.alerts(s) if a["kind"] == "loop"]
    assert loop and "3 נימוקים" in loop[0]["text"]
