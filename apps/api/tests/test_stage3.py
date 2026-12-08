"""Stage 3: the mentor's phrasing through the gateway, the validator and the safe fallback, on an inquiry group.
Claude is replaced by a scripted fake."""
from lab import brains, content
from lab.flow import FlowSession
from lab.ingest import load_all
from lab.llm import Gateway, validate
from lab.tutor import Tutor

from helpers import Clock, Fake

RECS = load_all(content.DATA)
SIGNALS = {"signals": ["output_frequency", "line_current", "load_command", "shaft_speed"], "reason": "נשווה תדר ועומס"}


def with_tutor(*outs):
    fake = Fake(*outs)
    f = FlowSession("EXP-1", clock=Clock(1000.0), recordings=RECS)
    f.tutor = Tutor(Gateway(call=fake))
    return f, fake


def _approved_after_task(f) -> str:
    """The text the next phase says when no model is used."""
    plain = FlowSession("EXP-1", clock=Clock(1000.0), recordings=RECS)
    plain.act("task", SIGNALS)
    return plain.rec["mentor"]["text"]


# ---------- validator ----------
ALLOWED = "קריאה ששמרתם: תדר בפועל בשנייה 20 = 50 Hz"


def test_validator_accepts_good_text():
    assert validate({"text": "בשנייה 20 התדר היה 50 Hz. מה זה אומר על ההשערה?", "chips": []},
                    allowed_text=ALLOWED, forbidden=["תוספת עומס"]) == []


def test_validator_catches_each_rule():
    v = lambda t: validate({"text": t, "chips": []}, allowed_text=ALLOWED, forbidden=["תוספת עומס"])
    assert "must_end_with_question" in v("התדר נשאר 50 Hz.")
    assert any(f.startswith("reveals") for f in v("זו תוספת עומס, נכון?"))
    assert any(f.startswith("unknown_numbers") for f in v("המומנט עלה ל־1.55, נכון?"))
    assert any(f.startswith("physical_instruction") for f in v("סובבו את הכפתור. מה קרה?"))
    assert "too_many_sentences" in v("א. ב. ג?")
    assert validate("not a dict", allowed_text="", forbidden=[]) == ["schema"]


# ---------- the mentor of an inquiry group ----------
def test_the_phase_prompt_phrased_by_the_model():
    f, fake = with_tutor({"text": "מה אתם רואים בגרף עכשיו?", "chips": []})
    f.act("task", SIGNALS)
    assert f.rec["mentor"]["text"] == "מה אתם רואים בגרף עכשיו?"
    said = [e for e in f.rec["log"] if e["type"] == "mentor.said"][-1]
    assert said["source"] == "llm" and len(fake.prompts) == 1


def test_leaking_output_retried_then_falls_back_to_approved():
    leak_word = brains.knowledge()["hypotheses"]["H-LOAD"]["leak_terms"][0]
    leak = {"text": f"זה {leak_word}. מה עוד?", "chips": []}
    f, fake = with_tutor(leak, leak)
    f.act("task", SIGNALS)
    assert f.rec["mentor"]["text"] == _approved_after_task(f)
    assert len(fake.prompts) == 2 and "נפסל בבדיקה" in fake.prompts[1]
    assert [e for e in f.rec["log"] if e["type"] == "mentor.said"][-1]["source"] == "static"


def test_llm_error_falls_back_without_breaking():
    f, _ = with_tutor(TimeoutError("slow"))
    f.act("task", SIGNALS)
    assert f.rec["mentor"]["text"] == _approved_after_task(f)


def test_circuit_breaker_opens_after_three_failures():
    gw = Gateway(call=Fake(*[RuntimeError("down")] * 3))
    for _ in range(3):
        f = FlowSession("EXP-1", clock=Clock(1000.0), recordings=RECS)
        f.tutor = Tutor(gw)
        f.act("task", SIGNALS)
    assert gw.available is False


def test_prompt_never_contains_answer_or_teacher_data():
    f, fake = with_tutor()
    f.act("task", SIGNALS)
    f.clock.t += 15
    f.act("capture", {"t0": 9, "t1": 14})
    f.act("predict", {"text": "אם העומס יעלה הזרם יעלה"})
    blob = "\n".join(fake.prompts)
    assert fake.prompts
    key = f.ex["key"]
    secrets = [key.get("conclusion", ""), "teacher_", "answer_key",
               *brains.knowledge()["hypotheses"][key["cause"]].get("leak_terms", [])]
    for secret in filter(None, secrets):
        assert secret not in blob, secret


def test_real_gateway_off_without_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    assert Gateway().available is False
    assert Tutor().live is False
