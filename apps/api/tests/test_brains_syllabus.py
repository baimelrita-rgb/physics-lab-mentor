"""docs/19: brain 1's syllabus layer. One retrieval point (brains.for_level) serves the tablet, the fixed
texts and the Claude prompts, so a lesson's level decides what is shown and what the mentor may say."""
import pytest
from fastapi.testclient import TestClient

from lab import app as appmod, brains, content
from lab.flow import FlowSession
from lab.ingest import load_all
from lab.llm import Gateway
from lab.tutor import Tutor

from helpers import Clock, Fake

RECS = load_all(content.DATA)


def test_the_brains_and_the_syllabus_agree():
    assert brains.problems() == []


def test_every_level_has_a_style_for_the_mentor():
    for l in brains.levels():
        assert l["style"]["max_sentences"] >= 1 and l["style"]["vocabulary"], l["id"]


@pytest.mark.parametrize("grade,units,want", [("ט׳", None, "G9"), ("י״א", 5, "G11-5"), ("י״ב", 3, "G12-3"), ("ג׳", None, "G10")])
def test_level_of_grade_and_units(grade, units, want):
    assert brains.level_of(grade, units) == want


def test_a_young_level_gets_its_own_card_and_the_formula_behind_the_i():
    g9 = brains.for_level("G9", ["K-01"])["cards"]["K-01"]
    g10 = brains.for_level("G10", ["K-01"])["cards"]["K-01"]
    assert g9["body"] != g10["body"] and "סינכרונית" not in g9["body"]
    assert g9["formula_mode"] == "tip" and g10["formula_mode"] == "card"


def test_a_version_below_the_default_level_does_not_carry_up():
    base = brains.knowledge()["cards"]["K-02"]["body"]
    assert brains.for_level("G10", ["K-02"])["cards"]["K-02"]["body"] == base
    assert brains.for_level("G11-3", ["K-02"])["cards"]["K-02"]["body"] == base


def test_a_higher_version_is_used_from_its_level_up():
    v = brains.knowledge()["cards"]["K-01"]["by_level"]["G11-5"]["body"]
    assert brains.for_level("G11-5", ["K-01"])["cards"]["K-01"]["body"] == v
    assert brains.for_level("G12-5", ["K-01"])["cards"]["K-01"]["body"] == v


def test_facts_grow_with_the_level_and_never_hold_a_leak_term():
    small, big = brains.facts_for(["K-01"], "G9"), brains.facts_for(["K-01"], "G12-5")
    assert set(small) < set(big)
    leaks = {t for k in content.answer_key().values() for t in k.get("leak_terms", [])}
    assert not any(t in f for f in big for t in leaks)


def test_concepts_outside_the_level_are_left_out():
    g9 = {c["id"] for c in brains.for_level("G9")["concepts"]}
    assert "C-EVIDENCE-INDEP" not in g9 and "C-EVIDENCE-INDEP" in {c["id"] for c in brains.for_level("G12-5")["concepts"]}


def test_the_mentor_prompt_carries_the_level_and_its_style():
    f = FlowSession("EXP-1", clock=Clock(1000.0), recordings=RECS, level="G9")
    fake = Fake({"text": "מה אתם רואים בגרף?", "chips": []})
    f.tutor = Tutor(Gateway(call=fake))
    f.act("task", {"signals": ["output_frequency", "line_current"], "reason": "נשווה"})
    sent = fake.prompts[-1]
    lv = brains.level("G9")
    assert lv["label"] in sent and str(lv["style"]["max_sentences"]) in sent
    assert brains.knowledge()["cards"]["K-01"]["facts"][3]["text"] not in sent      # a 5-unit fact stays out


def test_a_lesson_keeps_its_level_and_passes_it_to_the_groups():
    t = TestClient(appmod.app)
    assert t.post("/api/teacher/lessons", json={"exercise_id": "EXP-1", "level": "G99", "setup_ack": True}).status_code == 422
    live = t.post("/api/teacher/lessons", json={"exercise_id": "EXP-1", "level": "G9", "simple_view": True, "setup_ack": True}).json()
    fid = TestClient(appmod.app).post("/api/join", json={"code": live["lesson"]["code"], "label": "קבוצה ט"}).json()["id"]
    assert appmod.FLOWS[fid].level == "G9" and appmod.FLOWS[fid].simple
    lv = t.get("/api/teacher/levels").json()
    assert lv["default"] in [l["id"] for l in lv["levels"]]
    ex = {e["id"]: e for e in t.get("/api/teacher/exercises").json()}
    assert "G9" in ex["EXP-R01"]["levels_ok"] and "G9" not in ex["EXP-R04"]["levels_ok"]   # the replaced exercises' cards
    appmod.FLOWS.pop(fid, None)
