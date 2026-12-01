"""Improvement plan round 2, wave 4: roles, the lesson and the teacher's screen (docs/17)."""
import pytest
from fastapi.testclient import TestClient

from lab import app as appmod, teacher
from test_stage1 import _to_evidence, new, recs  # noqa: F401
from test_wave2_roles import _login, accounts  # noqa: F401


@pytest.fixture(autouse=True)
def _no_leftover_accounts():
    """Accounts created here must not end demo mode for the test files that run after this one."""
    path = appmod.AUTH.dir / "teachers.json"
    before = path.read_bytes() if path.exists() else None
    yield
    if before is None:
        path.unlink(missing_ok=True)
    else:
        path.write_bytes(before)


def _lesson(t=None):
    t = t or _login("r2teacher", "teacher")      # an account may exist from another test: log in, never rely on demo mode
    live = t.post("/api/teacher/lessons", json={"exercise_id": "EX-01", "setup_ack": True, "safety_briefing": False}).json()
    g = TestClient(appmod.app)
    sid = g.post("/api/join", json={"code": live["lesson"]["code"], "label": "קבוצה 1"}).json()["id"]
    return t, g, live["lesson"]["id"], sid


# ---------------------------------------------------------------- 4.1 a substitute
def test_a_substitute_runs_the_lesson_but_not_the_grades(accounts):
    c = _login("sub2", "substitute")
    t, g, lid, sid = _lesson(c)
    d = c.get(f"/api/teacher/sessions/{sid}").json()
    assert d["expected"] is None and d["substitute"] is True          # no answer key
    assert c.post(f"/api/teacher/sessions/{sid}/scores", json={"scores": [0, 0, 0, 0], "note": "x"}).status_code == 403
    assert c.post(f"/api/teacher/sessions/{sid}/lock", json={"locked": True}).status_code == 403
    assert c.post(f"/api/teacher/lessons/{lid}/confirm_all").status_code == 403
    assert c.get(f"/api/teacher/lessons/{lid}/export.csv").status_code == 403
    assert c.get(f"/api/teacher/sessions/{sid}/assist").status_code == 403
    # what she can do: hints, messages, a note for the regular teacher during the lesson
    assert c.post(f"/api/teacher/sessions/{sid}/message", json={"text": "שבו בשקט"}).status_code == 200
    live = c.post(f"/api/teacher/lessons/{lid}/note", json={"text": "קבוצה 1 עבדה יפה"}).json()
    assert live["lesson"]["note"] == "קבוצה 1 עבדה יפה" and live["lesson"]["note_by"] == "sub2"
    assert any(x["has_note"] for x in c.get("/api/teacher/lessons").json() if x["id"] == lid)


# ---------------------------------------------------------------- 4.3 the end of the lesson
def test_five_minutes_and_stopping_every_group():
    t, g, lid, sid = _lesson()
    live = t.post(f"/api/teacher/lessons/{lid}/warn5").json()
    assert live["lesson"]["warned"]
    assert "5 דקות" in g.get(f"/api/sessions/{sid}").json()["note_from_teacher"]
    t.post(f"/api/teacher/lessons/{lid}/close_all")
    v = g.get(f"/api/sessions/{sid}").json()
    assert v["stopped"] and v["lesson_closed"]
    assert g.post(f"/api/sessions/{sid}/advance").status_code == 409


def test_closing_without_stopping_lets_the_group_finish():
    t, g, lid, sid = _lesson()
    t.post(f"/api/teacher/lessons/{lid}/close")
    v = g.get(f"/api/sessions/{sid}").json()
    assert v["lesson_closed"] and not v["stopped"]


# ---------------------------------------------------------------- 4.4 the live screen
def test_a_teacher_hint_does_not_use_the_groups_quota(recs):
    s, clock = _to_evidence(recs)
    s.hint_quota = 2
    s.teacher_hint("")
    assert s.student_view()["hints"]["left"] == 2
    with pytest.raises(Exception):
        s.request_hint(); s.request_hint()          # round 3: not two hints in a row
    clock.t += 60
    s.request_hint()
    assert s.student_view()["hints"]["left"] == 0
    assert any(a["title"] == "השתמשו בכל הרמזים" for a in teacher.alerts(s))


def test_stuck_in_preparation_says_preparation_and_asks_a_fitting_question(recs):
    s, clock = new(recs)
    s.require_safety_ack = True
    assert teacher.step_name(s) == "הכנה"
    s.safety_ack = True
    clock.t = 10_000
    stuck = [a for a in teacher.alerts(s) if a["kind"] == "stuck"]
    assert stuck and "השערות" not in stuck[0]["suggest"] and "רקע" in stuck[0]["text"]


def test_times_read_as_hebrew():
    assert teacher.ago(11) == "לפני 11 שניות" and teacher.ago(60) == "לפני דקה" and teacher.ago(250) == "לפני 4 דקות"


def test_a_rude_group_name_is_refused_and_the_teacher_can_rename():
    t, g, lid, sid = _lesson()
    code = t.get(f"/api/teacher/lessons/{lid}").json()["lesson"]["code"]
    r = TestClient(appmod.app).post("/api/join", json={"code": code, "label": "המורה מטומטמת"})
    assert r.status_code == 422
    assert t.post(f"/api/teacher/sessions/{sid}/rename", json={"label": "הנמרים"}).json()["label"] == "הנמרים"


# ---------------------------------------------------------------- 4.5–4.7 drawer, discussion, merging
def test_the_timeline_has_one_clock_and_readings_keep_their_own_second():
    t, g, lid, sid = _lesson()
    s = appmod.SESSIONS[sid]
    s.state = "EVIDENCE"
    s.open_channels.append("f_drive_hz")
    s.add_reading("f_drive_hz", 20)
    tl = t.get(f"/api/teacher/sessions/{sid}").json()["timeline"]
    r = next(e for e in tl if e["type"] == "reading.saved")
    assert r["t"] == 20 and isinstance(r["at_s"], int)          # the recording's second, and the lesson's clock
    assert all("at_s" in e for e in tl)


def test_a_snapshot_keeps_the_hypothesis_of_its_own_reason():
    t, g, lid, sid = _lesson()
    s = appmod.SESSIONS[sid]
    s.attempts = [{"text": "התדר ירד", "hypothesis": "H-FREQ", "cited": [], "passed": False},
                  {"text": "התדר נשאר והמומנט עלה", "hypothesis": "H-LOAD", "cited": [], "passed": True}]
    s.hypothesis = "H-LOAD"
    live = t.post(f"/api/teacher/lessons/{lid}/snapshots", json={"session_id": sid, "text": "התדר ירד", "attempt": 0}).json()
    snap = live["snapshots"][-1]
    from lab import content
    assert snap["hypothesis"] == content.exercises()["hypotheses"]["H-FREQ"]


def test_a_merged_tablet_is_told_where_to_go():
    t, g, lid, sid = _lesson()
    code = t.get(f"/api/teacher/lessons/{lid}").json()["lesson"]["code"]
    g2 = TestClient(appmod.app)
    sid2 = g2.post("/api/join", json={"code": code, "label": "קבוצה 2"}).json()["id"]
    t.post(f"/api/teacher/sessions/{sid2}/merge", json={"into": sid})
    assert g2.get(f"/api/sessions/{sid2}").json()["merged_into"]["label"] == "קבוצה 1"


def test_taking_a_group_over_on_another_tablet_tells_the_teacher():
    t, g, lid, sid = _lesson()
    code = t.get(f"/api/teacher/lessons/{lid}").json()["lesson"]["code"]
    TestClient(appmod.app).post("/api/join", json={"code": code, "label": "קבוצה 1", "resume": True})
    assert any(a["kind"] == "moved" for a in t.get(f"/api/teacher/lessons/{lid}").json()["alerts"])
