"""docs/23, stage 3: windows, snapshots, the comparison table, matching readings, the student's range."""
import copy

import pytest

from lab import brains, measure, run
from lab.run.sources import SimSource

ST = brains.station()


def _role(role):
    return brains.role_channels(None, role)


CUR, SPD, FREQ = _role("line_current")[0], _role("shaft_speed")[0], _role("output_frequency")[0]


def _run_load():
    """SC-LOAD-35: baseline at 15 s, the load rises at 18 s."""
    class Clock:
        t = 0.0
        def __call__(self):
            return self.t
    c = Clock()
    e = run.RunEngine(run.sim("SC-LOAD-35"), c)
    c.t = 15
    e.mark("baseline_saved")
    c.t = 60
    return e, e.samples(), [ev["t"] for ev in e.events("teacher")]


def test_a_stable_baseline_window_with_mean_and_spread():
    e, pts, changes = _run_load()
    w = measure.window(ST, pts, [CUR, SPD, FREQ], 10, 15, changes, role="baseline")
    assert w.stable and not w.reasons
    assert w.channels[CUR].mean == pytest.approx(0.73, abs=0.02) and w.channels[CUR].sd < 0.03
    assert w.channels[SPD].unit == measure.channel_meta(ST, SPD)["unit"] != ""          # unit carried from brain 2


def test_a_window_right_after_a_change_is_refused_with_the_reason():
    e, pts, changes = _run_load()
    w = measure.window(ST, pts, [CUR, SPD], 19, 24, changes)
    assert not w.stable and any("אחרי שינוי" in r or "עוד משתנים" in r for r in w.reasons)
    w2 = measure.window(ST, pts, [CUR, SPD], 15, 20, changes)
    assert not w2.stable and any("בתוך החלון" in r for r in w2.reasons)
    good = measure.window(ST, pts, [CUR, SPD], 30, 35, changes, role="change")
    assert good.stable and good.channels[CUR].mean == pytest.approx(0.936, abs=0.02)


def test_too_short_missing_and_stale_windows():
    sc = copy.deepcopy(run.scenario("SC-LOAD-35"))
    sc.update(duration_s=40, events=[{"id": "M", "when": {"at_s": 10}, "inject": {"missing": {"channel": CUR, "for_s": 2}}},
                                     {"id": "S", "when": {"at_s": 25}, "inject": {"stale": {"channel": SPD}}}])
    pts = SimSource(ST, sc).samples(0, 40)
    assert any("קצר" in r for r in measure.window(ST, pts, [CUR], 2, 4).reasons)
    assert any("חסרה" in r for r in measure.window(ST, pts, [CUR], 8, 13).reasons)
    assert any("ישן" in r for r in measure.window(ST, pts, [SPD], 30, 35).reasons)


def test_the_live_indicator():
    e, pts, changes = _run_load()
    assert measure.stable_now(ST, pts, [CUR], 3.0)["label"] == "ממתין להתייצבות"
    assert measure.stable_now(ST, pts, [CUR], 14.0, change_times=changes)["label"] == "חלון יציב"
    assert measure.stable_now(ST, pts, [CUR, SPD], 20.0, change_times=changes)["stable"] is False


def test_a_snapshot_takes_every_channel_from_one_sample():
    e, pts, _ = _run_load()
    s = measure.snapshot(ST, pts, _role("line_current"), 20.4, label="שינוי ראשון")
    assert s.t == 20.0 and set(s.values) == set(_role("line_current")) and s.label == "שינוי ראשון"
    assert all(v["unit"] == "A" for v in s.values.values())


def test_the_comparison_table_has_differences_with_units():
    e, pts, changes = _run_load()
    rows = [measure.window(ST, pts, [CUR, SPD], 10, 15, changes, role="בסיס"),
            measure.window(ST, pts, [CUR, SPD], 30, 35, changes, role="אחרי שינוי")]
    t = measure.table(ST, rows, [CUR, SPD])
    assert t[0]["label"] == "בסיס" and t[0]["cells"][0]["diff"] is None and t[0]["when"] == "10–15"
    cur_diff = t[1]["cells"][0]
    assert cur_diff["diff"] == pytest.approx(0.2, abs=0.03) and cur_diff["diff_text"].startswith("+") and cur_diff["diff_text"].endswith("A")
    assert t[1]["cells"][1]["diff_text"].startswith("-")


def test_two_readings_must_match_to_be_compared():
    u, v = _role("line_current")[0], _role("line_current")[1]
    ref_v = next(c["key"] for c in ST["extra_channels"] if c.get("source") == "reference" and c.get("instance") == "V")
    assert measure.match(ST, {"channel": v, "t": 26}, {"channel": ref_v, "t": 26}) == []
    reasons = measure.match(ST, {"channel": u, "t": 26}, {"channel": ref_v, "t": 18})
    assert any("מופעים שונים" in r for r in reasons) and any("רגעים שונים" in r for r in reasons)
    assert any("גדלים שונים" in r for r in measure.match(ST, {"channel": SPD, "t": 1}, {"channel": ref_v, "t": 1}))


def test_the_range_a_student_sets_is_checked_against_the_noise():
    assert measure.tolerance(ST, CUR, 0.005)["verdict"] == "too_narrow"
    assert measure.tolerance(ST, CUR, 0.10, expected_change=0.2)["verdict"] == "too_wide"
    assert measure.tolerance(ST, CUR, 0.05, expected_change=0.2)["ok"]
