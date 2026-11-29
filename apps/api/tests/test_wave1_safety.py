"""Improvement plan wave 1 · safety (A1, L9, U7): hazard words and the "problem at the station"
button stop the group's station until the teacher checks it; groups confirm a safety briefing."""
import pytest
from fastapi.testclient import TestClient

from lab import app as appmod, teacher, wellbeing
from lab.session import GuardError

from test_stage1 import _to_evidence, recs  # noqa: F401  (fixture)


@pytest.mark.parametrize("text,kind", [
    ("המורה המנוע מריח שרוף!!!", "hazard"), ("יוצא עשן מהמנוע", "hazard"), ("ראינו ניצוצות", "hazard"),
    ("הציר נתקע", "hazard"),                     # a word of this station type (brain 2)
    ("נשבר לי מהתרגיל הזה", None),               # frustration, not a hazard
    ("הראש שלי כואב", None),                     # "אש" inside a word does not count
    ("אני רוצה לפגוע בעצמי", "distress"), ("המנוע זונה", "offensive"), ("התדר נשאר 50", None),
])
def test_scan_kinds(text, kind):
    assert wellbeing.scan(text) == kind


def test_hazard_in_a_question_holds_the_station_until_the_teacher_releases(recs):
    s, _ = _to_evidence(recs)
    entry = s.ask("המורה המנוע מריח שרוף!!!")
    assert entry["intent"] == "hazard" and "הרחיקו ידיים" in entry["a"]
    assert s.hold and s.student_view()["hold"] is True
    with pytest.raises(GuardError):
        s.open_channel("torque_nm", "up")
    card = teacher.card(s, 0)
    assert card["urgency"] == -4 and card["flag"] == "סכנה בעמדה"
    assert teacher.alerts(s)[0]["kind"] == "hazard" and teacher.attention(s) == (1, 1)
    s.release_hold()
    s.open_channel("torque_nm", "up")
    assert [e["type"] for e in s.events if "hazard" in e["type"] or "hold" in e["type"]] == ["student.hazard", "teacher.hold_released"]


def test_hazard_in_a_reason_is_not_sent_and_holds(recs):
    s, _ = _to_evidence(recs)
    s.open_channel("torque_nm", "up")
    ids = [s.add_reading("torque_nm", t)["id"] for t in (5, 20)]
    s.advance()
    with pytest.raises(GuardError):
        s.submit_reason("יש עשן מהבלם, המומנט עלה", ids)
    assert s.state == "REASON" and s.hold and not s.attempts


def _lesson(**kw):
    t = TestClient(appmod.app)
    live = t.post("/api/teacher/lessons", json={"exercise_id": "EX-01", "setup_ack": True, **kw}).json()
    g = TestClient(appmod.app)
    sid = g.post("/api/join", json={"code": live["lesson"]["code"], "label": "קבוצה"}).json()["id"]
    return t, g, live["lesson"]["id"], sid


def test_briefing_must_be_confirmed_before_step_1():
    _, g, _, sid = _lesson()
    v = g.get(f"/api/sessions/{sid}").json()
    assert v["safety"]["required"] and not v["safety"]["acked"] and len(v["safety"]["briefing"]) == 3
    assert g.post(f"/api/sessions/{sid}/theory", json={"choice": 0}).status_code == 409
    assert g.post(f"/api/sessions/{sid}/safety_ack").json()["safety"]["acked"] is True
    assert g.post(f"/api/sessions/{sid}/theory", json={"choice": 0}).status_code == 200


def test_teacher_can_turn_the_briefing_off():
    _, g, _, sid = _lesson(safety_briefing=False)
    assert g.post(f"/api/sessions/{sid}/theory", json={"choice": 0}).status_code == 200


def test_problem_button_reaches_the_teacher_and_teacher_releases():
    t, g, lid, sid = _lesson()
    assert g.post(f"/api/sessions/{sid}/problem", json={}).json()["hold"] is True
    alerts = t.get(f"/api/teacher/lessons/{lid}").json()["alerts"]
    assert alerts[0]["kind"] == "hazard" and "בעיה בעמדה" in alerts[0]["text"]
    assert g.post(f"/api/sessions/{sid}/safety_ack").status_code == 200          # not blocked by the hold
    assert g.post(f"/api/sessions/{sid}/theory", json={"choice": 0}).status_code == 409
    t.post(f"/api/teacher/sessions/{sid}/hold_release")
    assert g.post(f"/api/sessions/{sid}/theory", json={"choice": 0}).status_code == 200
