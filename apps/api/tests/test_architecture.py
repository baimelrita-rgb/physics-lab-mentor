"""Architecture: AI gateway with a swappable provider, the three brains as data, the generator."""
import pytest
from fastapi.testclient import TestClient

from lab import ai_provider, app as appmod, authoring, brains, content
from lab.ingest import load_all
from lab.llm import Gateway
from lab.tutor import Tutor

RECS = load_all(content.DATA)


# ---------- AI gateway ----------
def test_provider_choice(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("AI_PROVIDER", "auto")
    assert ai_provider.choose().name == "simulated"
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")            # tomorrow: a key switches to Claude
    assert ai_provider.choose().name == "claude"
    monkeypatch.setenv("AI_PROVIDER", "off")
    assert ai_provider.choose() is None
    monkeypatch.setenv("AI_PROVIDER", "simulated")
    assert ai_provider.choose().name == "simulated"


def test_simulated_mentor_goes_through_the_validator(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "simulated")
    from lab.session import Session
    from lab.ingest import resolve
    s = Session("EX-01", resolve(RECS, "E03"), tutor=Tutor(Gateway()))
    s.answer_theory(s.key["check_answer"]); s.advance()
    s.state = "EVIDENCE"
    reply = s.tutor.answer(s, "מה התשובה?")
    assert reply["intent"] == "answer_request" and reply["source"] == "llm"
    assert not [w for w in s.key["leak_terms"] if w in reply["text"]]
    assert s.tutor.answer(s, "מה יש לאכול במזנון?")["intent"] == "off_topic"


# ---------- brains ----------
def test_brains_agree_with_each_other_and_with_the_data():
    assert brains.problems(RECS) == []


def test_a_wrong_label_is_caught():
    bad = {**brains.labels()["E03"], "effects": {"torque_nm": "down"}, "steady": ["torque_nm"]}
    probs = brains.check_label("E03", bad, RECS)
    assert any("goes down" in p for p in probs) and any("stays" in p for p in probs)


def test_single_source_of_knowledge():
    from lab import llm, teacher
    k = brains.knowledge()
    assert teacher.MISCONCEPTIONS == {m: v["short"] for m, v in k["misconceptions"].items()}
    assert llm.TAXONOMY == content.exercises()["hypotheses"] == {h: v["label"] for h, v in k["hypotheses"].items()}


def test_station_comes_from_brain_2():
    from lab.session import Session
    from lab.ingest import resolve
    v = Session("EX-01", resolve(RECS, "E03")).student_view()
    assert v["station"]["title"] == brains.station("ST-MOT-VFD")["title"]
    assert [n["id"] for n in v["station"]["path"]] == ["grid", "drive", "motor", "shaft", "load"]


# ---------- generator ----------
@pytest.mark.parametrize("rid", list(brains.labels()))
def test_every_label_becomes_a_valid_exercise(rid, monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "simulated")
    p = authoring.generate(rid, RECS, Gateway())
    assert p["ok"], [c for c in p["checks"] if not c["ok"]]
    ex, key = p["exercise"], p["key"]
    student = " ".join([ex["goal"], ex["predict"]["prompt"], ex["observe_prompt"], ex["recheck_prompt"],
                        ex["exit_question"], *ex["hints"], ex["check"]["question"], *ex["check"]["choices"]])
    assert not [w for w in key["leak_terms"] if w in student]
    assert authoring.derive(rid, RECS)["exercise"]["windows"] == ex["windows"]          # structure is code


def test_generated_structure_matches_the_hand_written_exercise():
    """The generator rediscovers what was written by hand for EX-01 (same stop point, same evidence)."""
    d = authoring.derive("E03", RECS)
    hand_ex, hand_key = content.exercises()["exercises"]["EX-01"], content.answer_key()["EX-01"]
    assert d["exercise"]["stop_s"] == hand_ex["stop_s"]
    assert d["key"]["cause"] == hand_key["cause"]
    assert [e["any_of"][0] for e in d["key"]["evidence"]] == [e["any_of"][0] for e in hand_key["evidence"]]


@pytest.fixture
def c(tmp_path, monkeypatch):
    monkeypatch.setenv("STATE_DIR", str(tmp_path))
    monkeypatch.setenv("AI_PROVIDER", "simulated")
    monkeypatch.setattr(appmod, "TUTOR", Tutor(Gateway()))
    content.reload()
    yield TestClient(appmod.app)
    content.reload()


def test_from_label_to_a_lesson_out_of_the_box(c):
    home = c.get("/api/teacher/generator").json()
    assert home["provider"] == "simulated" and {r["id"] for r in home["labels"]} == set(brains.labels())
    p = c.post("/api/teacher/generator/N03_LOAD_STEP").json()
    assert p["ok"] and p["provider"] == "simulated"
    eid = c.post(f"/api/teacher/generator/proposals/{p['id']}/add").json()["exercise_id"]
    assert eid == "EX-06"
    doc = c.get(f"/api/teacher/content/{eid}").json()
    assert doc["status"] == "draft" and not doc["errors"]
    assert c.post(f"/api/teacher/content/{eid}/approve").json()["status"] == "approved"
    live = c.post("/api/teacher/lessons", json={"exercise_id": eid, "setup_ack": True}).json()
    s = c.post("/api/join", json={"code": live["lesson"]["code"], "label": "g"}).json()
    assert s["exercise"]["number"] == "תרגיל 6" and s["station"]["title"]
    assert p["teacher"]["conclusion"] not in str(s) and "evidence" not in s["exercise"]
    for lid in [live["lesson"]["id"]]:                       # this tenant's library goes away with tmp_path
        appmod.LESSONS.pop(lid, None)
