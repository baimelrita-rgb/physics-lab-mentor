"""docs/19: brain 1's syllabus layer. One retrieval point (brains.for_level) serves the tablet, the fixed
texts and the Claude prompts, so a lesson's level decides what is shown and what the mentor may say."""
import json

import pytest
from fastapi.testclient import TestClient

from lab import app as appmod, brains, content
from lab.llm import Gateway
from lab.tutor import Tutor
from test_stage1 import _to_evidence, new, recs  # noqa: F401
from test_stage3 import Fake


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


def test_the_tablet_shows_the_card_for_the_lesson_level_without_facts(recs):
    s, _ = new(recs)
    s.level = "G9"
    cards = s.student_view()["exercise"]["cards"]
    k01 = next(c for c in cards if c["id"] == "K-01")
    assert k01["body"] == brains.knowledge()["cards"]["K-01"]["by_level"]["G9"]["body"]
    assert "facts" not in json.dumps(cards) and "by_level" not in json.dumps(cards)


def test_the_mentor_prompt_carries_the_level_style_and_facts(recs):
    s, _ = _to_evidence(recs)
    s.level = "G9"
    fake = Fake({"text": "מה ראיתם בגרף?", "chips": []})
    s.tutor = Tutor(Gateway(call=fake))
    s.request_hint()
    sent = fake.prompts[-1]
    assert "ט׳" in sent and "30 כפול התדר" in sent
    assert brains.knowledge()["cards"]["K-01"]["facts"][3]["text"] not in sent      # a 5-unit fact stays out


def test_a_lesson_keeps_its_level_and_passes_it_to_the_groups():
    t = TestClient(appmod.app)
    assert t.post("/api/teacher/lessons", json={"exercise_id": "EX-01", "level": "G99"}).status_code == 422
    live = t.post("/api/teacher/lessons", json={"exercise_id": "EX-01", "level": "G9", "simple_view": True}).json()
    sid = TestClient(appmod.app).post("/api/join", json={"code": live["lesson"]["code"], "label": "קבוצה ט"}).json()["id"]
    assert appmod.SESSIONS[sid].level == "G9" and appmod.SESSIONS[sid].simple
    lv = t.get("/api/teacher/levels").json()
    assert lv["default"] in [l["id"] for l in lv["levels"]]
    ex = {e["id"]: e for e in t.get("/api/teacher/exercises").json()}
    assert "G9" in ex["EXP-R01"]["levels_ok"] and "G9" not in ex["EXP-R04"]["levels_ok"]   # the replaced exercises' cards


def test_the_comprehension_question_speaks_the_level(recs):
    s, _ = new(recs)
    s.level = "G9"
    q = s.student_view()["exercise"]["check"]
    assert "סינכרונית" not in q["question"] and q["choices"] == s.ex["check"]["choices"]
    s.level = "G10"
    assert s.student_view()["exercise"]["check"]["question"] == s.ex["check"]["question"]
    assert "by_level" not in json.dumps(s.student_view()["exercise"]["check"])
