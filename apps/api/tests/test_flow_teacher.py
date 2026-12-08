"""docs/23, stage 8: the teacher and an inquiry group.

The live card, the timeline with early marks and corrections, stop and explain, a gate the teacher approves,
a danger report, ending with missing information, abilities as a rubric, and the lesson's CSV.
"""
import copy

import pytest
from fastapi.testclient import TestClient

from lab import app as appmod
from lab.flow import FlowError, FlowSession, loader
from lab.flow import teacher as ft
from tests.test_flow import GOOD_CONCLUSION, HYPS, PLAN, RECS, Clock, _flow, _to_hypotheses, _verify


def _done(f, c):
    _to_hypotheses(f, c)
    f.act("hypotheses", HYPS)
    f.act("plan", PLAN)
    f.act("confirm", {})
    _verify(f, c)
    f.act("conclude", GOOD_CONCLUSION)
    f.act("transfer", {"text": "נשנה רק דבר אחד בכל פעם ונשאיר את השאר קבוע, ונשווה חלונות יציבים לבסיס"})
    assert f.rec["ended"] == "done"


def test_the_card_and_the_timeline_show_the_early_mark_and_the_correction():
    f, c = _flow()
    f.act("task", {"signals": ["output_frequency", "line_current", "load_command", "shaft_speed"], "reason": "נשווה"})
    c.t += 15
    f.act("capture", {"t0": 9, "t1": 14})
    f.act("predict", {"text": "אם העומס יעלה הזרם יעלה"})
    c.t += 6
    with pytest.raises(FlowError):                       # a window during the change: refused
        f.act("capture", {"t0": f.engine.now() - 5, "t1": f.engine.now()})
    c.t += 15
    f.act("capture", {"t0": f.engine.now() - 5, "t1": f.engine.now()})
    tl = ft.timeline(f)
    marks = [(x["type"], x["mark"]) for x in tl if x["mark"]]
    assert ("capture.refused", "early") in marks and ("capture.saved", "correction") in marks
    assert {x["stream"] for x in tl} >= {"student", "mentor"}
    card = ft.card(f, 1)
    assert card["kind"] == "flow" and card["phase"] == "hypothesize" and card["early_marks"] == 1
    assert card["phase_n"] > 1 and card["phases_total"] == len(f.active_phases())


def test_stop_and_explain_holds_the_run_and_the_test():
    f, c = _flow()
    _to_hypotheses(f, c)
    f.act("hypotheses", HYPS)
    f.act("plan", PLAN)
    ft.act(f, "message", {"text": "עצרו והסבירו לי למה בחרתם בעומס", "hold": True})
    assert f.student_view()["paused"] and f.rec["mentor"]["trigger"] == "teacher"
    t = f.engine.now()
    c.t += 20
    assert f.engine.now() == t                           # the run clock waits for the teacher
    with pytest.raises(FlowError):
        f.act("confirm", {})
    ft.act(f, "resume", {})
    f.act("confirm", {})
    assert f.rec["runs"]
    assert any(x["stream"] == "teacher" for x in ft.timeline(f))


def test_a_gate_of_the_archetype_waits_for_the_teacher():
    a = copy.deepcopy(loader.archetype("A-INTERVENE"))
    a["phases"]["task"]["advance_when"] = {"all": [a["phases"]["task"]["advance_when"], {"teacher_ok": "בחירת האותות"}]}
    f = FlowSession("EXP-1", clock=Clock(), recordings=RECS, docs={"exercise": loader.exercise("EXP-1"), "archetype": a})
    f.act("task", {"signals": ["output_frequency", "line_current", "load_command", "shaft_speed"], "reason": "נשווה"})
    assert f.phase == "task" and ft.card(f, 1)["gates"] == ["בחירת האותות"]
    assert any(al["kind"] == "approve" for al in ft.card(f, 1)["alerts"])
    ft.act(f, "approve", {"gate": "בחירת האותות"})
    assert f.phase == "baseline" and not ft.card(f, 1)["gates"]
    with pytest.raises(FlowError):
        ft.act(f, "approve", {"gate": "בחירת האותות"})


def test_danger_holds_until_the_teacher_answers():
    f, c = _flow()
    f.act("task", {"signals": ["output_frequency", "line_current"], "reason": "נשווה"})
    f.act("problem", {"kind": "danger", "text": "ריח של שרוף"})
    card = ft.card(f, 1)
    assert card["urgency"] == -2 and card["alerts"][0]["kind"] == "hazard"
    t = f.engine.now()
    c.t += 10
    assert f.engine.now() == t
    ft.act(f, "problem_done", {})
    c.t += 10
    assert f.engine.now() > t and not ft.card(f, 1)["alerts"]


def test_the_teacher_ends_with_missing_information_and_hints_skip_the_gap():
    f, c = _flow()
    ft.act(f, "hint", {})
    ft.act(f, "hint", {})                                # no 45 s gap for the teacher
    assert f.hints_used() == 2 and f.rec["mentor"]["label"] == "רמז מהמורה"
    with pytest.raises(FlowError):
        ft.act(f, "end_open", {})
    ft.act(f, "end_open", {"text": "לא נמדד התדר בפועל"})
    assert f.rec["ended"] == "open" and ft.card(f, 1)["finished"]


def test_abilities_as_a_rubric_confirmed_and_locked():
    f, c = _flow()
    with pytest.raises(FlowError):                       # a grade is locked only after it was confirmed
        ft.act(f, "lock", {})
    _done(f, c)
    r = ft.rubric(f)
    assert r["out_of"] == 8 and r["total"] is not None and not r["confirmed"]
    ft.act(f, "confirm_suggested", {})
    assert ft.rubric(f)["confirmed"]
    ids = [x["id"] for x in r["items"]]
    ft.act(f, "abilities", {"scores": {i: 1 for i in ids}, "text": "עבודה טובה"})
    assert ft.rubric(f)["total"] == 4 and ft.rubric(f)["note"] == "עבודה טובה"
    with pytest.raises(FlowError):
        ft.act(f, "abilities", {"scores": {ids[0]: 2}})
    ft.act(f, "lock", {})
    with pytest.raises(FlowError):
        ft.act(f, "abilities", {"scores": {i: 2 for i in ids}})


def test_the_live_screen_the_actions_and_the_csv_through_the_api():
    t = TestClient(appmod.app)
    live = t.post("/api/teacher/lessons", json={"exercise_id": "EXP-1", "setup_ack": True, "safety_briefing": False}).json()
    lid, code = live["lesson"]["id"], live["lesson"]["code"]
    g = TestClient(appmod.app)
    v = g.post("/api/join", json={"code": code, "label": "קבוצה ט"}).json()
    fid = v["id"]
    g.post(f"/api/flows/{fid}/hand", json={"raised": True, "reason": "לא ברור"})
    lv = t.get(f"/api/teacher/lessons/{lid}").json()
    card = next(c for c in lv["cards"] if c["id"] == fid)
    assert card["kind"] == "flow" and card["hand_since"] is not None and fid in lv["attention"]
    assert any(a["kind"] == "hand" and a["session"] == fid for a in lv["alerts"])
    r = t.post(f"/api/teacher/flows/{fid}/act/hand_done", json={})
    assert r.status_code == 200 and r.json()["hand_since"] is None and r.json()["timeline"]
    assert t.post(f"/api/teacher/flows/{fid}/act/pause", json={}).json()["paused"]
    assert g.get(f"/api/flows/{fid}").json()["paused"]
    assert t.post(f"/api/teacher/flows/{fid}/act/nothing", json={}).status_code == 409
    for by in ("group", "student"):
        body = t.get(f"/api/teacher/lessons/{lid}/export.csv?by={by}").text
        assert "מדידות תקפות" in body and "קבוצה ט" in body
    appmod.FLOWS.pop(fid, None)


def test_prep_the_library_speed_and_scaffolds_of_a_lesson():
    t = TestClient(appmod.app)
    lib = {x["id"]: x for x in t.get("/api/teacher/exercises").json()}
    x = lib["EXP-1"]
    assert x["kind"] == "inquiry" and x["archetype"] == "A-INTERVENE" and x["archetype_title"] and x["station_title"]
    assert "window_hint" in x["scaffold_keys"] and "hypothesis_bank" in x["scaffolds_by_level"]["G9"]
    assert t.post("/api/teacher/lessons", json={"exercise_id": "EXP-1", "run_speed": 3}).status_code == 422
    live = t.post("/api/teacher/lessons", json={"exercise_id": "EXP-1", "setup_ack": True, "safety_briefing": False,
                                                "run_speed": 2, "scaffolds": {"starters": True}, "level": "G12-5"}).json()
    v = TestClient(appmod.app).post("/api/join", json={"code": live["lesson"]["code"], "label": "קבוצה י"}).json()
    f = appmod.FLOWS[v["id"]]
    assert f.scaffolds() == {"starters": True} and (f.engine.speed == 2 or __import__("os").environ.get("FLOW_SPEED"))
    appmod.FLOWS.pop(v["id"], None)


def test_the_existing_buttons_of_the_live_screen_work_for_an_inquiry_group():
    t = TestClient(appmod.app)
    live = t.post("/api/teacher/lessons", json={"exercise_id": "EXP-1", "setup_ack": True, "safety_briefing": False}).json()
    lid = live["lesson"]["id"]
    assert live["lesson"]["kind"] == "inquiry"
    g = TestClient(appmod.app)
    fid = g.post("/api/join", json={"code": live["lesson"]["code"], "label": "קבוצה כ"}).json()["id"]
    g.post(f"/api/flows/{fid}/problem", json={"kind": "danger", "text": "ניצוץ"})
    assert g.get(f"/api/flows/{fid}").json()["holding"]
    assert t.post(f"/api/teacher/sessions/{fid}/hold_release").status_code == 200        # "checked, you may go on"
    assert g.get(f"/api/flows/{fid}").json()["problem"] is None
    t.post(f"/api/teacher/sessions/{fid}/message", json={"text": "כל הכבוד על הבסיס", "expect": "קבוצה כ"})
    assert g.get(f"/api/flows/{fid}").json()["mentor"]["text"] == "כל הכבוד על הבסיס"
    assert t.post(f"/api/teacher/sessions/{fid}/message", json={"text": "x", "expect": "קבוצה אחרת"}).status_code == 409
    t.post(f"/api/teacher/lessons/{lid}/pause")
    assert g.get(f"/api/flows/{fid}").json()["paused"]
    t.post(f"/api/teacher/lessons/{lid}/resume")
    assert not g.get(f"/api/flows/{fid}").json()["paused"]
    assert t.post(f"/api/teacher/sessions/{fid}/simple").status_code == 200 and appmod.FLOWS[fid].simple
    appmod.FLOWS.pop(fid, None)


def test_the_prep_page_of_an_inquiry_exercise():
    t = TestClient(appmod.app)
    for xid in ("EXP-1", "EXP-R01"):
        p = t.get(f"/api/teacher/prep/{xid}").json()
        assert p["kind"] == "inquiry" and p["phases"] and p["hints"] and len(p["abilities"]) == 4
        assert all("{" not in x["prompt"] for x in p["phases"]) and p["key"]["cause"]
    assert t.get("/api/teacher/prep/EXP-1").json()["events"][0]["when"].startswith("3 שניות")
