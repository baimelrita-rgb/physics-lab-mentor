"""docs/23, stage 10, package D: misconceptions of inquiry groups, as for the recording exercises.

An explanation the group led with that the exercise's cause names as a confusion (brain 1) is a
misconception for the teacher; the detection rules of brain 1 read the group's own work, and the group's
work outweighs a match. They reach the live lesson, the class report and the student report.
"""
from fastapi.testclient import TestClient

from lab import app as appmod
from lab.flow import FlowSession
from lab.flow.teacher import misconceptions
from tests.test_flow import RECS, Clock


def _lead(f, code, others=("H-LOAD",)):
    items = [{"text": code, "expect": "x", "code": code}] + [{"text": c, "expect": "y", "code": c} for c in others]
    f.rec["hypotheses"].append({"items": items, "leading": 0, "t_run": 0, "at": 0})


def test_a_confusion_the_group_led_with_is_a_misconception():
    f = FlowSession("EXP-1", clock=Clock(), recordings=RECS)
    assert misconceptions(f) == []
    _lead(f, "H-CMD")
    assert misconceptions(f) == ["M-05"]
    _lead(f, "H-LOAD", ("H-CMD",))                                            # the right one later: it was still held
    assert "M-05" in misconceptions(f)


def test_the_brain_rules_read_the_group_s_work():
    f = FlowSession("EXP-1", clock=Clock(), recordings=RECS)
    _lead(f, "H-FREQ")
    assert "M-01" in misconceptions(f)                                        # led with it without opening the frequency
    g = FlowSession("EXP-1", clock=Clock(), recordings=RECS)
    _lead(g, "H-FREQ")
    _lead(g, "H-LOAD", ("H-FREQ",))
    g.rec["signals"] = ["output_frequency", "shaft_speed"]
    assert "M-01" not in misconceptions(g)                                    # opened it and moved on: the work outweighs


def test_the_reports_count_inquiry_misconceptions():
    t = TestClient(appmod.app)
    ids = [s["id"] for s in t.post("/api/teacher/roster", json={"class_name": "י׳ תפיסות", "names": ["עדי"]}).json()["students"]]
    live = t.post("/api/teacher/lessons", json={"exercise_id": "EXP-1", "setup_ack": True, "class_name": "י׳ תפיסות"}).json()
    fid = TestClient(appmod.app).post("/api/join", json={"code": live["lesson"]["code"], "label": "קבוצה ע",
                                                        "members": ids}).json()["id"]
    f = appmod.FLOWS[fid]
    _lead(f, "H-CMD")
    lv = t.get(f"/api/teacher/lessons/{live['lesson']['id']}").json()
    assert any(m["id"] == "M-05" and m["count"] == 1 for m in lv["misconceptions"])
    assert any(m["id"] == "M-05" for c in lv["cards"] if c["id"] == fid for m in c["misconceptions"])
    rep = t.get("/api/teacher/class", params={"name": "י׳ תפיסות"}).json()
    assert any(m["id"] == "M-05" and m["group_names"] == ["קבוצה ע"] for m in rep["misconceptions"])
    st = t.get("/api/teacher/students", params={"class_name": "י׳ תפיסות"}).json()["students"][0]
    assert [m["id"] for m in st["misconceptions"]] == ["M-05"]
    d = t.get(f"/api/teacher/students/{ids[0]}", params={"class_name": "י׳ תפיסות"}).json()
    assert d["inquiry"][0]["misconceptions"][0]["id"] == "M-05"
    appmod.FLOWS.pop(fid, None)
