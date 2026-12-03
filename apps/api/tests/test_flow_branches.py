"""docs/23, stage 9 (package d, part 1): recorded branches (docs/21, section 4.3) and the recording exercises
EX-01, EX-04 and EX-05 on the skeleton (EXP-R01, EXP-R04, EXP-R05).

Without a model, an action picks a recorded continuation: "control=value" -> {run, from_s} joins that run at
the moment of the action, {continue: true} keeps the same run going. An action with no branch is refused, and
the tablet offers only the values that have a branch.
"""
import pytest

from lab import content, contracts
from lab.flow import FlowError, FlowSession, exercises
from lab.flow.student_sim import solve
from lab.ingest import load_all
from lab.run import RecordingSource, RunEngine, ActionError
from lab import brains, tests_plan

REC = load_all(content.DATA)


class Clock:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t


def _engine(run="E03", branches=None):
    st = brains.station("ST-MOT-VFD")
    c = Clock()
    return RunEngine(RecordingSource(st, REC[run], branches=branches, recordings=REC), c), c


def test_a_branch_joins_another_recorded_run_at_the_moment_of_the_action():
    e, c = _engine(branches={"load=L1": {"run": "N02_50HZ", "from_s": 10}, "frequency=50": {"continue": True}})
    c.t += 20
    assert e.samples()[-1].values["speed_rpm"] < 1430                 # E03 after its load step
    assert e.check({"load": "L2"}) and e.check({"frequency": 40})     # no branch: refused, with a reason
    with pytest.raises(ActionError):
        e.apply({"frequency": 40})
    e.apply({"load": "L1"})
    c.t += 10
    pts = e.samples()
    assert pts[-1].values["speed_rpm"] > 1460 and pts[-1].t == 30.0   # N02_50HZ, from its second 10
    assert [p.t for p in pts] == [float(k) for k in range(31)]         # one time axis, no gap, no repeat
    assert e.source.duration == 20 + (REC["N02_50HZ"].duration - 10)
    assert e.state()["actions"] == [{"t": 20.0, "set": {"load": "L1"}, "by": "student", "log": None}]


def test_continue_keeps_the_same_run_and_a_restart_replays_the_branch():
    e, c = _engine(branches={"load=L1": {"run": "N02_50HZ", "from_s": 10}, "frequency=50": {"continue": True}})
    c.t += 20
    e.apply({"frequency": 50})
    c.t += 5
    assert e.samples()[-1].values["speed_rpm"] < 1430                 # nothing recorded changed
    e.apply({"load": "L1"})
    st = e.state()
    again, _ = _engine(branches={"load=L1": {"run": "N02_50HZ", "from_s": 10}, "frequency=50": {"continue": True}})
    again.clock = c
    again.restore(st)
    c.t += 8
    assert [p.values["speed_rpm"] for p in again.samples()] == [p.values["speed_rpm"] for p in e.samples()]


def test_the_tablet_offers_only_values_with_a_branch():
    ex = exercises()["EXP-R01"]
    acts = {a["ref"]: a for a in tests_plan.actions_for(ex, brains.station(ex["station"]))}
    assert acts["set_control:load"]["values"] == ["L1"] and acts["set_control:frequency"]["values"] == ["50"]
    assert acts["set_control:frequency"]["kind"] == "level" and acts["set_control:frequency"]["range"] is None


def _window(f, c, limit=60):
    n = len(f.rec["windows"])
    for _ in range(limit):
        c.t += 1
        now = f.engine.now()
        try:
            f.act("capture", {"t0": now - 5, "t1": now})
        except FlowError:
            continue
        if len(f.rec["windows"]) > n:
            return f.rec["windows"][-1]
    raise AssertionError("no stable window")


def test_ex01_on_the_skeleton_now_tests_by_an_action():
    c = Clock()
    f = FlowSession("EXP-R01", clock=c, recordings=REC)
    f.act("task", {"signals": ["output_frequency", "shaft_speed", "shaft_torque"], "reason": "נשווה תדר, מהירות ומומנט"})
    _window(f, c)
    f.act("predict", {"text": "המהירות תשתנה"})
    _window(f, c)
    f.act("hypotheses", {"items": [{"text": "העומס", "expect": "המומנט יעלה"}, {"text": "התדר", "expect": "התדר ירד"}], "leading": 0})
    assert f.phase == "test"
    plan = {"action": "set_control:load", "value": "L1", "hold": ["output_frequency"],
            "prediction": {"role": "shaft_speed", "expect": "baseline", "half_width": 8}, "change_mind": "אם המהירות לא תחזור"}
    f.act("plan", plan)
    card = f.rec["plans"][-1]["card"]
    assert not [i for i in card if i.get("channel") == "load_cmd"]      # not recorded: not on the card
    f.act("confirm", {})
    _window(f, c)
    assert f.rec["verdicts"][-1]["verdict"] == "matches"


@pytest.mark.parametrize("xid", ["EXP-R01", "EXP-R04", "EXP-R05"])
def test_the_recording_exercises_are_valid_solvable_and_discriminate(xid):
    assert not [p for p in contracts.check_content() if xid in p]
    ex = exercises()[xid]
    assert solve(ex, recordings=REC)["ended"] == "done"
    assert solve(ex, recordings=REC, wrong=True)["verdict"] != "matches"


def test_a_branch_must_name_a_control_and_a_continuation():
    import copy
    loaded = {k: contracts._load_dir(k) for k in contracts.DIRS}
    path, ex = loaded["exercise"]["EXP-R05"]
    ex = copy.deepcopy(ex)
    ex["source"]["branches"] = {"speed=3": {"run": "N02_50HZ"}, "frequency=40": {}}
    loaded["exercise"]["EXP-R05"] = (path, ex)
    probs = [p for p in contracts.check_docs(loaded) if "EXP-R05" in p]
    assert any("speed=3" in p for p in probs) and any("frequency=40" in p for p in probs)
