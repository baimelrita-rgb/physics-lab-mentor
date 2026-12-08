"""UI plan wave 2: discussion snapshots, confirm-all, the header badge."""
from fastapi.testclient import TestClient

from lab import app as appmod

import helpers


def _lesson():
    t = TestClient(appmod.app)
    live = helpers.lesson(t)
    return t, live["lesson"]["id"], live["lesson"]["code"]


def _join(code, label="g"):
    g, view = helpers.join(code, label)
    return g, view["id"]


def test_snapshots_are_kept_without_names():
    t, lid, code = _lesson()
    _, sid = _join(code, "קבוצה סודית")
    live = t.post(f"/api/teacher/lessons/{lid}/snapshots", json={"session_id": sid, "text": "הזרם עלה"}).json()
    snap = live["snapshots"][0]
    assert snap["text"] == "הזרם עלה" and "label" not in snap and "קבוצה סודית" not in str(snap)
    t.post(f"/api/teacher/lessons/{lid}/snapshots", json={"session_id": sid, "text": "הזרם עלה"})   # no duplicates
    assert len(t.get(f"/api/teacher/lessons/{lid}").json()["snapshots"]) == 1
    assert t.delete(f"/api/teacher/lessons/{lid}/snapshots/{snap['id']}").json()["snapshots"] == []
    assert t.post(f"/api/teacher/lessons/{lid}/snapshots", json={"session_id": "nope", "text": "x"}).status_code == 422


def test_confirm_all_takes_the_suggestion_once():
    t, lid, code = _lesson()
    _, sid = _join(code, "done")
    appmod.FLOWS[sid].act("end_open", {"missing": "עוד מדידה"})
    res = t.post(f"/api/teacher/lessons/{lid}/confirm_all").json()["confirm_result"]
    assert res["confirmed"] == [sid] and res["review"] == []
    assert appmod.FLOWS[sid].rec["teacher_abilities"]["scores"]
    again = t.post(f"/api/teacher/lessons/{lid}/confirm_all").json()["confirm_result"]
    assert again["confirmed"] == []                                     # a confirmed grade stays as it is


def test_header_badge_counts_groups_that_need_the_teacher():
    t, lid, code = _lesson()
    g, sid = _join(code)
    row = lambda: next(x for x in t.get("/api/teacher/lessons").json() if x["id"] == lid)  # noqa: E731
    assert row()["attention"] == 0
    g.post(f"/api/flows/{sid}/hand", json={"raised": True})
    assert row()["attention"] == 1 and row()["safety"] == 0
