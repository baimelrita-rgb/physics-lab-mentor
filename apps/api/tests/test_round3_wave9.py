"""Round 3, wave 9 (docs/18): polish found by the 30-student study."""
from fastapi.testclient import TestClient

from lab import app as appmod, teacher
from lab.ai_provider import SimulatedProvider
from test_stage1 import _to_evidence, new, recs  # noqa: F401


def _lesson():
    t = TestClient(appmod.app)
    return t, t.post("/api/teacher/lessons", json={"exercise_id": "EX-01", "setup_ack": True, "safety_briefing": False}).json()


def test_markup_is_dropped_from_a_group_name():
    t, live = _lesson()
    g = TestClient(appmod.app)
    v = g.post("/api/join", json={"code": live["lesson"]["code"], "label": "<b>קבוצה</b> <script>x</script>7"}).json()
    assert appmod.SESSIONS[v["id"]].label == "קבוצה x7"
    assert g.post("/api/join", json={"code": live["lesson"]["code"], "label": "<i></i>"}).status_code == 422


def test_an_ended_lesson_says_so():
    t, live = _lesson()
    code = live["lesson"]["code"]
    t.post(f"/api/teacher/lessons/{live['lesson']['id']}/close")
    assert TestClient(appmod.app).post("/api/join", json={"code": code, "label": "ב"}).status_code == 410


def test_time_in_step_restarts_when_the_phase_changes(recs):
    s, clock = new(recs)
    s.require_safety_ack, s.safety_ack = True, False
    clock.t = 400
    assert s.phase() == 0 and s.time_in_state() == 400
    s.safety_ack = True                     # preparation done: same THEORY state, next phase on the teacher screen
    assert s.phase() == 1 and s.time_in_state() == 0
    clock.t = 430
    assert s.time_in_state() == 30


def test_old_feedback_goes_when_the_hypothesis_changes(recs):
    s, _ = _to_evidence(recs)
    s.open_channel("torque_nm")
    ids = [s.add_reading("torque_nm", 5)["id"]]
    s.feedback = {"passed": False, "message": "x"}
    s.choose_hypothesis("H-FREQ")
    assert s.feedback is None


def test_zero_alone_is_not_missing_equals_zero():
    p = SimulatedProvider()
    assert p._classify({"student_text": "המומנט היה אפס ואז עלה"})["misconception"] == "none"
    assert p._classify({"student_text": "הערך היה חסר אז הוא אפס"})["misconception"] == "M-02"


def test_theory_alert_points_to_the_card_of_the_question(recs):
    s, _ = new(recs)
    want = s.ex["check"]["highlight_card"]
    assert f"כרטיס {s.ex['cards'].index(want) + 1}" in teacher._theory_suggest(s)


def test_a_note_without_confirming_the_grade():
    t, live = _lesson()
    sid = TestClient(appmod.app).post("/api/join", json={"code": live["lesson"]["code"], "label": "קבוצה 9"}).json()["id"]
    d = t.post(f"/api/teacher/sessions/{sid}/note", json={"note": "עבודה יפה בגרף"}).json()
    assert d["teacher_note"] == "עבודה יפה בגרף" and d["confirmed_scores"] is None


def test_demo_class_from_a_button_replaces_the_earlier_one():
    t = TestClient(appmod.app)
    from lab import demo
    for _ in range(2):
        r = t.post("/api/teacher/demo-class").json()
    n = len(demo.PLANS) + len(demo.INQ_PLANS)
    assert r["lessons"] == n and r["inquiry_lessons"] == len(demo.INQ_PLANS)
    assert sum(1 for l in appmod.LESSONS.values() if l.class_name == demo.CLASS) == n
    assert any(c["name"] == demo.CLASS for c in t.get("/api/teacher/classes").json())
    # docs/23, stage 10: the inquiry lessons fill the abilities, the phases and the misconceptions of the report
    flows = [f for f in appmod.FLOWS.values() if f.lesson_id in appmod.LESSONS and appmod.LESSONS[f.lesson_id].class_name == demo.CLASS]
    assert len(flows) == len(demo.INQ_PLANS) * len(demo.GROUPS)
    assert {f.rec["ended"] for f in flows} == {"done", "open"}
    rep = t.get("/api/teacher/class", params={"name": demo.CLASS}).json()
    assert any(s["state"].startswith("flow:") and s["stuck"] for s in rep["stages"])
    assert any(m["id"] == "M-05" for m in rep["misconceptions"])
    assert rep["level"] == demo.LEVEL
    assert rep["abilities"]["items"] and all(i["class"] is not None for i in rep["abilities"]["items"])
    for lid, l in list(appmod.LESSONS.items()):        # leave no demo class for later test files
        if l.class_name == demo.CLASS:
            for sid in l.session_ids:
                appmod.SESSIONS.pop(sid, None)
                appmod.FLOWS.pop(sid, None)
            appmod.LESSONS.pop(lid)
            appmod.STORE.delete_lesson(lid, l.session_ids)
    appmod.ROSTER.remove_class(appmod._roster_owner(appmod.DEMO_USER), demo.CLASS)


def test_an_empty_class_is_saved():
    t = TestClient(appmod.app)
    assert t.post("/api/teacher/roster", json={"class_name": "ט׳9 ריקה", "names": []}).status_code == 200
    assert any(c["name"] == "ט׳9 ריקה" for c in t.get("/api/teacher/classes").json())
    appmod.ROSTER.remove_class(appmod._roster_owner(appmod.DEMO_USER), "ט׳9 ריקה")
