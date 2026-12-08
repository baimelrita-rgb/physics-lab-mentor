"""Improvement plan wave 1 · A5, L3, U4: "מה זה החלקה?" and "לא הבנו" are answered from data, not "not related"."""
from lab import content, dictionary
from lab.flow import FlowSession
from lab.ingest import load_all

from helpers import Clock

RECS = load_all(content.DATA)


def _group(xid="EXP-1"):
    return FlowSession(xid, clock=Clock(1000.0), recordings=RECS)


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


def test_a_group_s_definition_question_is_answered_with_no_model():
    f = _group()
    f.act("ask", {"text": "מה זה החלקה?"})
    m = f.rec["mentor"]
    assert m["move"] == "definition" and "החלקה" in m["text"] and "לא קשור" not in m["text"]
    f.act("ask", {"text": "לא הבנו"})
    assert f.rec["mentor"]["move"] == "confusion"


def test_a_student_cannot_pull_the_answer_out_through_a_definition():
    f = _group()
    f.act("ask", {"text": "מה זה עומס, ומה קרה בעמדה?"})       # a definition of a term, never what happened
    from lab import brains
    leaks = brains.knowledge()["hypotheses"][f.ex["key"]["cause"]].get("leak_terms", [])
    text = f.rec["mentor"]["text"]
    assert "עלה" not in text and not any(t in text for t in leaks)


def test_aliases_never_reach_a_student():
    """QA SEC-05: an alias such as the old "frozen value" is a leak term of EX-03, so it stays on the server."""
    from lab import content
    assert all(set(g) == {"term", "def"} for g in content.glossary())
    assert any("aka" in g for g in content.glossary_full())
