"""docs/23, stage 10, package D: the numeric extension question (plan L10) on the skeleton.

The question is in the exercise and its answer in the exercise's key. It appears only after the group ended,
the screen never gets the answer, a right answer is kept, and there are three tries.
"""
import pytest

from lab import contracts
from lab.flow import FlowError, FlowSession
from tests.test_flow import RECS, Clock


def _ended(xid="EXP-R01"):
    f = FlowSession(xid, clock=Clock(), recordings=RECS)
    assert f.student_view()["extension"] is None                       # not before the end
    with pytest.raises(FlowError):
        f.act("extension", {"value": 2.2})
    f.act("end_open", {"missing": "עוד מדידה של המומנט"})
    return f


def test_three_tries_and_a_right_answer_is_kept():
    f = _ended()
    e = f.student_view()["extension"]
    assert e["question"].endswith("?") and e["unit"] == "%" and e["answered"] is None
    assert "2.2" not in str(f.student_view())                          # the answer never reaches the screen
    with pytest.raises(FlowError):
        f.act("extension", {"value": "1e309"})
    f.act("extension", {"value": 9})
    f.act("extension", {"value": "8,5"})
    assert f.student_view()["extension"]["answered"] == {"value": 8.5, "correct": False, "tries": 2, "left": 1}
    f.act("extension", {"value": 2.3})
    assert f.rec["extension"]["correct"]
    f.act("extension", {"value": 7})                                    # a right answer is not overwritten
    assert f.rec["extension"]["value"] == 2.3
    assert any(e["type"] == "extension" for e in f.rec["log"])


def test_no_tries_left():
    f = _ended("EXP-R05")
    for v in (1, 2, 3):
        f.act("extension", {"value": v})
    assert f.rec["extension"]["left"] == 0
    with pytest.raises(FlowError):
        f.act("extension", {"value": 4.4})


def test_an_exercise_without_one_and_the_contract():
    f = _ended("EXP-1")
    assert f.student_view()["extension"] is None
    assert not [e for e in contracts.check_content() if "extension" in e]
    loaded = {k: contracts._load_dir(k) for k in contracts.DIRS}
    p, ex = loaded["exercise"]["EXP-R01"]
    loaded["exercise"]["EXP-R01"] = (p, {**ex, "key": {"cause": "H-LOAD"}})          # a question with no answer
    assert any("extension" in e for e in contracts.check_docs(loaded))
