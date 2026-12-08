"""docs/15: visible AI (item 7) and the assessment assistant (item 3), on inquiry groups.

The Claude path is tested with a scripted fake in place of the network call, so the same code runs the
moment a key is added. Every report also has a deterministic draft, used with no key and on any failure.
"""
from lab import assessor, brains, content
from lab.ai_provider import SimulatedProvider
from lab.flow import FlowSession
from lab.ingest import load_all
from lab.llm import Gateway
from lab.tutor import Tutor

from helpers import Clock, Fake

RECS = load_all(content.DATA)
SIGNALS = {"signals": ["output_frequency", "line_current", "load_command", "shaft_speed"], "reason": "נשווה תדר ועומס"}
GOOD = {"summary": "הקבוצה ביססה את המסקנה על מדידות.", "strengths": ["בחרה מדידה מכריעה"], "gaps": [],
        "aspect_notes": [], "comment_for_grade": "עבודה מבוססת מדידות.", "parent_explanation": "הקבוצה עבדה כמו מדענים.",
        "question_to_ask": "איזו מדידה הכי שכנעה אתכם?"}


def _done():
    """A group that ended, with a name of the class in its conclusion."""
    f = FlowSession("EXP-1", clock=Clock(1000.0), recordings=RECS)
    f.rec["conclusion"] = {"text": "דנה ראתה שהזרם עלה כשהעומס עלה"}
    f.rec["ended"] = "done"
    return f


# ---------------------------------------------------------------- item 7

def test_every_move_has_a_why_and_none_reveals_an_answer():
    leaks = {t for h in brains.knowledge()["hypotheses"].values() for t in h.get("leak_terms", [])}
    for move, m in brains.moves()["moves"].items():
        assert m["why"] and m["teacher"], move
        assert not any(t in m["why"] for t in leaks), move


def test_mentor_messages_carry_the_move_and_the_source():
    f = FlowSession("EXP-1", clock=Clock(1000.0), recordings=RECS)
    f.tutor = Tutor(Gateway(call=Fake({"text": "מה אתם רואים בגרף עכשיו?", "chips": []})))
    f.act("task", SIGNALS)
    m = f.rec["mentor"]
    assert m["source"] == "llm" and m["why"] and m["source_label"] != brains.explain("probe")["source_label"]
    f.act("ask", {"text": "מה זה מומנט?"})
    m = f.rec["mentor"]
    assert m["move"] == "definition" and m["source"] == "static" and m["source_label"] == "טקסט מאושר"
    f.clock.t += 60
    f.act("hint", {})
    assert f.rec["mentor"]["move"] == "hint" and f.rec["mentor"]["why"]


# ---------------------------------------------------------------- item 3

def test_group_facts_carry_no_names_and_the_draft_passes_its_validator():
    f = _done()
    facts = assessor.flow_facts(f, names=["דנה כהן"])
    assert "דנה" not in str(facts)
    d = assessor.draft_assess(facts)
    assert assessor.validate_report("assess", d, facts, ["דנה כהן"]) == []


def test_claude_path_assessment_is_used_when_it_passes_the_validator():
    fake = Fake(GOOD)
    res = assessor.flow_assessment(Gateway(call=fake), _done(), names=["דנה כהן"])
    assert res["source"] == "llm" and res["report"] == GOOD and res["source_label"] == "נוסח ע״י Claude"
    assert "דנה" not in fake.prompts[0]                       # no name reaches the model


def test_a_bad_assessment_is_retried_then_replaced_by_the_draft():
    bad = {**GOOD, "summary": "ציון 97 מתוך 100", "comment_for_grade": "דנה עבדה טוב.", "parent_explanation": "ok",
           "question_to_ask": "בלי שאלה"}
    fake = Fake(bad, bad)
    res = assessor.flow_assessment(Gateway(call=fake), _done(), names=["דנה כהן"])
    assert res["source"] == "draft" and res["source_label"] == "טיוטה אוטומטית מהמחוון" and len(fake.prompts) == 2
    kinds = {x.split(":")[0] for x in res["failures"]}
    assert {"name", "not_hebrew", "unknown_numbers", "must_end_with_question"} <= kinds


def test_a_network_failure_still_returns_the_draft():
    res = assessor.flow_assessment(Gateway(call=Fake(RuntimeError("timeout"))), _done())
    assert res["source"] == "draft" and res["report"]["question_to_ask"].endswith("?")


def test_simulated_provider_answers_every_report():
    gw = Gateway(provider=SimulatedProvider())
    detail = {"inquiry": [], "ability_mastery": []}
    for res in (assessor.flow_assessment(gw, _done()), assessor.student_report(gw, detail)):
        assert res["source"] == "llm" and res["source_label"] == "נוסח ע״י AI מדומה" and not res["failures"]
