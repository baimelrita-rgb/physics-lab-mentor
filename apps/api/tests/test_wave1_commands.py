"""Improvement plan wave 1 · teacher commands (A2, U6): cards keep their place, an action names the
group the teacher saw and is refused if it does not match, and a hint can be the teacher's own words."""
from fastapi.testclient import TestClient

from helpers import join, lesson
from lab import app as appmod


def _lesson_with(n):
    t = TestClient(appmod.app)
    live = lesson(t, safety_briefing=False)
    tabs, ids = [], []
    for i in range(n):
        tab, view = join(live["lesson"]["code"], f"קבוצה {i + 1}")
        tabs.append(tab)
        ids.append(view["id"])
    return t, live["lesson"]["id"], ids, tabs


def test_cards_keep_their_order_when_a_hand_goes_up():
    t, lid, ids, tabs = _lesson_with(3)
    assert tabs[2].post(f"/api/flows/{ids[2]}/hand", json={"raised": True}).status_code == 200
    live = t.get(f"/api/teacher/lessons/{lid}").json()
    assert [c["label"] for c in live["cards"]] == ["קבוצה 1", "קבוצה 2", "קבוצה 3"]
    assert live["attention"][0] == ids[2]
    assert live["cards"][2]["alerts"][0]["kind"] == "hand"


def test_action_for_another_group_is_refused():
    t, _, ids, _ = _lesson_with(2)
    r = t.post(f"/api/teacher/sessions/{ids[0]}/message", json={"text": "שלום", "expect": "קבוצה 2"})
    assert r.status_code == 409 and "לא נשלחה" in r.json()["detail"]
    assert (appmod.FLOWS[ids[0]].rec.get("mentor") or {}).get("source") != "teacher"
    assert t.post(f"/api/teacher/sessions/{ids[0]}/message", json={"text": "שלום", "expect": "קבוצה 1"}).status_code == 200
    assert appmod.FLOWS[ids[0]].rec["mentor"]["text"] == "שלום"


def test_hint_preview_and_own_words():
    t, lid, ids, _ = _lesson_with(1)
    f = appmod.FLOWS[ids[0]]
    card = t.get(f"/api/teacher/lessons/{lid}").json()["cards"][0]
    assert card["can_hint"] and card["next_hint"] == f._fill(list(f.hints)[0]) and card["hints_total"] == 3
    assert t.post(f"/api/teacher/sessions/{ids[0]}/hint", json={"text": "הסתכלו שוב על הבלם", "expect": "קבוצה 1"}).status_code == 200
    assert f.rec["mentor"]["text"] == "הסתכלו שוב על הבלם" and f.rec["mentor"]["source"] == "teacher"
    assert f.hints_used() == 0                         # own words do not use up a step of the ladder
    t.post(f"/api/teacher/sessions/{ids[0]}/hint", json={"expect": "קבוצה 1"})
    assert f.hints_used() == 1 and f.rec["mentor"]["text"] == f._fill(list(f.hints)[0])


def test_a_lesson_without_free_questions_reaches_the_group():
    from fastapi.testclient import TestClient
    t = TestClient(appmod.app)
    live = t.post("/api/teacher/lessons", json={"exercise_id": "EXP-1", "allow_ask": False}).json()
    g = TestClient(appmod.app)
    fid = g.post("/api/join", json={"code": live["lesson"]["code"], "label": "קבוצה 1"}).json()["id"]
    r = g.post(f"/api/flows/{fid}/ask", json={"text": "מה זה תדר?"})
    assert r.status_code == 409


def test_own_words_go_to_the_group_as_a_teacher_message():
    t, _, ids, _ = _lesson_with(1)
    assert t.post(f"/api/teacher/sessions/{ids[0]}/hint", json={"text": "קראו את הכרטיס הראשון", "expect": "קבוצה 1"}).status_code == 200
    assert appmod.FLOWS[ids[0]].rec["mentor"]["text"] == "קראו את הכרטיס הראשון"
