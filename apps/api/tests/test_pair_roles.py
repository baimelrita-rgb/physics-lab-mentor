"""REQ-W-01: work in pairs with roles (operator of the screen, recorder of prediction and evidence), and a swap
of roles before the verification measurement."""
import pytest
from fastapi.testclient import TestClient

from lab import app as appmod
from lab.flow import FlowError, teacher as ft
from tests.helpers import join, lesson
from tests.test_flow import HYPS, PLAN, _flow, _to_hypotheses, _verify


def test_a_pair_swaps_roles_before_the_verification():
    f, c = _flow()
    f.members = ["s1", "s2"]
    assert f.student_view()["roles"]["operator"] == "s1" and f.student_view()["roles"]["recorder"] == "s2"
    _to_hypotheses(f, c)
    f.act("hypotheses", HYPS)
    f.act("plan", PLAN)
    f.act("confirm", {})
    assert f.phase == "verify" and f.student_view()["roles"]["swap_due"]
    assert {"ok": False, "text": "החלפתם תפקידים לפני מדידת האימות"} in f.needs()
    with pytest.raises(FlowError) as e:
        _verify(f, c)
    assert "החליפו תפקידים" in e.value.reasons[0]
    assert not ft.card(f, 0)["roles"]["swapped"]
    f.act("swap_roles", {})
    v = f.student_view()["roles"]
    assert v["operator"] == "s2" and v["recorder"] == "s1" and not v["swap_due"] and v["swaps"] == 1
    _verify(f, c, wait=0)
    assert f.phase != "verify"
    assert ft.card(f, 0)["roles"]["swapped"]
    assert any(x.get("text") == "החליפו תפקידים (מפעיל/ה ומתעד/ת)" for x in ft.detail(f)["timeline"])


def test_a_swap_early_in_the_exercise_does_not_count_for_the_verification():
    f, c = _flow()
    f.members = ["s1", "s2"]
    f.act("swap_roles", {})                       # before any test plan
    _to_hypotheses(f, c)
    f.act("hypotheses", HYPS)
    f.act("plan", PLAN)
    f.act("confirm", {})
    assert f.student_view()["roles"]["swap_due"]


def test_one_student_or_the_module_off_means_no_roles():
    f, c = _flow()
    f.members = ["s1"]
    assert f.student_view()["roles"] is None
    with pytest.raises(FlowError):
        f.act("swap_roles", {})
    f.members = ["s1", "s2"]
    f.modules["pair_roles"] = False
    _to_hypotheses(f, c)
    f.act("hypotheses", HYPS)
    f.act("plan", PLAN)
    f.act("confirm", {})
    _verify(f, c)                                  # no swap asked
    assert f.phase != "verify"


def test_the_tablet_sees_the_names_and_the_record_keeps_ids():
    t = TestClient(appmod.app)
    ids = [s["id"] for s in t.post("/api/teacher/roster", json={"class_name": "ז׳1", "names": ["נועה כ.", "עומר ל."]}).json()["students"]]
    code = lesson(t, class_name="ז׳1")["lesson"]["code"]
    tab, v = join(code, "קבוצה א", ids)
    r = tab.get(f"/api/flows/{v['id']}").json()["roles"]
    assert (r["operator_name"], r["recorder_name"]) == ("נועה כ.", "עומר ל.")
    r = tab.post(f"/api/flows/{v['id']}/swap_roles", json={}).json()["roles"]
    assert (r["operator_name"], r["recorder_name"]) == ("עומר ל.", "נועה כ.")
    assert "נועה" not in str(appmod.FLOWS[v["id"]].rec)
