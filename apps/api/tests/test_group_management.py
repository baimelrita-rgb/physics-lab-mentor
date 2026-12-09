"""Gaps that opened when the old station flow was removed (Dec 2026): a group that moves to another tablet,
rename, merge and members of a group, a teacher's note without a grade, the safety briefing and the simple
display, all on inquiry groups."""
from fastapi.testclient import TestClient

from lab import app as appmod
from tests.helpers import join, lesson


def _cls(t, names):
    ids = [s["id"] for s in t.post("/api/teacher/roster", json={"class_name": "ז׳1", "names": names}).json()["students"]]
    return ids


def test_a_group_that_continues_on_another_tablet_is_flagged_until_the_teacher_checks():
    t = TestClient(appmod.app)
    live = lesson(t)
    code, lid = live["lesson"]["code"], live["lesson"]["id"]
    old, v = join(code, "קבוצה א")
    new = TestClient(appmod.app)
    assert new.post("/api/join", json={"code": code, "label": "קבוצה א", "resume": True}).status_code == 200
    card = t.get(f"/api/teacher/lessons/{lid}").json()["cards"][0]
    assert any(a["kind"] == "moved" for a in card["alerts"]) and card["urgency"] == 1
    assert old.get(f"/api/flows/{v['id']}").status_code == 403          # the old tablet is released
    t.post(f"/api/teacher/flows/{v['id']}/act/moved_done", json={})
    assert not t.get(f"/api/teacher/lessons/{lid}").json()["cards"][0]["alerts"]


def test_rename_refuses_a_name_another_group_has():
    t = TestClient(appmod.app)
    code = lesson(t)["lesson"]["code"]
    _, a = join(code, "קבוצה א")
    join(code, "קבוצה ב")
    assert t.post(f"/api/teacher/flows/{a['id']}/rename", json={"label": "קבוצה ב"}).status_code == 409
    assert t.post(f"/api/teacher/flows/{a['id']}/rename", json={"label": "  "}).status_code == 422
    r = t.post(f"/api/teacher/flows/{a['id']}/rename", json={"label": "הנמרים"})
    assert r.status_code == 200 and appmod.FLOWS[a["id"]].label == "הנמרים"
    assert any("הנמרים" in (e.get("text") or "") for e in r.json()["timeline"])


def test_merge_moves_the_members_and_tells_the_other_tablet():
    t = TestClient(appmod.app)
    ids = _cls(t, ["נועה כ.", "עומר ל.", "דנה ש."])
    live = lesson(t, class_name="ז׳1")
    code, lid = live["lesson"]["code"], live["lesson"]["id"]
    _, a = join(code, "קבוצה א", ids[:1])
    tab_b, b = join(code, "קבוצה ב", ids[1:])
    r = t.post(f"/api/teacher/flows/{a['id']}/merge", json={"into": b["id"]})
    assert r.status_code == 200
    assert appmod.FLOWS[a["id"]].members == ids
    assert [c["id"] for c in t.get(f"/api/teacher/lessons/{lid}").json()["cards"]] == [a["id"]]
    assert tab_b.get(f"/api/flows/{b['id']}").json()["merged_into"] == "קבוצה א"
    assert t.post(f"/api/teacher/flows/{a['id']}/merge", json={"into": b["id"]}).status_code == 404   # not in the lesson any more


def test_the_teacher_corrects_the_members_from_the_roster():
    t = TestClient(appmod.app)
    ids = _cls(t, ["נועה כ.", "עומר ל."])
    code = lesson(t, class_name="ז׳1")["lesson"]["code"]
    _, a = join(code, "קבוצה א", ids[:1])
    assert t.post(f"/api/teacher/flows/{a['id']}/members", json={"members": ["nobody"]}).status_code == 422
    assert t.post(f"/api/teacher/flows/{a['id']}/members", json={"members": ids}).status_code == 200
    assert appmod.FLOWS[a["id"]].members == ids


def test_a_note_without_a_grade():
    t = TestClient(appmod.app)
    code = lesson(t)["lesson"]["code"]
    _, a = join(code)
    d = t.post(f"/api/teacher/flows/{a['id']}/act/note", json={"text": "עבדו יפה, לחזור על יחידות"}).json()
    assert d["note"] == "עבדו יפה, לחזור על יחידות" and d["rubric"]["confirmed"] is False


def test_the_safety_briefing_comes_first_when_the_lesson_turns_it_on():
    t = TestClient(appmod.app)
    on = lesson(t, safety_briefing=True)["lesson"]["code"]
    tab, v = join(on)
    assert v["briefing"] and all(r["text"] for r in v["briefing"])
    r = tab.post(f"/api/flows/{v['id']}/ask", json={"text": "מה זה תדר?"})
    assert r.status_code == 409 and "תדריך" in r.text
    assert tab.post(f"/api/flows/{v['id']}/hand", json={"raised": True}).status_code == 200   # help is never blocked
    v = tab.post(f"/api/flows/{v['id']}/safety_ack", json={}).json()
    assert v["briefing"] is None
    _, w = join(lesson(t)["lesson"]["code"])                  # a simulation: off by default
    assert w["briefing"] is None


def test_the_simple_display_reaches_the_tablet():
    t = TestClient(appmod.app)
    code = lesson(t)["lesson"]["code"]
    tab, v = join(code)
    assert v["simple"] is False
    assert t.post(f"/api/teacher/sessions/{v['id']}/simple", json={"expect": "קבוצה א"}).status_code == 200
    assert tab.get(f"/api/flows/{v['id']}").json()["simple"] is True


def test_the_teacher_mirrors_the_group_screen_without_the_tablet_token():
    """REQ-R-02: the teacher sees the group's screen, read only; a student client cannot use the mirror."""
    t = TestClient(appmod.app)
    code = lesson(t)["lesson"]["code"]
    tab, v = join(code, "קבוצה א")
    mine = tab.get(f"/api/flows/{v['id']}").json()
    assert t.get(f"/api/flows/{v['id']}").status_code == 403                 # the device guard still holds
    for path in (f"/api/teacher/flows/{v['id']}/mirror", f"/api/teacher/sessions/{v['id']}/mirror"):
        m = t.get(path)
        assert m.status_code == 200
        assert m.json()["phase"] == mine["phase"] and m.json()["mentor"] == mine["mentor"]
        assert "key" not in m.json() and "teacher_events" not in m.json()      # the student view, not the teacher's
