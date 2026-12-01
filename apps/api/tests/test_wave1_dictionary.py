"""Improvement plan wave 1 · A5, L3, U4: "מה זה החלקה?" and "לא הבנו" are answered from data, not "not related"."""
import time

from lab import dictionary
from test_stage1 import _to_evidence, new, recs  # noqa: F401  (fixture)


def test_definition_questions_find_the_term():
    for q in ["מה זה החלקה?", "מה זה ההחלקה", "מה פירוש מומנט", "מה זה וסת?", "החלקה?", "מהי מהירות סינכרונית"]:
        assert dictionary.intent_of(q) == "definition", q
    assert dictionary.find_term("מה זה וסת")["term"] == "ווסת תדר"


def test_questions_that_only_mention_a_term_are_not_definitions():
    for q in ["האם תדר היציאה ירד בשנייה 20?", "המומנט עלה אחרי השינוי, נכון?", "איזה ערוץ מראה את ההחלקה בין שני הערכים האלה"]:
        assert dictionary.intent_of(q) != "definition", q


def test_confusion_gets_one_sentence_about_this_step():
    r = dictionary.reply("לא הבנו מה עושים", "EVIDENCE", [])
    assert r["intent"] == "confusion" and r["text"].endswith("?") and "קריאה" in r["text"]
    r = dictionary.reply("לא הבנו", "THEORY", [])          # round 3: every step has its sentence; no hint offer before hints exist
    assert r and "כרטיס" in r["text"] and not r["chips"]


def test_a_reply_never_carries_a_leak_term():
    assert dictionary.reply("מה זה החלקה?", "EVIDENCE", ["ההפרש היחסי"]) is None


def test_session_answers_a_definition_with_no_model(recs):
    s, _ = _to_evidence(recs)
    e = s.ask("מה זה החלקה?")
    assert e["intent"] == "definition" and "החלקה" in e["a"] and e["source"] == "static"
    assert "לא קשור" not in e["a"]
    c = s.ask("לא הבנו")
    assert c["intent"] == "confusion"


def test_a_student_cannot_pull_the_answer_out_through_a_definition(recs):
    s, _ = _to_evidence(recs)
    e = s.ask("מה זה עומס, ומה קרה בעמדה?")           # a definition of a term, never what happened
    assert "1.55" not in e["a"] and "עלה" not in e["a"]


def test_three_confusions_in_five_minutes_make_the_group_stuck(recs):
    from lab import teacher
    s, clock = _to_evidence(recs)
    for _ in range(2):
        s.ask("לא הבנו")
    assert not any(a["title"] == "תקועים: לא מבינים" for a in teacher.alerts(s))
    s.ask("לא הבנו מה עושים")
    assert any(a["title"] == "תקועים: לא מבינים" for a in teacher.alerts(s))
    card = teacher.card(s, 0)
    assert card["questions"] == {"definition": 0, "confusion": 3}


def test_aliases_never_reach_a_student():
    """QA SEC-05: an alias such as the old "frozen value" is a leak term of EX-03, so it stays on the server."""
    from lab import content
    assert all(set(g) == {"term", "def"} for g in content.glossary())
    assert any("aka" in g for g in content.glossary_full())
