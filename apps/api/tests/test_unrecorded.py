"""REQ-S-04, REQ-E-02, REQ-M-08: a signal a recording does not have stays on the list, marked; choosing it says
"not recorded" (or "no command was logged", which is not "it did not change") and the choice goes back to the group."""
import pytest

from lab.flow import FlowError, FlowSession, teacher as ft
from tests.test_flow import RECS


def _rec(xid="EXP-R02"):
    return FlowSession(xid, recordings=RECS)


def test_an_unrecorded_signal_is_listed_and_marked():
    f = _rec()
    av = {s["role"]: s for s in f.student_view()["signals"]["available"]}
    assert av["load_command"]["channels"] == [] and av["load_command"]["unrecorded"].startswith("לא נרשמה הוראה")
    assert "זה לא אומר שהערך לא השתנה" in av["load_command"]["unrecorded"]
    assert av["drive_state"]["unrecorded"].startswith("הערוץ לא הוקלט")
    assert not av["line_current"].get("unrecorded")


def test_choosing_it_explains_and_gives_the_choice_back():
    f = _rec()
    with pytest.raises(FlowError) as e:
        f.act("task", {"signals": ["line_current", "drive_state"], "reason": "נבדוק את מצב הווסת"})
    assert e.value.reasons[0].startswith("הערוץ לא הוקלט") and "בחרו אות אחר" in e.value.reasons[-1]
    assert f.rec["signals"] == [] and f.phase == "task"                    # nothing was saved
    assert any("לא נמצא בהקלטה" in (x.get("text") or "") for x in ft.detail(f)["timeline"])
    f.act("task", {"signals": ["line_current"], "reason": "נשווה את הזרם"})
    assert f.rec["signals"] == ["line_current"]


def test_a_simulation_has_no_unrecorded_signals():
    f = FlowSession("EXP-1", recordings=RECS)
    assert not any(s.get("unrecorded") for s in f.student_view()["signals"]["available"])


def test_a_command_channel_is_marked_as_an_instruction():
    """REQ-E-02: the requested frequency is what was asked of the drive; the actual frequency is a measurement."""
    f = FlowSession("EXP-2", recordings=RECS)
    av = {s["role"]: s for s in f.student_view()["signals"]["available"]}
    assert av["frequency_command"]["channels"][0]["source"] == "command"
    assert av["output_frequency"]["channels"][0]["source"] == "station"
