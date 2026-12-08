"""Improvement plan L8, U3: the lesson's closing time and its extension, and the simple display for every group."""
from fastapi.testclient import TestClient

from lab import app as appmod

import helpers


def _group(**opts):
    t = TestClient(appmod.app)
    live = helpers.lesson(t, safety_briefing=False, **opts)
    g, s = helpers.join(live["lesson"]["code"], "קבוצה 1")
    return t, g, live["lesson"]["id"], s["id"]


def test_simple_display_reaches_every_group_of_the_lesson():
    t, _, lid, sid = _group(simple_view=True)
    assert appmod.FLOWS[sid].simple is True and t.get(f"/api/teacher/lessons/{lid}").json()["cards"][0]["simple"] is True
    _, _, _, sid = _group()
    assert appmod.FLOWS[sid].simple is False


def test_closing_warning_and_extension():
    t, g, lid, sid = _group()
    live = t.get(f"/api/teacher/lessons/{lid}").json()
    assert live["closes_in_s"] > 3 * 3600
    assert t.post(f"/api/teacher/lessons/{lid}/extend").json()["closes_in_s"] > live["closes_in_s"] + 3000
