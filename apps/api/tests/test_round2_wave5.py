"""Improvement plan round 2, wave 5: the tablet, the content and the language (docs/17)."""
import json

import pytest

from lab import content, editor
from lab.session import GuardError
from test_stage1 import _to_evidence, new, recs  # noqa: F401


def test_screen_state_survives_a_refresh(recs):
    s, clock = new(recs)
    s.save_ui("safety", [True, True, False])
    s.save_ui("cards", [True, True, False]); s.save_ui("card", 1)
    s.save_ui("predict", {"dirs": {"speed_rpm": "down"}, "text": ""})
    v = s.student_view()
    assert v["ui"]["safety"] == [True, True, False] and v["ui"]["card"] == 1 and v["ui"]["predict"]["dirs"]["speed_rpm"] == "down"
    with pytest.raises(GuardError):
        s.save_ui("anything", 1)
    with pytest.raises(GuardError):
        s.save_ui("predict", {"text": "x" * 3000})


def test_the_groups_question_is_shown_with_the_answer(recs):
    s, clock = _to_evidence(recs)
    s.ask("מה זה מומנט?")
    s.ask("לא הבנתי")
    chat = s.student_view()["chat"]
    assert [m["q"] for m in chat] == ["מה זה מומנט?", "לא הבנתי"] and all(m["a"] for m in chat)


def test_after_two_wrong_answers_the_way_to_the_answer_is_shown_not_the_answer(recs):
    s, clock = new(recs)
    key = s.key["check_answer"]
    wrong = [k for k in range(3) if k != key]
    assert s.student_view()["exercise"]["check"]["explain"] is None
    s.answer_theory(wrong[0]); s.answer_theory(wrong[1])
    explain = s.student_view()["exercise"]["check"]["explain"]
    choices = s.ex["check"]["choices"]
    assert explain and choices[key] not in explain


def test_card_two_says_what_p_is_and_the_rule_for_our_motor():
    k01 = content.exercises()["knowledge_cards"]["K-01"]
    assert "p = 4" in k01["formula_note"] and "\n" in k01["formula"]
    assert "30 כפול התדר" in k01["body"] and "30 כפול התדר" in k01["simple"]


def test_the_tablet_never_gets_the_exercise_goal(recs):
    for ex in ("EX-01", "EX-05"):
        s, clock = new(recs, ex)
        v = s.student_view()
        assert "goal" not in v["exercise"]
        assert s.ex["goal"] not in json.dumps(v, ensure_ascii=False)


def test_prediction_prompts_do_not_name_the_change():
    exs = content.exercises()["exercises"]
    assert "העומס עולה" not in exs["EX-04"]["predict"]["prompt"]
    assert "בתדר אחר" not in exs["EX-05"]["predict"]["prompt"]
    for e in exs:
        assert not editor.validate(e, exs[e], content.answer_key()[e]), e


def test_student_texts_speak_to_the_group_in_plural():
    exs = content.exercises()["exercises"]
    singular = ("בחר ", "השווה ", "הסבר בעזרת", "חשב ", "הערכתך", "לדעתך")
    for e, x in exs.items():
        for t in x["hints"] + [x["exit_question"], x["predict"]["prompt"]]:
            assert not any(w in t for w in singular), (e, t)


def test_extension_has_three_tries_and_keeps_a_right_answer(recs):
    s, clock = new(recs)
    s.state = "CLOSED"
    with pytest.raises(GuardError):
        s.submit_extension(float("inf"))
    s.submit_extension(9); s.submit_extension(8)
    assert s.extension_answer["left"] == 1
    s.submit_extension(2.2)
    assert s.extension_answer["correct"]
    s.submit_extension(0.1)                       # does not overwrite the right answer
    assert s.extension_answer["correct"]
