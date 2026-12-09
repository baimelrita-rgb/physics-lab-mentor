"""Decision (Dec 2026): the students set the station up before the run, and the teacher approves it.
The checklist is brain 2's station_check; the expected values come from the run's starting point."""
import pytest

from lab.flow import FlowError, FlowSession, teacher as ft
from tests.test_flow import RECS, Clock


def _flow(on=True):
    c = Clock()
    return FlowSession("EXP-1", clock=c, recordings=RECS, modules={"station_check": on, "safety_briefing": False}), c


def _readings(f, off=0.0):
    return {it["id"]: it["expected"] + off for it in f.station_items()}


def test_the_run_waits_for_the_group_setup_and_the_teacher_approval():
    f, c = _flow()
    items = f.student_view()["station_setup"]["items"]
    assert len(items) >= 3 and all(isinstance(i["expected"], (int, float)) and i["display"] for i in items)
    assert f.engine.holding                         # held until approved
    with pytest.raises(FlowError) as e:
        f.act("task", {"signals": ["shaft_speed"], "reason": "x"})
    assert "הכינו את העמדה" in e.value.reasons[0]
    with pytest.raises(FlowError):
        f.act("station_ready", {"readings": {}})      # every display has to be read
    f.act("station_ready", {"readings": _readings(f)})
    card = ft.card(f, 0)
    assert card["station"]["state"] == "sent" and all(r["match"] for r in card["station"]["readings"])
    assert any(a["kind"] == "station" for a in card["alerts"])
    with pytest.raises(FlowError) as e:
        f.act("task", {"signals": ["shaft_speed"], "reason": "x"})
    assert "מחכים לאישור המורה" in e.value.reasons[0]
    ft.act(f, "station_approve", {})
    assert ft.card(f, 0)["station"]["state"] == "approved" and f.student_view()["station_setup"] is None
    assert f.engine.holding == _flow(on=False)[0].engine.holding   # the phase decides again
    assert any("אישר/ה את הכנת העמדה" in (x.get("text") or "") for x in ft.detail(f)["timeline"])


def test_the_teacher_returns_a_setup_that_does_not_match():
    f, c = _flow()
    f.act("station_ready", {"readings": _readings(f, off=50)})
    card = ft.card(f, 0)
    assert not any(r["match"] for r in card["station"]["readings"])
    assert "לא תואם" in next(a for a in card["alerts"] if a["kind"] == "station")["text"]
    ft.act(f, "station_return", {"text": "הבלם לא מכוון"})
    v = f.student_view()["station_setup"]
    assert not v["sent"] and v["returned"] == "הבלם לא מכוון"
    f.act("station_ready", {"readings": _readings(f)})
    ft.act(f, "station_approve", {})
    assert not f.station_pending()


def test_off_by_default_without_a_live_station():
    f, _ = FlowSession("EXP-1", clock=Clock(), recordings=RECS), None
    assert f.station_items() == [] and f.student_view()["station_setup"] is None
    with pytest.raises(FlowError):
        f.act("station_ready", {"readings": {}})


def test_the_setup_survives_a_restart():
    f, c = _flow()
    f.act("station_ready", {"readings": _readings(f)})
    g = FlowSession.from_doc(f.to_doc(), RECS, clock=c)
    assert g.station_pending() and ft.card(g, 0)["station"]["state"] == "sent"


def test_with_the_safety_briefing_first_then_the_setup():
    c = Clock()
    f = FlowSession("EXP-1", clock=c, recordings=RECS, modules={"station_check": True, "safety_briefing": True})
    v = f.student_view()
    assert v["briefing"] and v["station_setup"] is None          # the briefing comes first
    f.act("safety_ack", {})
    assert f.student_view()["station_setup"]["items"]
    f.act("station_ready", {"readings": _readings(f)})
    ft.act(f, "station_approve", {})
    assert not f.station_pending() and not f.briefing_pending()
