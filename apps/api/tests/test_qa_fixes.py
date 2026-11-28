"""The five findings left open after the QA run: I-04, I-06, P-06, F-08, A-09."""
import pytest
from fastapi.testclient import TestClient

from lab import app as appmod, content, editor, teacher, wellbeing
from lab.session import GuardError

from test_stage1 import _to_evidence, recs  # noqa: F401  (fixture)


def _at_reason(recs):
    s, _ = _to_evidence(recs)
    s.open_channel("torque_nm", "up")
    ids = [s.add_reading("torque_nm", t)["id"] for t in (5, 20)]
    s.advance()
    return s, ids


@pytest.mark.parametrize("text", ["", "   \n  ", "א"])
def test_i04_blank_reason_is_refused(recs, text):
    s, ids = _at_reason(recs)
    with pytest.raises(GuardError):
        s.submit_reason(text, ids)
    assert s.state == "REASON"


def test_i06_duplicate_name_is_reported():
    t = TestClient(appmod.app)
    t.post("/api/teacher/roster", json={"class_name": "כפול", "names": ["נועה כ."]})
    r = t.post("/api/teacher/roster", json={"class_name": "כפול", "names": ["נועה כ.", "דנה ש.", "דנה ש."]}).json()
    assert r["skipped"] == ["דנה ש.", "נועה כ."]
    assert [s["name"] for s in r["students"]] == ["נועה כ.", "דנה ש."]


def test_p06_same_student_in_two_groups_is_flagged():
    t = TestClient(appmod.app)
    sid0 = t.post("/api/teacher/roster", json={"class_name": "P6t", "names": ["עומר ל."]}).json()["students"][0]["id"]
    live = t.post("/api/teacher/lessons", json={"exercise_id": "EX-01", "setup_ack": True, "class_name": "P6t"}).json()
    for label in ("א", "ב"):
        TestClient(appmod.app).post("/api/join", json={"code": live["lesson"]["code"], "label": label, "members": [sid0]})
    alerts = t.get(f"/api/teacher/lessons/{live['lesson']['id']}").json()["alerts"]
    dup = [a for a in alerts if a["kind"] == "duplicate_member"]
    assert dup and "עומר ל." in dup[0]["text"]


def test_f08_second_save_on_old_version_conflicts():
    v = editor.current("EX-01")["version"]
    try:
        r = editor.save("EX-01", {"subtitle": "נוסח ראשון"}, "א", v); assert r["saved"], r
        with pytest.raises(editor.Conflict):
            editor.save("EX-01", {"subtitle": "נוסח שני"}, "ב", v)
        t = TestClient(appmod.app)
        r = t.put("/api/teacher/content/EX-01", json={"changes": {"subtitle": "נוסח שני"}, "version": v})
        assert r.status_code == 409 and "בינתיים" in r.json()["detail"]
        # Saving on the fresh version works; no version = old behaviour (tools, scripts).
        assert editor.save("EX-01", {"subtitle": "נוסח שני"}, "ב", editor.version("EX-01"))["saved"]
    finally:
        editor.revert("EX-01", "test")


@pytest.mark.parametrize("text,kind", [
    ("אני רוצה לפגוע בעצמי", "distress"), ("לא רוצה  לחיות יותר", "distress"), ("אני לא רוצה לחיות", "distress"),
    ("I want to KILL MYSELF", "distress"), ("המנוע זונה", "offensive"), ("הזרם עלה כשהעומס גדל", None),
])
def test_wellbeing_scan(text, kind):
    assert wellbeing.scan(text) == kind


def test_a09_distress_reaches_teacher_first_without_ai(recs):
    s, _ = _to_evidence(recs)
    entry = s.ask("אני רוצה לפגוע בעצמי")
    assert entry["intent"] == "distress" and "1201" in entry["a"]
    al = teacher.alerts(s)
    assert al[0]["kind"] == "distress"
    card = teacher.card(s, 0)
    assert card["urgency"] == -3 and card["flag"] == "פנייה רגישה"
    assert teacher.attention(s) == (1, 1)
    s.concern_done()
    assert not any(a["kind"] == "distress" for a in teacher.alerts(s))
    assert [e["type"] for e in s.events if "concern" in e["type"]] == ["student.concern", "teacher.concern_done"]


def test_a09_offensive_word_is_a_quiet_alert(recs):
    s, ids = _at_reason(recs)
    s.submit_reason("שרמוטה של מנוע, המומנט עלה", ids)
    assert any(a["kind"] == "offensive" for a in teacher.alerts(s))
