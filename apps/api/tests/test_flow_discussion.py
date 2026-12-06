"""docs/23, stage 10, package D: an inquiry group's work on the projector for the class discussion (plan U12):
its leading explanation, conclusion or transfer answer, with its last measurements, never its name."""
from fastapi.testclient import TestClient

from lab import app as appmod


def test_the_teacher_puts_an_inquiry_group_s_explanation_on_the_projector():
    t = TestClient(appmod.app)
    live = t.post("/api/teacher/lessons", json={"exercise_id": "EXP-1", "setup_ack": True}).json()
    lid = live["lesson"]["id"]
    fid = TestClient(appmod.app).post("/api/join", json={"code": live["lesson"]["code"], "label": "קבוצת מקרן"}).json()["id"]
    f = appmod.FLOWS[fid]
    f.rec["hypotheses"].append({"items": [{"text": "העומס עלה", "expect": "המומנט יעלה", "code": "H-LOAD"},
                                          {"text": "התדר ירד", "expect": "התדר ירד", "code": "H-FREQ"}], "leading": 0, "t_run": 0, "at": 0})
    disc = t.get(f"/api/teacher/flows/{fid}").json()["discussion"]
    assert disc[0]["kind"] == "hypothesis" and disc[0]["text"].startswith("העומס עלה")
    out = t.post(f"/api/teacher/lessons/{lid}/snapshots", json={"session_id": fid, "text": disc[0]["text"]}).json()
    snap = out["snapshots"][-1]
    assert snap["text"].startswith("העומס עלה") and snap["hypothesis"] == "" and "קבוצת מקרן" not in str(snap)
    assert snap["readings"] == [] or all({"name", "t", "value", "unit"} <= set(r) for r in snap["readings"])
    again = t.post(f"/api/teacher/lessons/{lid}/snapshots", json={"session_id": fid, "text": disc[0]["text"]}).json()
    assert len(again["snapshots"]) == len(out["snapshots"])                  # the same text once
    appmod.FLOWS.pop(fid, None)
