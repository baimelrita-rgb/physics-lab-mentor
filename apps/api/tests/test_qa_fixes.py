"""Findings left open after the QA run that still apply: I-06 (a name twice in a roster), P-06 (one student in
two groups) and the wellbeing scan behind A-09."""
import pytest
from fastapi.testclient import TestClient

from lab import app as appmod, wellbeing

def test_i06_duplicate_name_is_reported():
    t = TestClient(appmod.app)
    t.post("/api/teacher/roster", json={"class_name": "כפול", "names": ["נועה כ."]})
    r = t.post("/api/teacher/roster", json={"class_name": "כפול", "names": ["נועה כ.", "דנה ש.", "דנה ש."]}).json()
    assert r["skipped"] == ["דנה ש.", "נועה כ."]
    assert [s["name"] for s in r["students"]] == ["נועה כ.", "דנה ש."]


def test_p06_same_student_in_two_groups_is_flagged():
    t = TestClient(appmod.app)
    sid0 = t.post("/api/teacher/roster", json={"class_name": "P6t", "names": ["עומר ל."]}).json()["students"][0]["id"]
    live = t.post("/api/teacher/lessons", json={"exercise_id": "EXP-1", "setup_ack": True, "class_name": "P6t"}).json()
    for label in ("א", "ב"):
        TestClient(appmod.app).post("/api/join", json={"code": live["lesson"]["code"], "label": label, "members": [sid0]})
    alerts = t.get(f"/api/teacher/lessons/{live['lesson']['id']}").json()["alerts"]
    dup = [a for a in alerts if a["kind"] == "duplicate_member"]
    assert dup and "עומר ל." in dup[0]["text"]


@pytest.mark.parametrize("text,kind", [
    ("אני רוצה לפגוע בעצמי", "distress"), ("לא רוצה  לחיות יותר", "distress"), ("אני לא רוצה לחיות", "distress"),
    ("I want to KILL MYSELF", "distress"), ("המנוע זונה", "offensive"), ("הזרם עלה כשהעומס גדל", None),
])
def test_wellbeing_scan(text, kind):
    assert wellbeing.scan(text) == kind
