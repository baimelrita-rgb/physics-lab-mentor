"""docs/15: visible AI (item 7), the assessment assistant (item 3) and the personal wrap-up (item 5).

The Claude path is tested with a scripted fake in place of the network call, so the same code runs the
moment a key is added. Every report also has a deterministic draft, used with no key and on any failure.
"""
import json

from fastapi.testclient import TestClient

from lab import app as appmod, assessor, brains, content
from lab.llm import Gateway
from lab.tutor import Tutor
from test_stage1 import _to_evidence, recs  # noqa: F401
from test_stage3 import Fake


def _closed(recs, tutor=None):
    s, clock = _to_evidence(recs)
    s.tutor = tutor
    s.open_channel("f_drive_hz", "same")
    s.open_channel("torque_nm", "up")
    ids = [s.add_reading("f_drive_hz", 5)["id"], s.add_reading("f_drive_hz", 20)["id"],
           s.add_reading("torque_nm", 20)["id"]]
    s.advance()
    s.submit_reason("דנה ראתה שהתדר נשאר 50 והמומנט עלה", ids)
    clock.t = 40
    s.add_reading("torque_nm", 30)
    s.advance()
    s.submit_exit("כן, ההחלקה גדלה כשהעומס עולה")
    return s


# ---------------------------------------------------------------- item 7

def test_every_move_has_a_why_and_none_reveals_an_answer():
    leaks = {t for k in content.answer_key().values() for t in k.get("leak_terms", [])}
    for move, m in brains.moves()["moves"].items():
        assert m["why"] and m["teacher"], move
        assert not any(t in m["why"] for t in leaks), move


def test_replies_hints_and_feedback_carry_the_move_and_the_source(recs):
    s, clock = _to_evidence(recs)
    s.tutor = Tutor(Gateway(call=Fake({"text": "מה ראיתם בגרף?", "chips": ["נבדוק ערוץ"]})))
    s.request_hint()
    v = s.student_view()
    assert v["hints"]["why"][0]["move"] == "hint" and v["hints"]["why"][0]["source"] == "llm"
    s.ask("מה זה מומנט?")
    v = s.student_view()
    assert v["mentor_reply"]["move"] == "definition" and v["mentor_reply"]["source_label"] == "טקסט מאושר"
    s.ask("מה התשובה?")                                       # the fake classifier is unsure: "unclear"
    assert s.student_view()["mentor_reply"]["move"] == brains.INTENT_MOVE[s.asks[-1]["intent"]]


def test_reason_feedback_explains_the_move(recs):
    s = _closed(recs)
    assert s.feedback["move"] == "confirm" and s.feedback["why"]


# ---------------------------------------------------------------- item 3

def test_group_facts_carry_no_names_and_the_draft_follows_the_rubric(recs):
    s = _closed(recs)
    f = assessor.group_facts(s, names=["דנה כהן"])
    assert "דנה" not in json.dumps(f, ensure_ascii=False)
    d = assessor.draft_assess(f)
    assert assessor.validate_report("assess", d, f, ["דנה כהן"]) == []
    assert [n["suggested_score"] for n in d["aspect_notes"]] == [r["score"] for r in f["rubric"] if r["score"] is not None]


def test_the_draft_passes_its_own_validator_at_every_stage(recs):
    s, clock = _to_evidence(recs)
    for st in (s, _closed(recs)):
        f = assessor.group_facts(st)
        for kind, draft in (("assess", assessor.draft_assess(f)), ("reflection", assessor.draft_reflection(f))):
            assert assessor.validate_report(kind, draft, f, []) == [], (st.state, kind)


def test_claude_path_assessment_is_used_when_it_passes_the_validator(recs):
    s = _closed(recs)
    good = {"summary": "הקבוצה ביססה את המסקנה על מדידות.", "strengths": ["בחרה ערוץ מכריע"], "gaps": [],
            "aspect_notes": [{"aspect": "איכות ראיה", "suggested_score": 2, "agree_with_rubric": True, "note": "קריאות לפני ואחרי"}],
            "comment_for_grade": "עבודה מבוססת ראיות.", "parent_explanation": "הקבוצה עבדה כמו מדענים.",
            "question_to_ask": "איזו קריאה הכי שכנעה אתכם?"}
    fake = Fake(good)
    res = assessor.group_assessment(Gateway(call=fake), s, names=["דנה כהן"])
    assert res["source"] == "llm" and res["report"] == good
    assert "דנה" not in fake.prompts[0]                       # no name reaches the model


def test_a_bad_assessment_is_retried_then_replaced_by_the_draft(recs):
    s = _closed(recs)
    bad = {"summary": "ציון 97 מתוך 100", "strengths": [], "gaps": [], "aspect_notes": [
        {"aspect": "איכות ראיה", "suggested_score": 5, "agree_with_rubric": False, "note": "x"}],
        "comment_for_grade": "דנה עבדה טוב.", "parent_explanation": "ok", "question_to_ask": "בלי שאלה"}
    res = assessor.group_assessment(Gateway(call=Fake(bad, bad)), s, names=["דנה כהן"])
    assert res["source"] == "draft" and res["source_label"] == "טיוטה אוטומטית מהמחוון"
    assert {"aspect_score", "name", "not_hebrew"} <= {f.split(":")[0] for f in res["failures"]}
    assert any(f.startswith("unknown_numbers") for f in res["failures"])


def test_a_network_failure_still_returns_the_draft(recs):
    s = _closed(recs)
    res = assessor.group_assessment(Gateway(call=Fake(RuntimeError("timeout"))), s)
    assert res["source"] == "draft" and res["report"]["question_to_ask"].endswith("?")


def test_simulated_provider_answers_every_report(monkeypatch, recs):
    from lab.ai_provider import SimulatedProvider
    gw = Gateway(provider=SimulatedProvider())
    s = _closed(recs)
    for res in (assessor.group_assessment(gw, s), assessor.reflection(gw, s)):
        assert res["source"] == "llm" and res["source_label"] == "נוסח ע״י AI מדומה" and not res["failures"]


def test_assist_endpoints_for_the_teacher():
    t = TestClient(appmod.app)
    live = t.post("/api/teacher/lessons", json={"exercise_id": "EX-01", "setup_ack": True, "safety_briefing": False}).json()
    g = TestClient(appmod.app)
    sid = g.post("/api/join", json={"code": live["lesson"]["code"], "label": "קבוצה 1"}).json()["id"]
    r = t.get(f"/api/teacher/sessions/{sid}/assist").json()
    assert r["source"] == "draft" and r["report"]["question_to_ask"].endswith("?")   # AI_PROVIDER=off in tests


# ---------------------------------------------------------------- item 5

def test_reflection_written_once_after_the_exercise(recs):
    s = _closed(recs)
    s.tutor = Tutor(Gateway(call=Fake(
        {"did_well": "שמרתם קריאות לפני ואחרי.", "improve": "בפעם הבאה פתחו ערוץ לפני רמז.", "reflect_question": "מה הייתם בודקים קודם?"})))
    r = s.write_reflection(["דנה כהן"])
    assert r["source"] == "llm"
    assert s.write_reflection() is r                         # kept: the tablet polls, the model is called once
    v = s.student_view()["reflection"]
    assert v["report"]["reflect_question"].endswith("?") and "failures" not in v


def test_reflection_without_a_model_uses_the_data_texts(recs):
    s = _closed(recs)
    r = s.write_reflection()
    texts = assessor.texts()
    assert r["source"] == "draft" and r["report"]["did_well"] in texts["did_well_by"].values()   # round 3: from what the group did
