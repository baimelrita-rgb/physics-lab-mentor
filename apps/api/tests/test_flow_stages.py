"""docs/23, stage 10, package D: time in each phase of an inquiry group, and "stuck" in the class report.

The time is read from the group's own log: a loop back adds to the phase again, and the clock stops when the
group ended. The class report shows the median per phase in the skeleton's order, with the live threshold.
"""
from fastapi.testclient import TestClient

from lab import app as appmod
from lab.flow.teacher import STUCK_S, phase_durations
from tests.test_flow import RECS, Clock
from lab.flow import FlowSession


def _enter(f, c, key, dt):
    c.t += dt
    f._enter(key)


def test_the_time_in_each_phase_and_a_loop_back():
    c = Clock()
    f = FlowSession("EXP-1", clock=c, recordings=RECS)
    first = f.phase
    _enter(f, c, "hypothesize", 60)            # 60 s in the first phase
    _enter(f, c, first, 400)                   # 400 s in hypothesize, then back
    c.t += 30
    d = phase_durations(f, c.t)
    assert d[first] == 90 and d["hypothesize"] == 400
    f.act("end_open", {"missing": "עוד מדידה"})
    c.t += 1000
    assert phase_durations(f, c.t)[first] == 90                       # the clock stopped at the end


def test_the_class_report_has_the_inquiry_phases():
    t = TestClient(appmod.app)
    live = t.post("/api/teacher/lessons", json={"exercise_id": "EXP-1", "setup_ack": True, "class_name": "י׳ שלבים"}).json()
    fid = TestClient(appmod.app).post("/api/join", json={"code": live["lesson"]["code"], "label": "קבוצה ש"}).json()["id"]
    f = appmod.FLOWS[fid]
    first = f.phase                                                    # entered the first phase long ago
    f.rec["log"] = [dict(e, at=e["at"] - STUCK_S - 60) if e["type"] == "phase.entered" else e for e in f.rec["log"]]
    f.act("hint", {})
    rep = t.get("/api/teacher/class", params={"name": "י׳ שלבים"}).json()
    row = next(s for s in rep["stages"] if s["state"] == "flow:" + first)
    assert row["sessions"] == 1 and row["stuck"] == 1 and row["hints"] == 1 and row["median_s"] > STUCK_S
    assert row["label"] == f.phase_cfg(first)["title"]
    appmod.FLOWS.pop(fid, None)
