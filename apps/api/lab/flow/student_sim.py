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


class _Done(Exception):
    pass


def _moment(f: FlowSession, c: Clock, role_phase: str, limit_s: float = 60.0) -> bool:
    """A careful group scrubs the graph: the first saved sample that differs from the baseline while the
    station still runs normally (it checks before saving, so no refused attempt is recorded)."""
    waited, start = 0.0, f.engine.now()
    seen = {s["t"] for s in f.rec["snapshots"]}
    while f.phase == role_phase and not f.rec["ended"] and waited <= limit_s:
        c.t += 1.0 / max(f.engine.speed, 1e-6)
        waited += 1.0
        chans = list(dict.fromkeys(f.capture_channels() + f.state_channels()))
        for p in f.engine.samples(start):
            if p.t in seen or f.off_states(p.t):
                continue
            if not f._differs({ch: p.values.get(ch) for ch in chans}):
                continue
            try:
                f.act("capture", {"t": p.t})
                return True
            except FlowError:
                break
    return False


def _solve_reveal(f: FlowSession, c: Clock, ex: dict, action: dict, wrong: bool, out: dict):
    """Test with the independent source: the instance that moved most, at the saved moment, predicting what
    the key says the source shows (the wrong group predicts the other outcome); recheck if the phase asks."""
    st = f.station
    moment = next(m for m in reversed(f.moments()) if m["role"] != "baseline")
    base = f.window_by_role("baseline")
    best, d_best = None, -1.0
    for i in action["instances"]:
        sv, bv = f.station_value(i["station_channel"], moment["t"]), _stat(base, i["station_channel"])
        if isinstance(sv, (int, float)) and isinstance(bv, (int, float)) and abs(sv - bv) > d_best:
            best, d_best = (i, sv, bv), abs(sv - bv)
    inst, sv, bv = best
    expect = ((ex.get("key") or {}).get("reveal") or {}).get("expect", "baseline")
    if wrong:
        expect = "change" if expect == "baseline" else "baseline"
    noise = float(measure.sensor(st, inst["channel"]).get("noise") or 0.0)
    half = max(3 * noise, abs(sv - bv) / 5)
    if half >= abs(sv - bv) / 2:
        half = abs(sv - bv) / 2.5
    f.act("plan", {"action": action["ref"], "instance": inst["instance"], "t": moment["t"],
                   "prediction": {"text": "אם ההסבר המוביל נכון, המקור העצמאי יראה את הערך הזה", "expect": expect, "half_width": half},
                   "change_mind": "אם המקור העצמאי יראה ערך אחר, נחזור להשערות"})
    f.act("confirm", {})
    if f.phase == "verify" and "recheck" in f.step_types():
        c.t += 3.0 / max(f.engine.speed, 1e-6)
        if f.rec["verdicts"][-1]["verdict"] == "matches" and _moment_any(f):
            f.act("recheck", {"t": f.rec["snapshots"][-1]["t"], "text": "גם ברגע הזה נצפה לאותה תוצאה"})
    out["verdict"] = f.rec["verdicts"][-1]["verdict"] if f.rec["verdicts"] else None
    if out["verdict"] == "matches" and f.phase == "conclude":
        r = f.rec["reveals"][-1]
        unit = r["unit"]
        f.act("conclude", {"text": f"ב{r['station_name']} הקריאה בעמדה השתנתה מ־{bv:.2f} {unit} ל־{sv:.2f} {unit}, "
                                   f"והמקור העצמאי מדד באותו רגע {r['value']:.2f} {unit}. עוד לא ידוע מה בדיוק גרם לזה",
                           "rows": ["baseline", "change", "reveal"]})
        f.act("transfer", {"text": "נשווה לקריאה ממקור עצמאי באותו ערוץ ובאותו רגע, ונבדוק שוב ברגע אחר"})


def _solve_record(f: FlowSession, c: Clock, ex: dict, action: dict, wrong: bool, out: dict):
    """Test with the data record: the channel and category of the key at the saved moment (the wrong group
    predicts that the reading was measured then); the recheck at another moment, with the same prediction."""
    key = (ex.get("key") or {}).get("reveal") or {}
    moment = next(m for m in reversed(f.moments()) if m["role"] != "baseline")
    expect = "ok" if wrong else key.get("expect", "ok")
    f.act("plan", {"action": action["ref"], "channel": key.get("channel"), "t": moment["t"],
                   "prediction": {"expect": expect, "text": "אם ההסבר המוביל נכון, כך תיראה הרשומה ברגע הזה"},
                   "change_mind": "אם הרשומה תראה משהו אחר, נחזור להשערות"})
    f.act("confirm", {})
    if f.phase == "verify" and "recheck" in f.step_types():
        c.t += 3.0 / max(f.engine.speed, 1e-6)
        if f.rec["verdicts"][-1]["verdict"] == "matches" and _moment_any(f):
            f.act("recheck", {"t": f.rec["snapshots"][-1]["t"], "expect": expect, "text": "גם ברגע הזה נצפה לאותה רשומה"})
    out["verdict"] = f.rec["verdicts"][-1]["verdict"] if f.rec["verdicts"] else None
    if out["verdict"] == "matches" and f.phase == "conclude":
        f.act("conclude", {"text": (ex.get("key") or {}).get("conclusion", ""), "rows": ["baseline", "change", "reveal"]})
        f.act("transfer", {"text": "נבדוק ברשומה של אותו ערוץ ובאותו רגע אם הערך נמדד אז, ונבדוק שוב ברגע אחר"})


def _solve_series(f: FlowSession, c: Clock, ex: dict, action: dict, out: dict):
    """A series: the key's values, the other controls held, a stable window per value; then the relation as
    a rate of change, read from its own points."""
    from .. import tests_plan
    st, key = f.station, (ex.get("key") or {}).get("series") or {}
    hold = [a["role"] for a in tests_plan.actions_for(ex, st) if a.get("role") and a["role"] != action["role"]]
    hold += [r for c_, sp in (st.get("controls") or {}).items() if c_ != action["control"]
             for r, chs in st.get("roles", {}).items() if sp.get("channel") in chs and r not in hold]
    f.act("plan", {"action": action["ref"], "values": key.get("values"), "hold": hold,
                   "prediction": {"role": key.get("measure"), "text": "בכל נקודה נמדוד את הגודל ונראה אם הצורה נשמרת"},
                   "change_mind": "אם הנקודות לא יסתדרו בצורה שחזינו"})
    f.act("confirm", {})
    for _ in key.get("values") or []:
        if f.phase != "verify":
            break
        _capture(f, c, "verify")
    out["verdict"] = f.rec["verdicts"][-1]["verdict"] if f.rec["verdicts"] else None
    if out["verdict"] == "matches" and f.phase == "conclude":
        plan = f.rec["plans"][-1]
        pts = tests_plan.series_points(f, plan)
        slope = tests_plan.fit(pts)["slope"]
        ym, xu = measure.channel_meta(st, plan["series"]["measure"]), action.get("unit", "")
        f.act("conclude", {"text": f"{ym['name']} עלה מ־{pts[0]['y']:.0f} {ym['unit']} ב־{pts[0]['x']:g} {xu} "
                                   f"ל־{pts[-1]['y']:.0f} {ym['unit']} ב־{pts[-1]['x']:g} {xu}, בערך {slope:.1f} {ym['unit']} לכל {xu}",
                           "rows": ["baseline", "series"]})
        f.act("transfer", {"text": "נשאיר קבוע את כל השאר, נמדוד סדרה של נקודות ונשווה את השיפוע בגרף"})


def _solve_reference(f: FlowSession, c: Clock, ex: dict, action: dict, wrong: bool, out: dict):
    """Compare each quantity of the key with the entry for the same role, from the key's row; the wrong
    group predicts the opposite category for every comparison."""
    from .. import tests_plan
    key = ex.get("key") or {}
    entries = {e["role"]: e["id"] for e in (f.station.get("references") or {}).get(action["reference"], {}).get("entries", []) if e.get("role")}
    flip = {"below": "above", "above": "below", "near": "above"}
    for role, cat in (key.get("compare") or {}).items():
        if f.phase != "test":
            break
        f.act("plan", {"action": action["ref"], "row": key.get("row", "change"), "role": role, "entry": entries.get(role),
                       "prediction": {"expect": flip[cat] if wrong else cat, "text": "לפי מה שמדדנו נצפה לזה ביחס ללוחית"},
                       "change_mind": "אם היחס ייצא בקטגוריה אחרת"})
        f.act("confirm", {})
    out["verdict"] = "matches" if all(r["category"] == r["expect"] for r in f.rec["references"]) and f.rec["references"] else "not_yet"
    if out["verdict"] == "matches" and f.phase == "conclude":
        parts = []
        for r in f.rec["references"]:
            e = tests_plan.reference_entry(f.station, r["doc"], r["entry"])
            parts.append(f"{f.role_name(r['role'])} {r['measured']:.2f} {r['unit']} מול {e['value']:g} {r['unit']} על הלוחית, "
                         f"כ־{r['ratio'] * 100:.0f} אחוזים")
        f.act("conclude", {"text": "אחרי השינוי: " + "; ".join(parts), "rows": ["baseline", key.get("row", "change"), "reference"]})
        f.act("transfer", {"text": "נמדוד את אותו גודל ונשווה לערך הנקוב שעל הלוחית באותן יחידות, ונכתוב את היחס באחוזים"})


def _solve_runs(f: FlowSession, c: Clock, ex: dict, action: dict, wrong: bool, out: dict):
    """Predict the key's directions (the wrong group flips "same" and "up"), start run B, save its window."""
    dirs = dict((ex.get("key") or {}).get("directions") or {})
    if wrong:
        dirs = {r: {"same": "up", "up": "same", "down": "same"}[d] for r, d in dirs.items()}
    f.act("plan", {"action": action["ref"], "prediction": {"directions": dirs, "text": "כך לדעתנו ישתנו הגדלים"},
                   "change_mind": "אם גודל ישתנה בכיוון אחר ממה שחזינו"})
    f.act("confirm", {})
    _capture(f, c, "verify")
    out["verdict"] = f.rec["verdicts"][-1]["verdict"] if f.rec["verdicts"] else None
    if out["verdict"] == "matches" and f.phase == "conclude":
        a, b = f.window_by_role("baseline"), f.window_by_role("run_b")
        parts = []
        for r in dirs:
            ch = f.station["roles"][r][0]
            u = measure.channel_meta(f.station, ch)["unit"]
            parts.append(f"{f.role_name(r)} {_stat(a, ch):.2f} {u} ואחר כך {_stat(b, ch):.2f} {u}")
        f.act("conclude", {"text": "בין הרצה א׳ להרצה ב׳: " + "; ".join(parts), "rows": ["baseline", "run_b"]})
        f.act("transfer", {"text": "נשווה חלון יציב בכל הרצה, אותם גדלים ואותו אורך, ונבדוק מה נשאר קבוע"})


def _moment_any(f: FlowSession) -> bool:
    """Save a row at the latest sample (the recheck step's capture), if the station runs."""
    now = f.engine.now()
    try:
        f.act("capture", {"t": now})
        return True
    except FlowError:
        return False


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
                shape = None
                if f.step_config("predict").get("shape"):
                    shape = (ex.get("key") or {}).get("shape")
                    if wrong:
                        shape = next(n for n in f.shape_names() if n != shape)
                f.act("predict", {"text": "אנחנו מצפים שהערכים ישתנו אחרי השינוי", **({"shape": shape} if shape else {})})
        change_by = (ex.get("change") or {})
        if change_by.get("by") == "teacher" and change_by.get("event") and f.phase == "change":
            c.t += 2.0 / max(f.engine.speed, 1e-6)
            f.engine.trigger(change_by["event"])              # the teacher starts the event from the teacher screen
        if "change" in f.active_phases() and (f.step_config("capture", "change") or {}).get("kind") == "snapshot":
            if not _moment(f, c, "change"):
                out["reasons"].append("לא נמצא רגע של שינוי בזמן שהעמדה פעלה")
        elif "change" in f.active_phases():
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
        actions = {a["ref"]: a for a in __import__("lab.tests_plan", fromlist=["x"]).actions_for(ex, st)}
        series = next((a for a in actions.values() if a["type"] == "step_series"), None)
        if series and f.phase == "test":
            _solve_series(f, c, ex, series, out)
            raise _Done()
        ref = next((a for a in actions.values() if a["type"] == "reveal_source" and a.get("reference")), None)
        if ref and f.phase == "test":
            _solve_reference(f, c, ex, ref, wrong, out)
            raise _Done()
        runs = next((a for a in actions.values() if a["type"] == "compare_runs"), None)
        if runs and f.phase == "test":
            _solve_runs(f, c, ex, runs, wrong, out)
            raise _Done()
        record = next((a for a in actions.values() if a["type"] == "reveal_source" and a.get("record")), None)
        if record and f.phase == "test":
            _solve_record(f, c, ex, record, wrong, out)
            raise _Done()
        reveal = next((a for a in actions.values() if a["type"] == "reveal_source"), None)
        if reveal and f.phase == "test":
            _solve_reveal(f, c, ex, reveal, wrong, out)
            raise _Done()
        base, change = f.window_by_role("baseline"), f.window_by_role("change")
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
            from ..tests_plan import branch_values
            init = (f.engine.source.sc.get("initial") or {}).get(control) if hasattr(f.engine.source, "sc") else \
                next(iter(branch_values(ex, control) or []), None)      # a recording: the value of its recorded branch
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
    except _Done:
        pass
    except FlowError as e:
        out["reasons"] += e.reasons
    out["verdict"] = out["verdict"] or (f.rec["verdicts"][-1]["verdict"] if f.rec["verdicts"] else None)
    out["ended"], out["phase"] = f.rec["ended"], f.phase
    out["log"] = [x["type"] for x in f.rec["log"]]
    return out
