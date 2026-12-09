"""docs/23, stage 2: the generic station model and the run engine."""
import copy

import pytest

from lab import brains, envelope, run
from lab.ingest import load_all, resolve
from lab import content
from lab.run.sources import SimSource


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def _engine(scenario_id="SC-LOAD-35", seed=None):
    clock = Clock()
    return run.RunEngine(run.sim(scenario_id, seed), clock), clock


def _mean(points, channel, a, b):
    vals = [p.values[channel] for p in points if a <= p.t <= b and isinstance(p.values.get(channel), (int, float))]
    return sum(vals) / len(vals)


def _role(role):
    return brains.role_channels(None, role)


# ---------------------------------------------------------------- calibration against the station's recordings

def test_the_model_reproduces_the_recorded_operating_points():
    """The truth layer at 50 Hz matches the station's own recordings (E01 and the load step of E03)."""
    recs = load_all(content.DATA)
    e01, e03 = recs["E01"], resolve(recs, "E03")
    st = brains.station()
    m = run.StationModel(st, {"frequency": 50, "load": "L1"})
    cur, spd, trq = _role("line_current")[0], _role("shaft_speed")[0], _role("shaft_torque")[0]
    for load, rec, k in [("L1", e01, 5), ("L2", e03, e03.duration - 2)]:
        op = m.operating_point({"frequency": 50, "load": load})
        assert op["line_current"] == pytest.approx(rec.samples[k].values[cur], rel=0.02)
        assert op["shaft_speed"] == pytest.approx(rec.samples[k].values[spd], rel=0.01)
        assert op["shaft_torque"] == pytest.approx(rec.samples[k].values[trq], rel=0.02)


def test_speeds_match_the_requirement_documents():
    """The documents' speeds (1,018 rpm at 35 Hz, 1,318 rpm at 45 Hz, same load) come out of the model."""
    m = run.StationModel(brains.station(), {"frequency": 35, "load": "L1"})
    assert m.operating_point({"frequency": 35, "load": "L1"})["shaft_speed"] == pytest.approx(1018, abs=1)
    assert m.operating_point({"frequency": 45, "load": "L1"})["shaft_speed"] == pytest.approx(1318, abs=1)


# ---------------------------------------------------------------- the run

def test_load_scenario_end_to_end_with_a_return_to_baseline():
    e, clock = _engine("SC-LOAD-35")
    cur = _role("line_current")[0]
    clock.t = 15
    e.mark("baseline_saved")
    clock.t = 40
    pts = e.samples()
    base, after = _mean(pts, cur, 10, 15), _mean(pts, cur, 30, 40)
    assert base == pytest.approx(0.73, abs=0.02) and after == pytest.approx(0.936, abs=0.02)
    assert [ev["text"] for ev in e.events()] == ["דרגת העומס שונתה"]
    e.apply({"load": "L1"}, log="בקשת תלמיד אושרה")
    clock.t = 60
    assert _mean(e.samples(), cur, 50, 60) == pytest.approx(base, abs=0.02)
    assert e.events()[-1]["origin"] == "student"


def test_a_late_test_still_settles_after_the_end_of_the_run():
    """A group that tests after the scenario's last second: the clock stops at the end, and the action runs the
    simulation on from there, so the verification window has data after the change."""
    e, clock = _engine("SC-LOAD-35")
    cur = _role("line_current")[0]
    clock.t = 15
    e.mark("baseline_saved")
    clock.t = 400                                  # long past the 120 s of the scenario
    assert e.now() == 120
    t = e.apply({"load": "L1"})
    assert t == 120 and e.now() == 120             # goes on from the end, not from the wall clock
    clock.t = 430
    assert e.now() == pytest.approx(150)
    assert _mean(e.samples(), cur, 140, 150) == pytest.approx(0.73, abs=0.02)


def test_frequency_scenario_moves_the_speed_not_the_current():
    e, clock = _engine("SC-FREQ-35-45")
    spd, cur = _role("shaft_speed")[0], _role("line_current")[0]
    clock.t = 15
    e.mark("baseline_saved")
    clock.t = 45
    pts = e.samples()
    assert _mean(pts, spd, 35, 45) == pytest.approx(1318, abs=4)
    assert _mean(pts, cur, 35, 45) == pytest.approx(_mean(pts, cur, 5, 15), abs=0.03)


def test_the_time_gate():
    e, clock = _engine()
    clock.t = 12.4
    pts = e.samples()
    assert pts[-1].t <= 12.4 and e.reveal(_role("line_current_reference")[0], 20) is None
    assert all(c not in pts[0].values for c in _role("line_current_reference"))      # instruments are not in the samples


def test_a_run_is_reproducible_from_seed_and_actions():
    def play():
        e, clock = _engine()
        clock.t = 15
        e.mark("baseline_saved")
        clock.t = 30
        e.apply({"load": "L1"})
        clock.t = 50
        return [(p.t, dict(p.values)) for p in e.samples()]
    assert play() == play()
    e2, c2 = _engine(seed=99)
    c2.t = 50
    assert [(p.t, dict(p.values)) for p in e2.samples()] != play()


def test_actions_are_checked_against_controls_and_the_envelope(monkeypatch):
    e, clock = _engine()
    assert e.check({"load": "L1"}) == []
    assert e.check({"load": "L9"}) and e.check({"frequency": 70}) and e.check({"altitude": 3})
    with pytest.raises(run.ActionError):
        e.apply({"load": "L9"})
    # The same envelope as the rest of the system: a tighter line-current rule rejects the heavier load.
    tight = [dict(r, max=0.8) if set(r.get("channels", [])) == set(_role("line_current")) else r for r in envelope.rules()]
    monkeypatch.setattr(envelope, "rules", lambda: tight)
    assert any("מעטפת" in r for r in e.check({"load": "L2"}))


# ---------------------------------------------------------------- generic faults (any station, any channel)

def _fault_source(events, dt=0.1):
    sc = copy.deepcopy(run.scenario("SC-LOAD-35"))
    sc.update(dt=dt, duration_s=30, events=events)
    return SimSource(brains.station(sc["station"]), sc)


def test_phase_loss_and_trip_as_generic_transforms():
    """Requirement document 3, as data: one conductor drops, the others rise, then the drive blocks."""
    cur = _role("line_current")
    src = _fault_source([{"id": "EV-PHASE", "when": {"at_s": 20.0},
                          "inject": {"zero": {"role": "line_current", "instance": "V"},
                                     "couple": {"role": "line_current", "instance": "V", "factor": 1.35}},
                          "then": {"after_s": 0.4, "set": {"drive": "blocked"}, "log": "היציאה נחסמה"}}])
    p = {round(x.t, 1): x for x in src.samples(0, 25)}
    u, v, w = cur
    assert p[18.0].values[v] == pytest.approx(0.73, abs=0.03)
    assert p[20.3].values[v] < 0.2 and p[20.3].values[u] > p[18.0].values[u] * 1.15
    assert p[24.0].values[u] < 0.05 and p[24.0].values[_role("drive_state")[0]] == "blocked"
    assert [c.log for c in src.events(0, 25) if c.log] == ["היציאה נחסמה"]


def test_sensor_bias_changes_only_the_reported_layer():
    """Requirement document 4, as data: the station's V channel reads +0.60 A, the instrument does not."""
    v = _role("line_current")[1]
    ref_v = next(c for c in _role("line_current_reference") if brains.station()["extra_channels"]
                 and any(x["key"] == c and x.get("instance") == "V" for x in brains.station()["extra_channels"]))
    src = _fault_source([{"id": "EV-BIAS", "when": {"at_s": 22.0}, "inject": {"offset": {"channel": v, "value": 0.6}}}], dt=1.0)
    pts = {x.t: x for x in src.samples(0, 30)}
    assert pts[26.0].values[v] == pytest.approx(pts[18.0].values[v] + 0.6, abs=0.04)
    assert src.reference(ref_v, 26.0) == pytest.approx(pts[18.0].values[v], abs=0.04)


def test_missing_stale_and_freeze():
    spd, cur = _role("shaft_speed")[0], _role("line_current")[0]
    src = _fault_source([{"id": "A", "when": {"at_s": 5.0}, "inject": {"missing": {"channel": cur, "for_s": 3}}},
                         {"id": "B", "when": {"at_s": 10.0}, "inject": {"stale": {"channel": spd}}}], dt=1.0)
    pts = {x.t: x for x in src.samples(0, 20)}
    assert pts[6.0].values[cur] is None and pts[6.0].quality[cur] == "missing"
    assert pts[9.0].quality[cur] == "ok"
    assert pts[15.0].quality[spd] == "stale" and pts[15.0].age[spd] == 5.0 and pts[15.0].values[spd] == pts[10.0].values[spd]


def test_faults_must_be_allowed_by_the_station():
    st = copy.deepcopy(brains.station())
    st["faults"]["allowed"] = ["offset"]
    sc = copy.deepcopy(run.scenario("SC-LOAD-35"))
    sc["events"] = [{"id": "X", "when": {"at_s": 1}, "inject": {"zero": {"role": "line_current"}}}]
    with pytest.raises(run.ModelError):
        SimSource(st, sc).samples(0, 3)


def test_the_teacher_starts_a_scripted_event():
    sc = copy.deepcopy(run.scenario("SC-LOAD-35"))
    sc["events"] = [{"id": "EV-T", "when": {"teacher_trigger": True}, "set": {"load": "L2"}, "log": "שינוי"}]
    clock = Clock()
    e = run.RunEngine(SimSource(brains.station(), sc), clock)
    assert e.teacher_events() == [{"id": "EV-T", "log": "שינוי"}]
    clock.t = 10
    e.trigger("EV-T")
    clock.t = 20
    assert e.events() and e.events()[0]["origin"] == "teacher"
    with pytest.raises(run.ActionError):
        e.trigger("EV-NONE")


def test_a_recording_on_the_same_interface():
    recs = load_all(content.DATA)
    src = run.RecordingSource(brains.station(), resolve(recs, "E03"))
    e = run.RunEngine(src, Clock())
    e.clock.t = 10
    pts = e.samples()
    cur = _role("line_current")[0]
    assert pts[3].values[cur] == recs["E03"].samples[3].values[cur] and pts[-1].t == 10
    assert e.check({"load": "L1"})          # a recording cannot change a control (no recorded branch yet)
