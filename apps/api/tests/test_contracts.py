"""docs/23, stage 1: content contracts, the component registry, and data instead of names in code."""
import shutil

import pytest
import yaml

from lab import brains, content, contracts, ingest, registry
from lab.flow import FlowSession
from lab.flow import teacher as flow_teacher

from helpers import Clock

ARCHETYPE = {
    "id": "A-TEST", "title": "בדיקה", "question": "מה גרם לשינוי?",
    "phases": {
        "prep": {"active": False},
        "task": {"active": True, "steps": [{"type": "choose_signals"}, {"type": "predict"}]},
        "baseline": {"active": True, "steps": [{"type": "capture", "config": {"kind": "window", "seconds": 5}}],
                     "advance_when": {"saved": "baseline", "stable": True}},
        "change": {"active": True, "steps": [{"type": "await_change"}, {"type": "capture"}]},
        "hypothesize": {"active": True, "steps": [{"type": "hypothesize"}],
                        "advance_when": {"all": [{"count": "hypotheses", "gte": 2}, {"has": "expectation", "for": "each_hypothesis"}]}},
        "test": {"active": True, "steps": [{"type": "plan_test"}, {"type": "run_test"}]},
        "verify": {"active": True, "steps": [{"type": "verify"}]},
        "conclude": {"active": True, "steps": [{"type": "conclude"}, {"type": "transfer"}]},
    },
    "tests_allowed": ["set_control"],
    "abilities": ["valid_measurements", "one_variable", "prediction_first", "conclusion_with_units"],
    "triggers": {"transition_point": {"move": "redirect_window", "text": "בחרו חלון של {window_s} שניות אחרי שהערכים יציבים."}},
}
SCENARIO = {"id": "SC-TEST", "station": "ST-MOT-VFD", "seed": 7, "duration_s": 60, "initial": {"frequency": 35, "load": "L1"},
            "events": [{"id": "EV-1", "when": {"after": "baseline_saved", "delay_s": 3}, "set": {"load": "L2"}, "log": "דרגת העומס שונתה"}]}
EXERCISE = {"id": "EXP-TEST", "archetype": "A-TEST", "station": "ST-MOT-VFD", "source": {"kind": "sim", "scenario": "SC-TEST"},
            "title": "שינוי בתדר קבוע", "signals": {"required": ["output_frequency", "line_current"], "suggested": ["shaft_speed"]},
            "actions": {"allow": ["set_control:load"]}}


@pytest.fixture
def content_dir(tmp_path, monkeypatch):
    """A private copy of the content dirs, so a test can add files without touching the repository."""
    dirs = {}
    for kind, d in contracts.DIRS.items():
        dirs[kind] = tmp_path / kind
        if d.exists():
            shutil.copytree(d, dirs[kind])
        else:
            dirs[kind].mkdir()
    monkeypatch.setattr(contracts, "DIRS", dirs)

    def put(kind, doc):
        (dirs[kind] / f"{doc['id']}.yaml").write_text(yaml.safe_dump(doc, allow_unicode=True), encoding="utf-8")
    return put


def test_all_content_meets_the_contracts():
    assert contracts.check_content() == []
    assert brains.problems() == []


def test_a_valid_archetype_exercise_and_scenario(content_dir):
    content_dir("archetype", ARCHETYPE)
    content_dir("scenario", SCENARIO)
    content_dir("exercise", EXERCISE)
    assert contracts.check_content() == []


@pytest.mark.parametrize("change,expect", [
    (lambda a: a["phases"]["task"]["steps"].append({"type": "teleport"}), "teleport"),
    (lambda a: a["phases"]["baseline"].update(advance_when={"magic": True}), "magic"),
    (lambda a: a.update(tests_allowed=["launch"]), "launch"),
    (lambda a: a.update(abilities=["valid_measurements"]), "abilities"),
    (lambda a: a["phases"].pop("verify"), "verify"),
    (lambda a: a.update(triggers={"sneeze": {"move": "x", "text": "y"}}), "sneeze"),
])
def test_an_archetype_may_use_only_registered_components(change, expect):
    a = yaml.safe_load(yaml.safe_dump(ARCHETYPE, allow_unicode=True))
    change(a)
    errors = contracts.validate("archetype", a)
    assert errors and any(expect in e for e in errors), errors


@pytest.mark.parametrize("change,expect", [
    (lambda x: x["signals"]["required"].append("warp_speed"), "warp_speed"),
    (lambda x: x["actions"]["allow"].append("reveal_source:clamp_meter"), "not allowed by archetype"),
    (lambda x: x["actions"].update(allow=["set_control:altitude"]), "altitude"),
    (lambda x: x.update(archetype="A-NONE"), "unknown archetype"),
    (lambda x: x["source"].update(scenario="SC-NONE"), "unknown scenario"),
])
def test_cross_references_of_an_exercise(content_dir, change, expect):
    content_dir("archetype", ARCHETYPE)
    content_dir("scenario", SCENARIO)
    x = yaml.safe_load(yaml.safe_dump(EXERCISE, allow_unicode=True))
    change(x)
    content_dir("exercise", x)
    problems = contracts.check_content()
    assert any(expect in p for p in problems), problems


def test_a_scenario_may_inject_only_faults_the_station_allows(content_dir):
    sc = {**SCENARIO, "events": [{"id": "EV-X", "when": {"teacher_trigger": True}, "inject": {"zero": {"role": "line_current"}}},
                                 {"id": "EV-Y", "when": {"at_s": 3}, "set": {"altitude": 2}}]}
    st = yaml.safe_load((contracts.DIRS["station"] / "ST-MOT-VFD.yaml").read_text(encoding="utf-8"))
    st["faults"]["allowed"] = ["offset"]
    content_dir("station", st)
    content_dir("scenario", sc)
    problems = contracts.check_content()
    assert any("injects fault zero" in p for p in problems) and any("altitude" in p for p in problems), problems


def test_the_registry_is_closed_and_versioned():
    kinds = {c["kind"] for c in registry.catalog()}
    assert {"step", "action", "predicate", "model", "fault", "ability_rule", "trigger", "widget"} <= kinds
    assert registry.versions("step", ["capture", "nonsense"]) == {"capture": 1}
    with pytest.raises(ValueError):
        registry.register("spell", "x", 1, "")


def test_file_formats_are_data(tmp_path, monkeypatch):
    fmt = {"id": "toy-csv", "fields": ["run", "t", "ts", "st", "origin", "temp_c"], "numeric": ["temp_c"],
           "run": "run", "time": "t", "timestamp": "ts", "station": "st", "origin": "origin", "require_bom": False}
    real = ingest.formats()
    monkeypatch.setattr(ingest, "formats", lambda: {**real, "toy-csv": fmt})
    f = tmp_path / "toy.csv"
    f.write_text("run,t,ts,st,origin,temp_c\nR1,0,2026-12-01T08:00:00Z,ST-HEATER,synthetic,21.5\nR1,1,2026-12-01T08:00:01Z,ST-HEATER,synthetic,\n")
    rec = ingest.load_csv(f).recordings["R1"]
    assert rec.station_id == "ST-HEATER" and rec.samples[0].values["temp_c"] == 21.5 and rec.samples[1].values["temp_c"] is None
    bad = tmp_path / "bad.csv"
    bad.write_text("a,b\n1,2\n")
    with pytest.raises(ingest.SchemaError):
        ingest.load_csv(bad)


def test_kinds_instead_of_codes():
    kn = brains.knowledge()
    none = brains.open_answer_code()
    assert kn["hypotheses"][none]["kind"] == "none" and brains.is_open_answer(none)
    assert all(brains.is_fault_story(h) for h, v in kn["hypotheses"].items() if v["kind"] == "fault")
    assert {brains.quality_misconception("missing"), brains.quality_misconception("stale")} == brains.quality_misconceptions()


def test_misconception_rules_live_in_brain_1(monkeypatch):
    """The teacher screen applies detect_if from the data; change the data, the result follows."""
    f = FlowSession("EXP-1", clock=Clock(1000.0), recordings=ingest.load_all(content.DATA))
    f.rec["signals"] = ["line_current"]                         # the frequency role was not chosen
    f.rec["hypotheses"].append({"items": [{"text": "התדר ירד", "expect": "x", "code": "H-FREQ"},
                                          {"text": "העומס עלה", "expect": "y", "code": "H-LOAD"}], "leading": 0, "t_run": 0, "at": 0})
    kn = brains.knowledge()
    rules = kn["misconceptions"]
    detected = [m for m, v in rules.items() if v.get("detect_if") == {"hypothesis": "H-FREQ", "role_not_open": "output_frequency"}]
    assert detected
    # the cause's confusions are left out, so only the detection rule can name it
    no_conf = {**kn, "hypotheses": {h: {k: x for k, x in v.items() if k != "confusions"} for h, v in kn["hypotheses"].items()}}
    monkeypatch.setattr(brains, "knowledge", lambda: no_conf)
    assert set(detected) <= set(flow_teacher.misconceptions(f))
    no_rule = {**no_conf, "misconceptions": {m: {k: x for k, x in v.items() if k != "detect_if"} for m, v in rules.items()}}
    monkeypatch.setattr(brains, "knowledge", lambda: no_rule)
    assert not set(detected) & set(flow_teacher.misconceptions(f))


def test_station_words_come_from_brain_2():
    st = brains.station()
    assert brains.default_station_type() == st["id"] and brains.describe_station()
    assert brains.station_type_of({}) == st["id"]
