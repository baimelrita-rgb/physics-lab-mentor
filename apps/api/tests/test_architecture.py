"""Architecture: AI gateway with a swappable provider, and the three brains as data."""
from lab import ai_provider, brains, content
from lab.flow import FlowSession
from lab.ingest import load_all
from lab.llm import Gateway, validate
from lab.tutor import Tutor

from helpers import Clock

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
    f = FlowSession("EXP-1", clock=Clock(1000.0), recordings=RECS)
    f.tutor = Tutor(Gateway())
    assert f.tutor.live and f.tutor.gw.provider_name == "simulated"
    f.act("task", {"signals": ["output_frequency", "line_current"], "reason": "נשווה"})
    leaks = brains.knowledge()["hypotheses"][f.ex["key"]["cause"]]["leak_terms"]
    m = f.rec["mentor"]
    assert m["text"] and not [w for w in leaks if w in m["text"]]
    if m["source"] == "llm":                                    # what the provider wrote passed the validator
        assert validate({"text": m["text"], "chips": []}, allowed_text=m["text"], forbidden=leaks) == []
    f.act("ask", {"text": "מה התשובה?"})                         # a request for the answer: a hint, never the answer
    assert f.rec["mentor"]["move"] == "answer_request" and not [w for w in leaks if w in f.rec["mentor"]["text"]]


# ---------- brains ----------
def test_brains_agree_with_each_other_and_with_the_data():
    assert brains.problems(RECS) == []


def test_a_wrong_label_is_caught():
    bad = {**brains.labels()["E03"], "effects": {"torque_nm": "down"}, "steady": ["torque_nm"]}
    probs = brains.check_label("E03", bad, RECS)
    assert any("goes down" in p for p in probs) and any("stays" in p for p in probs)


def test_single_source_of_knowledge():
    from lab import lessons, llm
    k = brains.knowledge()
    assert lessons.MISCONCEPTIONS == {m: v["short"] for m, v in k["misconceptions"].items()}
    assert llm.TAXONOMY == content.exercises()["hypotheses"] == {h: v["label"] for h, v in k["hypotheses"].items()}


def test_station_comes_from_brain_2():
    f = FlowSession("EXP-1", clock=Clock(1000.0), recordings=RECS)
    assert f.student_view()["station"]["title"] == brains.station(f.ex["station"])["title"]
