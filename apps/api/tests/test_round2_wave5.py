"""Improvement plan round 2, wave 5: the tablet, the content and the language (docs/17)."""
import pytest

from lab import content
from lab.flow import FlowSession

from helpers import Clock


def test_the_groups_question_is_shown_with_the_answer(recs):
    f = FlowSession("EXP-1", clock=Clock(), recordings=recs)
    f.act("ask", {"text": "מה זה מומנט?"})
    f.act("ask", {"text": "לא הבנתי"})
    chat = f.student_view()["chat"]
    assert [m["q"] for m in chat] == ["מה זה מומנט?", "לא הבנתי"] and all(m["a"] for m in chat)


def test_card_two_says_what_p_is_and_the_rule_for_our_motor():
    k01 = content.exercises()["knowledge_cards"]["K-01"]
    assert "p = 4" in k01["formula_note"] and "\n" in k01["formula"]
    assert "30 כפול התדר" in k01["body"] and "30 כפול התדר" in k01["simple"]


@pytest.mark.parametrize("q,intent", [
    ("شو يعني تردد", "definition"), ("что такое момент", "language"), ("מה עוד נשאר לי לעשות?", "confusion"),
    ("לא יודע", "confusion"), ("מה לכתוב פה", "confusion"), ("למה המהירות ירדה?", None), ("what is torque", "definition"),
])
def test_the_mentors_fixed_layer_understands_students(q, intent):
    """Round 3 (docs/18): these went to the teacher as 'off topic'."""
    from lab import dictionary
    assert dictionary.intent_of(q) == intent


def test_an_arabic_question_gets_the_word_in_arabic():
    from lab import dictionary
    r = dictionary.reply("شو يعني تردد", "EVIDENCE", [])
    assert "تردد" in r["text"] and "הרץ" in r["text"]


def test_no_back_to_the_graph_before_there_is_one():
    from lab import dictionary
    assert dictionary.reply("מה זה מומנט?", "THEORY", [])["chips"] == []
