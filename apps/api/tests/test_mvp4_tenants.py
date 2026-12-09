"""MVP package 4: tenant -> lab -> station ownership; per-tenant approvals; the coordinator role."""
import sqlite3
import threading

import pytest
from fastapi.testclient import TestClient

from lab import app as appmod, content
from lab.auth import COOKIE, Auth, AuthError
from lab.live import LiveStation
from lab.org import Org, OrgError


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setenv("STATE_DIR", str(tmp_path))
    a = Auth(tmp_path)
    a.add_teacher("rita", "ריטה", "password-rita", tenant="school-a", labs=["lab-a1"])
    a.add_teacher("noa", "נועה", "password-noa", tenant="school-a", role="content_admin")
    a.add_teacher("dana", "דנה", "password-dana", tenant="school-b")
    monkeypatch.setattr(appmod, "AUTH", a)
    org = Org(sqlite3.connect(":memory:", check_same_thread=False), threading.Lock())
    for t in ("school-a", "school-b"):
        org.add_tenant(t, t)
    org.add_lab("lab-a1", "school-a", "A1")
    org.add_lab("lab-a2", "school-a", "A2")
    org.add_lab("lab-b1", "school-b", "B1")
    org.assign_station("ST-A1", "lab-a1")
    org.assign_station("ST-A2", "lab-a2")
    org.assign_station("ST-B1", "lab-b1")
    monkeypatch.setattr(appmod, "ORG", org)
    for sid in ("ST-A1", "ST-A2", "ST-B1"):
        monkeypatch.setitem(appmod.STATIONS, sid, LiveStation(sid))
    content.reload()
    yield
    content.reload()


def login(user, pw):
    c = TestClient(appmod.app)
    assert c.post("/api/auth/login", json={"username": user, "password": pw}).status_code == 200
    return c


def lesson(c):
    r = c.post("/api/teacher/lessons", json={"exercise_id": "EXP-1", "setup_ack": True})
    assert r.status_code == 200
    return r.json()["lesson"]


def test_lessons_and_sessions_never_cross_tenants(world):
    rita, dana = login("rita", "password-rita"), login("dana", "password-dana")
    lb = lesson(dana)
    assert appmod.LESSONS[lb["id"]].tenant_id == "school-b"
    assert rita.get(f"/api/teacher/lessons/{lb['id']}").status_code == 404
    assert lb["id"] not in [l["id"] for l in rita.get("/api/teacher/lessons").json()]
    s = TestClient(appmod.app).post("/api/join", json={"code": lb["code"], "label": "g"}).json()
    assert appmod.FLOWS[s["id"]].tenant_id == "school-b"
    assert rita.get(f"/api/teacher/flows/{s['id']}").status_code == 404
    assert dana.get(f"/api/teacher/flows/{s['id']}").status_code == 200


def test_stations_filtered_by_tenant_and_lab(world):
    rita, noa, dana = login("rita", "password-rita"), login("noa", "password-noa"), login("dana", "password-dana")
    names = lambda c: {x["station"] for x in c.get("/api/teacher/stations").json()}
    assert names(rita) == {"ST-A1"}                  # rita is limited to lab-a1
    assert names(noa) == {"ST-A1", "ST-A2"}          # whole tenant
    assert names(dana) == {"ST-B1"}
    assert dana.get("/api/teacher/stations/ST-A1/monitor").status_code == 404


def test_safety_limit_approvals_stay_in_their_tenant(world):
    rita, noa, dana = login("rita", "password-rita"), login("noa", "password-noa"), login("dana", "password-dana")
    status = lambda c: next(r["status"] for r in c.get("/api/teacher/safety-limits").json() if r["id"] == "R-MOT-01")
    assert rita.post("/api/teacher/safety-limits/R-MOT-01/approve", json={"note": "x"}).status_code == 403
    assert noa.post("/api/teacher/safety-limits/R-MOT-01/approve", json={"note": "נבדק עם טל״ם"}).status_code == 200
    assert status(noa) == "approved" and status(rita) == "approved"
    assert status(dana) == "proposed"                         # school-b's layer is its own
    with content.use_tenant("default"):
        from lab import envelope
        assert next(r for r in envelope.rules() if r["id"] == "R-MOT-01")["status"] == "proposed"
    assert rita.get("/api/auth/me").json()["can_approve"] is False


def test_account_and_org_validation(tmp_path):
    a = Auth(tmp_path)
    a.add_teacher("rita", "ריטה", "password-rita", tenant="school-a")
    with pytest.raises(AuthError):
        a.add_teacher("rita", "ריטה", "password-rita", tenant="school-b")     # usernames do not move tenants
    with pytest.raises(AuthError):
        a.add_teacher("x", "x", "password-xx", tenant="Bad Tenant")
    org = Org(sqlite3.connect(":memory:"), threading.Lock())
    org.add_tenant("t1", "t1")
    org.add_tenant("t2", "t2")
    org.add_lab("lab", "t1", "L")
    with pytest.raises(OrgError):
        org.add_lab("lab", "t2", "L")                 # a lab id cannot be taken over by another tenant
    assert org.station("never-assigned")["tenant"] == "default"


def test_no_teacher_route_reaches_another_schools_group(world):
    """Decision (Dec 2026): one shared server, no data shared between schools."""
    rita, dana = login("rita", "password-rita"), login("dana", "password-dana")
    lb = lesson(dana)
    fid = TestClient(appmod.app).post("/api/join", json={"code": lb["code"], "label": "g"}).json()["id"]
    for path in (f"/api/teacher/flows/{fid}", f"/api/teacher/flows/{fid}/mirror", f"/api/teacher/sessions/{fid}/mirror",
                 f"/api/teacher/flows/{fid}/assist"):
        assert rita.get(path).status_code == 404, path
    for path, body in ((f"/api/teacher/flows/{fid}/act/message", {"text": "x"}), (f"/api/teacher/flows/{fid}/trigger", {"event_id": "x"}),
                       (f"/api/teacher/sessions/{fid}/pause", {}), (f"/api/teacher/flows/{fid}/rename", {"label": "y"}),
                       (f"/api/teacher/flows/{fid}/members", {"members": []})):
        assert rita.post(path, json=body).status_code == 404, path
    assert appmod.FLOWS[fid].label == "g" and not appmod.FLOWS[fid].rec.get("paused")


def test_a_practice_group_is_seen_by_its_teacher_only(world):
    rita, dana = login("rita", "password-rita"), login("dana", "password-dana")
    fid = dana.post("/api/sessions", json={"exercise_id": "EXP-1", "label": "תרגול"}).json()["id"]
    assert appmod.FLOWS[fid].tenant_id == "school-b"
    assert dana.get(f"/api/teacher/flows/{fid}").status_code == 200
    assert rita.get(f"/api/teacher/flows/{fid}").status_code == 404


def test_generated_exercises_stay_in_their_school(world, monkeypatch, tmp_path):
    from lab import generator2
    monkeypatch.setattr(generator2, "PROPOSALS", tmp_path / "proposals")
    rita, dana = login("rita", "password-rita"), login("dana", "password-dana")
    prop = {"id": "GEN-T1", "exercise": {"id": "EXG-T1"}, "scenario": {"id": "SCG-T1"}, "report": [{"ok": True}]}
    generator2.save(dict(prop), "school-b")
    assert [p["id"] for p in dana.get("/api/teacher/generator2/proposals").json()] == ["GEN-T1"]
    assert rita.get("/api/teacher/generator2/proposals").json() == []
    assert rita.post("/api/teacher/generator2/GEN-T1/accept").status_code == 409
    rita.delete("/api/teacher/generator2/GEN-T1")
    assert (tmp_path / "proposals" / "GEN-T1.yaml").exists()


def test_an_exercise_of_another_school_is_not_offered_or_opened(world, monkeypatch):
    from lab import flow
    ex = dict(flow.exercises()["EXP-1"], id="EXG-OTHER", tenant="school-b")
    monkeypatch.setitem(flow.exercises(), "EXG-OTHER", ex)
    rita, dana = login("rita", "password-rita"), login("dana", "password-dana")
    assert rita.post("/api/teacher/lessons", json={"exercise_id": "EXG-OTHER", "setup_ack": True}).status_code == 404
    assert appmod._exercise_visible(ex, "school-b") and not appmod._exercise_visible(ex, "school-a")
