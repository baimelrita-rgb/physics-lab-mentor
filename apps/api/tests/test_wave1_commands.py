"""Improvement plan wave 1 · teacher commands (A2, U6): cards keep their place, an action names the
group the teacher saw and is refused if it does not match, and a hint can be the teacher's own words."""
from fastapi.testclient import TestClient

from lab import app as appmod


def _lesson_with(n):
    t = TestClient(appmod.app)
    live = t.post("/api/teacher/lessons", json={"exercise_id": "EX-01", "setup_ack": True, "safety_briefing": False}).json()
    ids = []
    for i in range(n):
        g = TestClient(appmod.app)
        ids.append(g.post("/api/join", json={"code": live["lesson"]["code"], "label": f"קבוצה {i + 1}"}).json()["id"])
    return t, live["lesson"]["id"], ids


def _to_hypothesize(sid):
    s = appmod.SESSIONS[sid]
    s.answer_theory(s.key["check_answer"]); s.advance()
    s.submit_prediction({"speed_rpm": "down"}); s.advance()
    s.clock = lambda: 1e12                         # past the stop point
    s.advance()


def test_cards_keep_their_order_when_a_hand_goes_up():
    t, lid, ids = _lesson_with(3)
    appmod.SESSIONS[ids[2]].raise_hand(True)
    live = t.get(f"/api/teacher/lessons/{lid}").json()
    assert [c["label"] for c in live["cards"]] == ["קבוצה 1", "קבוצה 2", "קבוצה 3"]
    assert live["attention"][0] == ids[2]
    assert live["alerts"][0]["kind"] == "hand"


def test_action_for_another_group_is_refused():
    t, _, ids = _lesson_with(2)
    r = t.post(f"/api/teacher/sessions/{ids[0]}/message", json={"text": "שלום", "expect": "קבוצה 2"})
    assert r.status_code == 409 and "לא נשלחה" in r.json()["detail"]
    assert appmod.SESSIONS[ids[0]].teacher_message is None
    assert t.post(f"/api/teacher/sessions/{ids[0]}/message", json={"text": "שלום", "expect": "קבוצה 1"}).status_code == 200


def test_hint_preview_and_own_words():
    t, lid, ids = _lesson_with(1)
    _to_hypothesize(ids[0])
    card = t.get(f"/api/teacher/lessons/{lid}").json()["cards"][0]
    s = appmod.SESSIONS[ids[0]]
    assert card["can_hint"] and card["next_hint"] == s.ex["hints"][0] and card["hints_total"] == 3
    t.post(f"/api/teacher/sessions/{ids[0]}/hint", json={"text": "הסתכלו שוב על הבלם", "expect": "קבוצה 1"})
    assert s.hint_texts[-1] == "הסתכלו שוב על הבלם" and s.hints_used == 0     # own words do not use up the ladder
    t.post(f"/api/teacher/sessions/{ids[0]}/hint", json={"expect": "קבוצה 1"})
    assert s.hints_used == 1 and s.hint_texts[-1] == s.ex["hints"][0]


def test_own_words_before_the_hint_steps_go_as_a_message():
    t, _, ids = _lesson_with(1)
    assert t.post(f"/api/teacher/sessions/{ids[0]}/hint", json={"text": "קראו את הכרטיס הראשון", "expect": "קבוצה 1"}).status_code == 200
    assert appmod.SESSIONS[ids[0]].teacher_message == "קראו את הכרטיס הראשון"
