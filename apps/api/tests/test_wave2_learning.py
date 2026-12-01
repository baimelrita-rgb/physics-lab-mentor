"""Improvement plan L7, L8, L10, U3: comprehension question, stuck limits per step, extension question, simple display."""
from fastapi.testclient import TestClient

from lab import app as appmod, content, editor, teacher
from test_stage1 import new, recs  # noqa: F401  (fixture)


def _group(**opts):
    t = TestClient(appmod.app)
    live = t.post("/api/teacher/lessons", json={"exercise_id": "EX-01", "setup_ack": True, "safety_briefing": False, **opts}).json()
    g = TestClient(appmod.app)
    s = g.post("/api/join", json={"code": live["lesson"]["code"], "label": "קבוצה 1"}).json()
    return t, g, live["lesson"]["id"], s["id"]


def test_the_comprehension_question_is_not_skipped_but_not_a_wall():
    t, g, lid, sid = _group()
    adv = lambda: g.post(f"/api/sessions/{sid}/advance").status_code
    assert adv() == 409                                                    # nothing answered
    g.post(f"/api/sessions/{sid}/theory", json={"choice": 1})
    assert adv() == 409                                                    # one wrong answer
    g.post(f"/api/sessions/{sid}/theory", json={"choice": 2})
    assert adv() == 200                                                    # two wrong answers: go on
    card = t.get(f"/api/teacher/lessons/{lid}").json()["cards"][0]
    assert any(a["kind"] == "theory_missed" for a in card["alerts"])       # and the teacher sees it


def test_no_answer_to_a_comprehension_question_is_written_in_the_cards():
    for eid, ex in content.exercises()["exercises"].items():
        key = content.answer_key()[eid]
        assert not editor.answer_in_cards(ex, ex["check"]["choices"][key["check_answer"]]), eid
    ex = content.exercises()["exercises"]["EX-01"]
    assert editor.answer_in_cards(ex, "750 סל״ד")                          # the old question: 25 Hz is on the card


def test_background_and_prediction_have_stuck_limits(recs):
    s, clock = new(recs)
    assert teacher.stuck_limit(s) == min(240, teacher.STUCK_SECONDS)
    clock.t += teacher.stuck_limit(s) + 5
    assert any(a["kind"] == "stuck" for a in teacher.alerts(s))


def test_extension_question_checks_a_number_and_hides_the_answer():
    t, g, lid, sid = _group()
    key = content.answer_key()["EX-01"]["extension"]
    s = appmod.SESSIONS[sid]
    s.state = "CLOSED"
    v = g.get(f"/api/sessions/{sid}").json()
    assert v["extension"]["question"] and v["extension"]["answered"] is None and str(key["answer"]) not in str(v)
    assert g.post(f"/api/sessions/{sid}/extension", json={"value": 9}).json()["extension"]["answered"]["correct"] is False
    assert g.post(f"/api/sessions/{sid}/extension", json={"value": 2.2}).json()["extension"]["answered"]["correct"] is True


def test_simple_display_uses_the_simple_card_text_and_the_teacher_can_switch_it():
    t, g, lid, sid = _group(simple_view=True)
    v = g.get(f"/api/sessions/{sid}").json()
    plain = content.exercises()["knowledge_cards"]["K-01"]["body"]
    assert v["simple"] is True and v["exercise"]["cards"][1]["body"] != plain
    t.post(f"/api/teacher/sessions/{sid}/simple")
    v = g.get(f"/api/sessions/{sid}").json()
    assert v["simple"] is False and v["exercise"]["cards"][1]["body"] == plain


def test_closing_warning_and_extension():
    t, g, lid, sid = _group()
    live = t.get(f"/api/teacher/lessons/{lid}").json()
    assert live["closes_in_s"] > 3 * 3600
    assert t.post(f"/api/teacher/lessons/{lid}/extend").json()["closes_in_s"] > live["closes_in_s"] + 3000
