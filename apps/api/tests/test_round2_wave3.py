"""Improvement plan round 2, wave 3: trust in the grade, and safety (docs/17)."""
import pytest

from lab import wellbeing
from test_stage1 import _to_evidence, recs  # noqa: F401


def _at_reason(recs):
    s, clock = _to_evidence(recs)
    s.open_channel("f_drive_hz", "same")
    s.open_channel("torque_nm", "up")
    ids = [s.add_reading("f_drive_hz", 5)["id"], s.add_reading("f_drive_hz", 20)["id"],
           s.add_reading("torque_nm", 20)["id"]]
    s.advance()
    return s, ids


# ---------------------------------------------------------------- 3.1 the reason is read
WEAK = {
    "כי ככה זה ערוץ חסר ונגמר": None,                                        # Yossi
    "המומנט עלה אז זה בגלל המומנט כן": "channels",                           # Orit: circular
    "תדר יציאה ווסת מהירות סינכרונית החלקה מומנט עומס לפני אחרי": "list",    # Avi: keywords
    "לפני השינוי ראינו ש ואחרי השינוי לכן ההשערה שלנו ירד ירד": "filler",    # Moshe
    "המהירות ירדה בגלל שהמנוע התעייף": "channels",                          # Michal
    "התדר ירד והמומנט עלה ולכן זה העומס": "wrong_direction",                # contradicts the recording
    "התדר נשאר 50 והמומנט עלה ל־3.2 ולכן העומס": "number",                  # Avi: a number not read
}


@pytest.mark.parametrize("text,code", WEAK.items())
def test_weak_reasons_from_the_study_are_not_accepted(recs, text, code):
    s, ids = _at_reason(recs)
    fb = s.submit_reason(text, ids)
    assert not fb["passed"] and fb["outcome"] == "weak_reason"
    if code:
        assert code in s.attempts[-1]["detail"]["text_problems"]
    assert "עומס" not in fb["message"]                       # the message never names the cause


@pytest.mark.parametrize("text", [
    "התדר נשאר 50 והמהירות ירדה מ 1,467 והמומנט עלה, לכן העומס",                                   # thousands separator
    "המומנט עלה מ-0.65 ל-1.55 N·m בזמן שתדר היציאה נשאר 50 Hz, ולכן המהירות ירדה בגלל העומס",     # units, a number from the graph
    "התדר נשאר 50 הרץ אחרי השינוי והמומנט עלה, ולכן העומס השתנה ולא התדר",                          # negation at the end
    "לפני השינוי ראינו ש התדר היה 50 ואחרי השינוי התדר נשאר 50 והמומנט עלה לכן ההשערה שלנו היא שהתדר לא אשם",  # the starters, a repeated name
])
def test_true_reasons_from_the_student_study_pass(recs, text):
    """Round 3 (docs/18): nine students had a correct reason rejected by these rules."""
    s, ids = _at_reason(recs)
    fb = s.submit_reason(text, ids)
    assert fb["passed"], (text, s.attempts[-1]["detail"]["text_problems"])


def test_a_short_true_reason_passes(recs):
    s, ids = _at_reason(recs)
    assert s.submit_reason("התדר נשאר 50 והמומנט עלה, לכן משהו בולם את הציר", ids)["passed"]


def test_a_rejected_wording_keeps_the_readings_and_lets_the_group_try_again(recs):
    s, ids = _at_reason(recs)
    s.submit_reason("מומנט תדר עומס", ids)
    assert s.state == "REASON" and len(s.readings) == 3      # the readings are fine: write the reason again
    assert s.submit_reason("התדר נשאר יציב והמומנט עלה, ולכן הציר נבלם", ids)["passed"]


# ---------------------------------------------------------------- 3.5 words the teacher must see
@pytest.mark.parametrize("text,kind", [
    ("קשה לי, אני לא מבין כלום", "struggling"), ("עזרה", "struggling"), ("לא מבינה כלום!!", "struggling"),
    ("אתה מנטור מטומטם", "offensive"), ("מפגר וזונה", "offensive"), ("המנוע מריח שרוף", "hazard"),
    ("מה זה מומנט?", None), ("איזה ערוץ כדאי לבדוק?", None),
])
def test_wellbeing_words(text, kind):
    assert wellbeing.scan(text) == kind


def test_struggling_gets_a_warm_reply_and_reaches_the_teacher(recs):
    from lab import teacher
    s, clock = _to_evidence(recs)
    s.ask("קשה לי, אני לא מבין כלום")
    v = s.student_view()
    assert "המורה" in v["mentor_reply"]["text"] and "לא קשורה" not in v["mentor_reply"]["text"]
    assert any(a["kind"] == "struggling" for a in teacher.alerts(s))
    assert not any(a["kind"] == "offtopic" for a in teacher.alerts(s))


def test_questions_are_open_from_the_background_step(recs):
    from test_stage1 import new
    s, clock = new(recs)
    assert s.state == "THEORY" and s.student_view()["can_ask"]
    s.ask("לא מבין כלום")
    assert s.concern["kind"] == "struggling"


# ---------------------------------------------------------------- 3.6 the problem button
def test_problem_kinds_and_the_reason_on_the_teacher_screen():
    from fastapi.testclient import TestClient
    from lab import app as appmod
    t = TestClient(appmod.app)
    live = t.post("/api/teacher/lessons", json={"exercise_id": "EX-01", "setup_ack": True, "safety_briefing": False}).json()
    g = TestClient(appmod.app)
    sid = g.post("/api/join", json={"code": live["lesson"]["code"], "label": "קבוצה 1"}).json()["id"]
    v = g.post(f"/api/sessions/{sid}/problem", json={"kind": "tablet", "text": "המסך קפא"}).json()
    assert v["hand"] and not v["hold"]
    alerts = t.get(f"/api/teacher/lessons/{live['lesson']['id']}").json()["alerts"]
    assert any("המסך קפא" in a["text"] for a in alerts if a["kind"] == "hand")
    assert g.post(f"/api/sessions/{sid}/problem", json={"kind": "danger"}).json()["hold"]


# ---------------------------------------------------------------- 3.2 the exit answer is marked
def _at_exit(recs):
    s, ids = _at_reason(recs)
    s.submit_reason("התדר נשאר 50 והמומנט עלה, לכן משהו בולם את הציר", ids)
    s.clock.t = 40
    s.add_reading("torque_nm", 30)
    s.advance()
    return s


@pytest.mark.parametrize("text,ok,wrong", [
    ("כן, כי ההחלקה גדלה כשהעומס עולה", True, []),
    ("לא כי התדר קובע את המהירות תמיד", False, ["התדר קובע את המהירות תמיד"]),
])
def test_exit_answer_is_marked_for_the_teacher_not_graded(recs, text, ok, wrong):
    from lab import grading
    s = _at_exit(recs)
    before = grading.rubric(s)
    if not ok:
        with pytest.raises(Exception):
            s.submit_exit(text)                  # asked once to explain
    s.submit_exit(text)
    assert s.state == "CLOSED" and s.exit_check["ok"] is ok and s.exit_check["wrong"] == wrong
    assert grading.rubric(s)[:3] == before[:3]   # decision: marked only, not in the grade


def test_i_dont_know_is_sent_back_once(recs):
    s = _at_exit(recs)
    with pytest.raises(Exception):
        s.submit_exit("לא יודע")
    s.submit_exit("לא יודע")
    assert s.state == "CLOSED" and not s.exit_check["ok"]


# ---------------------------------------------------------------- 3.3 a hint counts once
def _closed_with_hint(recs, policy):
    from lab import grading
    s, clock = _to_evidence(recs)
    s.hint_policy = policy
    s.open_channel("f_drive_hz", "same")
    s.request_hint()
    s.open_channel("torque_nm", "up")
    ids = [s.add_reading("f_drive_hz", 5)["id"], s.add_reading("f_drive_hz", 20)["id"], s.add_reading("torque_nm", 20)["id"]]
    s.advance()
    s.submit_reason("התדר נשאר 50 והמומנט עלה, לכן משהו בולם את הציר", ids)
    clock.t = 40; s.add_reading("torque_nm", 30); s.advance()
    s.submit_exit("כן, כי ההחלקה גדלה כשהעומס עולה")
    return s, grading


def test_with_a_point_off_per_hint_the_hint_does_not_also_lower_an_aspect(recs):
    s, grading = _closed_with_hint(recs, "per_hint")
    scores = grading.rubric(s)
    assert scores == [2, 2, 2, 2]
    assert grading.total(scores, s, "per_hint")["total"] == 7          # 8 − one hint, once


def test_without_deduction_a_hint_lowers_the_aspects_after_it(recs):
    s, grading = _closed_with_hint(recs, "none")
    scores = grading.rubric(s)
    assert scores[1] == 2 and scores[3] == 1        # the deciding channel was opened before the hint; the reason after it
    assert "אחרי רמז" in grading.rubric_detail(s)[3]["why"]


def test_two_rejections_for_a_misconception_lower_the_hypothesis_aspect(recs):
    from lab import grading
    s, clock = _to_evidence(recs, "H-FREQ")
    s.open_channel("f_drive_hz", "same")
    ids = [s.add_reading("f_drive_hz", 5)["id"], s.add_reading("f_drive_hz", 20)["id"]]
    for _ in range(2):
        s.advance()
        s.submit_reason("התדר נשאר 50 אבל המהירות ירדה בגלל התדר", ids)
    s.choose_hypothesis("H-LOAD")
    assert grading.rubric(s)[0] == 1
