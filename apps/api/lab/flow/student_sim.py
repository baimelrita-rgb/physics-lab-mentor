"""A simulated group that works any inquiry exercise through the real flow (docs/21, section 7: solvability).

It knows nothing of a station: it reads the exercise's key (which control was the cause), picks signals,
waits for stable windows the way a careful group does, writes hypotheses with the phrases of brain 1,
plans the test that returns the cause to its baseline, and concludes with numbers from its own table.
`wrong=True` plays a group that tests the wrong explanation: a good exercise must not verify that one.
Used by the content checks (brains.problems), by the generator's validators and by the tests.
"""
from __future__ import annotations

from .. import brains, measure
from .session import FlowError, FlowSession


class Clock:
    def __init__(self, t: float = 1_000_000.0):
        self.t = t

    def __call__(self) -> float:
        return self.t


def _phrase(code: str) -> str:
    h = brains.knowledge()["hypotheses"].get(code) or {}
    return (h.get("phrases") or [h.get("label", code)])[0]


def _capture(f: FlowSession, c: Clock, role_phase: str, limit_s: float = 90.0) -> bool:
    """Wait (run time) and try a window ending now, until the phase moves on or time runs out."""
    waited = 0.0
    saved = len(f.rec["windows"])
    while f.phase == role_phase and not f.rec["ended"] and waited <= limit_s and len(f.rec["windows"]) == saved:
        c.t += 1.0 / max(f.engine.speed, 1e-6)
        waited += 1.0
        now = f.engine.now()
        if now < f.window_s:
            continue
        try:
            f.act("capture", {"t0": now - f.window_s, "t1": now})
        except FlowError:
            continue
    return len(f.rec["windows"]) > saved


def _stat(w: dict, ch: str):
    s = (w.get("channels") or {}).get(ch)
    return None if s is None else s.get("mean")


def solve(ex: dict, *, scenario: dict | None = None, recordings: dict | None = None, wrong: bool = False,
          archetype: dict | None = None, station: dict | None = None) -> dict:
    """Run the exercise; returns {ended, verdict, phase, reasons, log}."""
    c = Clock()
    docs = {"exercise": ex, **({"scenario": scenario} if scenario else {}),
            **({"archetype": archetype} if archetype else {}), **({"station": station} if station else {})}
    f = FlowSession(ex["id"], clock=c, recordings=recordings or {}, docs=docs)
    st = f.station
    out = {"ended": None, "verdict": None, "phase": None, "reasons": []}
    try:
        if "task" in f.active_phases():
            f.act("task", {"signals": f.required_signals() + f.suggested_signals(), "reason": "נשווה בין האותות כדי לדעת מה השתנה"})
        if "baseline" in f.active_phases():
            _capture(f, c, "baseline")
            if f.phase == "baseline":
                f.act("predict", {"text": "אנחנו מצפים שהערכים ישתנו אחרי השינוי"})
        if "change" in f.active_phases():
            if not _capture(f, c, "change"):
                out["reasons"].append("לא נמצא חלון יציב אחרי השינוי")
        key = ex.get("key") or {}
        cause = key.get("cause")
        codes = list((ex.get("hypotheses") or {}).get("codes", []))
        wrong_code = next((h for h in codes if h != cause and brains.hypothesis_kind(h) == "change"), None)
        if "hypothesize" in f.active_phases() and f.phase == "hypothesize":
            first, second = (wrong_code, cause) if wrong else (cause, wrong_code)
            items = [{"text": _phrase(h), "expect": "נראה שינוי באות הזה בזמן השינוי"} for h in (first, second) if h]
            if len(items) < 2:
                items.append({"text": "משהו אחר השתנה", "expect": "נראה שינוי באות אחר"})
            f.act("hypotheses", {"items": items, "leading": 0})
        base, change = f.window_by_role("baseline"), f.window_by_role("change")
        actions = {a["ref"]: a for a in __import__("lab.tests_plan", fromlist=["x"]).actions_for(ex, st)}
        # the role that moved most (relative to its stable band) is what the test predicts
        best, best_score = None, 0.0
        for r in f.rec["signals"]:
            ch = (st["roles"].get(r) or [None])[0]
            if not ch or measure.channel_meta(st, ch).get("kind") != "continuous":
                continue
            b, a = _stat(base or {}, ch), _stat(change or {}, ch)
            if not isinstance(b, (int, float)) or not isinstance(a, (int, float)):
                continue
            band = float(measure.sensor(st, ch).get("stable_band") or 1e-6)
            if abs(a - b) / band > best_score:
                best, best_score = (r, ch, b, a), abs(a - b) / band
        if best is None:
            out["reasons"].append("אף אות לא השתנה בין הבסיס לנקודת ההשוואה")
            raise FlowError(out["reasons"])
        role, ch, b, a = best
        hold = []
        for r in f.rec["signals"]:
            hc = (st["roles"].get(r) or [None])[0]
            hb, ha = _stat(base or {}, hc), _stat(change or {}, hc)
            if r != role and hb is not None and hb == ha or (isinstance(hb, (int, float)) and isinstance(ha, (int, float))
                                                             and abs(ha - hb) <= float(measure.sensor(st, hc).get("stable_band") or 0)):
                hold.append(r)
        control = key.get("control")
        if wrong:
            other = next((x for x in actions.values() if x["type"] == "set_control" and x["control"] != control), None)
            control = other["control"] if other else None
        if control:
            ref = f"set_control:{control}"
            if ref not in actions:
                raise FlowError([f"הפעולה {ref} לא מותרת בתרגיל"])
            init = (f.engine.source.sc.get("initial") or {}).get(control) if hasattr(f.engine.source, "sc") else None
            plan = {"action": ref, "value": init, "expect": "baseline"}
            hold = [r for r in hold if r != actions[ref].get("role")]
        else:
            plan = {"action": next(iter(actions)), "expect": "change"}
        noise = float(measure.sensor(st, ch).get("noise") or 0.0)
        res = float(measure.sensor(st, ch).get("resolution") or 0.0)
        half = max(3 * noise, 2 * res, abs(a - b) / 5)
        if half >= abs(a - b) / 2:
            half = abs(a - b) / 2.5
        f.act("plan", {"action": plan["action"], "value": plan.get("value"), "hold": hold,
                       "prediction": {"role": role, "expect": plan["expect"], "half_width": half},
                       "change_mind": "אם הערך לא יחזור לטווח שקבענו, נחפש הסבר אחר"})
        f.act("confirm", {})
        _capture(f, c, "verify")
        verdict = f.rec["verdicts"][-1]["verdict"] if f.rec["verdicts"] else None
        out["verdict"] = verdict
        if verdict == "matches" and "conclude" in f.active_phases():
            rows = [w["role"] for w in f.rec["windows"]]
            unit = measure.channel_meta(st, ch)["unit"]
            text = (f"ב{f.role_name(role)} הערך השתנה מ־{b:.2f} {unit} ל־{a:.2f} {unit} בזמן השינוי, "
                    f"ואחרי הבדיקה חזר לטווח שקבענו סביב {b:.2f} {unit}, ולכן ההסבר המוביל נתמך")
            f.act("conclude", {"text": text, "rows": rows})
            f.act("transfer", {"text": "נשנה רק דבר אחד בכל פעם, נשאיר את השאר קבוע ונשווה חלונות יציבים לבסיס"})
    except FlowError as e:
        out["reasons"] += e.reasons
    out["ended"], out["phase"] = f.rec["ended"], f.phase
    out["log"] = [x["type"] for x in f.rec["log"]]
    return out
