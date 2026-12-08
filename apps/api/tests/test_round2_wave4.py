"""Improvement plan round 2, wave 4: roles, the lesson and the teacher's screen (docs/17), on inquiry lessons."""
import pytest
from fastapi.testclient import TestClient

from lab import app as appmod
from helpers import join, lesson, login as _login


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
    live = lesson(t)
    g, v = join(live["lesson"]["code"], "קבוצה 1")
    return t, g, live["lesson"]["id"], v["id"]


# ---------------------------------------------------------------- 4.1 a substitute
def test_a_substitute_runs_the_lesson_but_not_the_grades(accounts):
    c = _login("sub2", "substitute")
    t, g, lid, fid = _lesson(c)
    assert c.post(f"/api/teacher/flows/{fid}/act/abilities", json={"scores": {}}).status_code == 403
    assert c.post(f"/api/teacher/flows/{fid}/act/lock", json={"locked": True}).status_code == 403
    assert c.post(f"/api/teacher/lessons/{lid}/confirm_all").status_code == 403
    assert c.get(f"/api/teacher/lessons/{lid}/export.csv").status_code == 403
    assert c.get(f"/api/teacher/flows/{fid}/assist").status_code == 403
    # what she can do: messages, a note for the regular teacher during the lesson
    assert c.post(f"/api/teacher/sessions/{fid}/message", json={"text": "שבו בשקט"}).status_code == 200
    live = c.post(f"/api/teacher/lessons/{lid}/note", json={"text": "קבוצה 1 עבדה יפה"}).json()
    assert live["lesson"]["note"] == "קבוצה 1 עבדה יפה" and live["lesson"]["note_by"] == "sub2"
    assert any(x["has_note"] for x in c.get("/api/teacher/lessons").json() if x["id"] == lid)


# ---------------------------------------------------------------- 4.3 the end of the lesson
def test_five_minutes_and_stopping_every_group():
    t, g, lid, fid = _lesson()
    live = t.post(f"/api/teacher/lessons/{lid}/warn5").json()
    assert live["lesson"]["warned"]
    assert "5 דקות" in appmod.FLOWS[fid].rec["mentor"]["text"]
    live = t.post(f"/api/teacher/lessons/{lid}/close_all").json()
    assert live["lesson"]["closed"] and appmod.FLOWS[fid].rec["paused"]


def test_closing_without_stopping_lets_the_group_finish():
    t, g, lid, fid = _lesson()
    assert t.post(f"/api/teacher/lessons/{lid}/close").json()["lesson"]["closed"]
    assert not appmod.FLOWS[fid].rec.get("paused")


# ---------------------------------------------------------------- 4.4 the live screen
def test_a_rude_group_name_is_refused():
    t, g, lid, fid = _lesson()
    code = t.get(f"/api/teacher/lessons/{lid}").json()["lesson"]["code"]
    r = TestClient(appmod.app).post("/api/join", json={"code": code, "label": "המורה מטומטמת"})
    assert r.status_code == 422


# ---------------------------------------------------------------- 4.7 the same group on another tablet
def test_taking_a_group_over_on_another_tablet():
    t, g, lid, fid = _lesson()
    code = t.get(f"/api/teacher/lessons/{lid}").json()["lesson"]["code"]
    r = TestClient(appmod.app).post("/api/join", json={"code": code, "label": "קבוצה 1"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "GROUP_EXISTS"
    g2 = TestClient(appmod.app)
    assert g2.post("/api/join", json={"code": code, "label": "קבוצה 1", "resume": True}).json()["id"] == fid
    assert g2.get(f"/api/flows/{fid}").status_code == 200
    assert g.get(f"/api/flows/{fid}").status_code == 403                # the old tablet is released
    assert any(e["type"] == "student.resumed" for e in appmod.FLOWS[fid].rec["log"])
