"""docs/23, stage 6: genericity tests 1–2 and the generator v2.

1. A new exercise of an existing archetype, from a file only, runs to the end.
2. A new archetype made of existing components, from a file only, runs to the end.
3. The generator builds an exercise that passes every validator, enters the library and runs in a lesson.
No test here adds a line of code to the structure: content in, a finished exercise out.
"""
import copy
import shutil

import pytest
import yaml
from fastapi.testclient import TestClient

from lab import app as appmod, contracts, generator2, run
from lab.flow import loader
from lab.flow.student_sim import solve


@pytest.fixture
def content_copy(tmp_path, monkeypatch):
    dirs = {}
    for kind, d in contracts.DIRS.items():
        dirs[kind] = tmp_path / kind
        if d.exists():
            shutil.copytree(d, dirs[kind])
        else:
            dirs[kind].mkdir()
    monkeypatch.setattr(contracts, "DIRS", dirs)
    monkeypatch.setattr(generator2, "PROPOSALS", tmp_path / "proposals")
    loader.reload()

    def put(kind, doc):
        (dirs[kind] / f"{doc['id']}.yaml").write_text(yaml.safe_dump(doc, allow_unicode=True), encoding="utf-8")
        loader.reload()
    yield put
    loader.reload()


def test_1_a_new_exercise_from_a_file_only(content_copy):
    sc = copy.deepcopy(run.scenario("SC-FREQ-35-45"))
    sc.update(id="SC-T-FREQ-30", initial={"frequency": 30, "load": "L1"})
    sc["events"][0]["set"] = {"frequency": 40}
    content_copy("scenario", sc)
    content_copy("exercise", {
        "id": "EXP-T1", "archetype": "A-INTERVENE", "station": "ST-MOT-VFD", "status": "draft",
        "source": {"kind": "sim", "scenario": "SC-T-FREQ-30"}, "title": "ניסוי בדיקה · מהירות",
        "signals": {"required": ["shaft_torque", "shaft_speed"], "suggested": ["frequency_command", "output_frequency"]},
        "actions": {"allow": ["set_control:frequency", "set_control:load"]}, "acceptance": {"hold": ["shaft_torque"]},
        "hypotheses": {"codes": ["H-CMD", "H-LOAD", "H-FREQ"], "min_count": 2},
        "texts": {"task": "המהירות עשויה להשתנות."}, "key": {"cause": "H-CMD", "control": "frequency", "conclusion": "-"}})
    assert contracts.check_content() == []
    r = solve(loader.exercise("EXP-T1"))
    assert r["ended"] == "done" and r["verdict"] == "matches"
    assert solve(loader.exercise("EXP-T1"), wrong=True)["verdict"] != "matches"


def test_2_a_new_archetype_from_existing_components(content_copy):
    a = copy.deepcopy(loader.archetype("A-INTERVENE"))
    a["id"], a["title"] = "A-QUICK-TEST", "בדיקה מהירה"
    a["phases"]["hypothesize"] = {"active": False}                          # no written hypotheses
    a["phases"]["conclude"]["steps"] = [{"type": "conclude"}]               # no transfer question
    a["phases"]["conclude"]["advance_when"] = {"has": "conclusion"}
    a["abilities"] = ["valid_measurements", "one_variable", "prediction_first", "conclusion_with_units"]
    content_copy("archetype", a)
    ex = copy.deepcopy(loader.exercise("EXP-1"))
    ex.update(id="EXP-T2", archetype="A-QUICK-TEST")
    content_copy("exercise", ex)
    assert contracts.check_content() == []
    r = solve(loader.exercise("EXP-T2"))
    assert r["ended"] == "done" and "hypotheses.saved" not in r["log"] and "transfer" not in r["log"]


def test_3_the_generator_builds_a_valid_exercise_that_enters_the_library_and_a_lesson(content_copy):
    prop = generator2.generate("A-INTERVENE", "ST-MOT-VFD", "frequency", "G10")
    assert all(r["ok"] for r in prop["report"]), prop["report"]
    ex = prop["exercise"]
    assert ex["key"]["cause"] not in ex["title"] and "עשויה" in ex["texts"]["task"]
    generator2.save(prop)
    xid = generator2.accept(prop["id"])
    assert xid in loader.exercises() and contracts.check_content() == []
    t = TestClient(appmod.app)
    live = t.post("/api/teacher/lessons", json={"exercise_id": xid, "setup_ack": True, "safety_briefing": False}).json()
    v = TestClient(appmod.app).post("/api/join", json={"code": live["lesson"]["code"], "label": "קבוצה מחולל"}).json()
    assert v["kind"] == "flow" and v["exercise"]["title"] == ex["title"]
    assert t.get("/api/teacher/lessons").status_code == 200          # lists name any exercise, not only "EX-<n>"
    appmod.FLOWS.pop(v["id"], None)                                    # the exercise lives in a temporary folder
    appmod.LESSONS.pop(live["lesson"]["id"], None)


def test_a_proposal_that_fails_cannot_enter_the_library(content_copy):
    prop = generator2.generate("A-INTERVENE", "ST-MOT-VFD", "load")
    prop["report"][0]["ok"] = False
    generator2.save(prop)
    with pytest.raises(generator2.GeneratorError):
        generator2.accept(prop["id"])


def test_the_generator_refuses_what_it_cannot_build():
    with pytest.raises(generator2.GeneratorError):
        generator2.generate("A-INTERVENE", "ST-MOT-VFD", "altitude")


def test_generator_api(content_copy):
    t = TestClient(appmod.app)
    opts = t.get("/api/teacher/generator2/options").json()
    assert any(a["id"] == "A-INTERVENE" for a in opts["archetypes"]) and opts["stations"][0]["controls"]
    from lab.flow import archetypes            # only what the generator can build is offered
    assert all("set_control" in archetypes()[a["id"]].get("tests_allowed", []) for a in opts["archetypes"])
    p = t.post("/api/teacher/generator2", json={"archetype": "A-INTERVENE", "station": "ST-MOT-VFD", "control": "load"}).json()
    assert p["id"] in [x["id"] for x in t.get("/api/teacher/generator2/proposals").json()]
    assert t.post(f"/api/teacher/generator2/{p['id']}/accept").json()["exercise_id"] == p["id"]
    assert t.post("/api/teacher/generator2", json={"archetype": "A-INTERVENE", "station": "ST-MOT-VFD", "control": "x"}).status_code == 422


# ---------------------------------------------------------------- genericity test 3 (docs/23, stage 9)
def test_3b_a_second_station_runs_without_code():
    """ST-HEATER shares nothing with the motor: its own roles, channels, controls, `expr` model and
    envelope. Its exercise came out of the generator; it is valid, solvable and discriminating."""
    from lab import brains, envelope
    st = brains.station("ST-HEATER")
    assert not set(st["roles"]) & set(brains.station("ST-MOT-VFD")["roles"])
    ex = next(d for d in loader.exercises().values() if d["station"] == "ST-HEATER")
    assert ex["generated_by"]["station"] == "ST-HEATER"
    assert not [p for p in contracts.check_content() if "HEAT" in p or ex["id"] in p]
    r = solve(ex)
    assert r["ended"] == "done" and r["verdict"] == "matches"
    assert solve(ex, wrong=True)["verdict"] != "matches"
    assert {"R-HEAT-01", "R-MOT-01"} <= {r["id"] for r in envelope.rules()}       # each station's envelope


def test_3c_the_heater_in_the_generator_a_lesson_and_the_tablet(content_copy):
    from lab import run
    prop = generator2.generate("A-INTERVENE", "ST-HEATER", "power", "G10")
    assert all(r["ok"] for r in prop["report"]), prop["report"]
    generator2.save(prop)
    xid = generator2.accept(prop["id"])
    t = TestClient(appmod.app)
    st = t.get("/api/teacher/prep/stations").json()
    assert st[0]["station_type"] == "ST-MOT-VFD" and any(s["station_type"] == "ST-HEATER" and s["usable"] for s in st)
    live = t.post("/api/teacher/lessons", json={"exercise_id": xid, "setup_ack": True, "safety_briefing": False}).json()
    v = TestClient(appmod.app).post("/api/join", json={"code": live["lesson"]["code"], "label": "קבוצת חימום"}).json()
    names = {s["name"] for s in v["signals"]["available"]}
    assert {"טמפרטורת הלוח", "הספק בגוף החימום", "מצב המאוורר"} <= names and "מהירות ציר" not in names
    from lab import brains, tests_plan
    fan = next(a for a in tests_plan.actions_for(loader.exercise(xid), brains.station("ST-HEATER")) if a.get("control") == "fan")
    assert fan["values"] == ["on", "off"] and fan["labels"] == {"on": "פועל", "off": "כבוי"}
    appmod.FLOWS.pop(v["id"], None)
    appmod.LESSONS.pop(live["lesson"]["id"], None)


def test_3d_a_level_is_shown_by_its_name_and_a_fan_is_not_feminine():
    from lab import brains, measure
    st = brains.station("ST-HEATER")
    assert measure.value_text(st, "fan_cmd", "off") == "כבוי" and measure.value_text(st, "plate_t_c", 44.21) == "44.2 °C"
    assert generator2.generate("A-INTERVENE", "ST-HEATER", "fan")["scenario"]["events"][0]["log"] == "המאוורר שונה"
