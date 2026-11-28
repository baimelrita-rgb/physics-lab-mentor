"""UI plan wave 3: drawn prediction."""
from lab import content
from lab.ingest import load_all, resolve
from lab.session import GuardError, Session


def _predict_session():
    s = Session("EX-01", resolve(load_all(content.DATA), "E03"))
    s.answer_theory(s.key["check_answer"]); s.advance()
    return s


def test_sketch_sets_direction_and_is_kept():
    s = _predict_session()
    ch = s.ex["predict"]["channels"][0]
    stop = s.ex["stop_s"]
    s.submit_prediction({}, "", {ch: [[0, 0.8], [stop - 2, 0.8], [stop + 3, 0.3], [s.recording.duration, 0.3]]})
    assert s.prediction["directions"][ch] == "down"
    assert len(s.prediction["sketch"][ch]) == 4
    assert s.student_view()["prediction"]["sketch"][ch][0] == [0.0, 0.8]


def test_explicit_direction_wins_and_bad_points_are_dropped():
    s = _predict_session()
    ch = s.ex["predict"]["channels"][0]
    s.submit_prediction({ch: "same"}, "", {ch: [[0, 0.9], [5, 0.1], [-3, 0.5], [1, 7], ["x", 1]], "not-a-channel": [[0, 0], [1, 1]]})
    assert s.prediction["directions"][ch] == "same"
    assert s.prediction["sketch"] == {ch: [[0.0, 0.9], [5.0, 0.1]]}


def test_empty_prediction_still_refused():
    s = _predict_session()
    try:
        s.submit_prediction({}, "", {})
    except GuardError:
        return
    raise AssertionError("empty prediction accepted")


def test_summary_only_when_closed():
    s = _predict_session()
    assert s.summary() is None


def test_glossary_never_contains_a_leak_term():
    terms = [w for k, v in content.answer_key().items() if k.startswith("EX-") for w in v.get("leak_terms", [])]
    text = " ".join(f"{g['term']} {g['def']}" for g in content.glossary())
    assert not [w for w in terms if w in text]
