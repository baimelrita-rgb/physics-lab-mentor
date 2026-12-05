"""Test plans, their checks, the acceptance card and the verdict (docs/21, section 9; docs/23, stage 4).

A plan is one action from the exercise's allowed list (generic action types of the registry), what stays
constant, a prediction with the range the group sets, and what would change their mind. Everything is
decided in code, from the station file and the windows the group saved; nothing names a channel.
"""
from __future__ import annotations

from . import measure


class PlanError(ValueError):
    """A plan that cannot run yet: `trigger` names the mentor's move, `reasons` say why (Hebrew)."""

    def __init__(self, trigger: str, reasons: list[str]):
        super().__init__("; ".join(reasons))
        self.trigger, self.reasons = trigger, reasons


def first_channel(station: dict, role: str) -> str | None:
    chs = station.get("roles", {}).get(role) or []
    return chs[0] if chs else None


def role_of_control(station: dict, control: str) -> str | None:
    ch = (station.get("controls") or {}).get(control, {}).get("channel")
    return next((r for r, chs in station.get("roles", {}).items() if ch in chs), None)


def branch_values(ex: dict, control: str) -> list[str] | None:
    """A recording offers only the values it has a recorded branch for (docs/21, section 4.3)."""
    src = ex.get("source") or {}
    if src.get("kind") != "recording":
        return None
    return [k.partition("=")[2] for k in (src.get("branches") or {}) if k.partition("=")[0] == control]


def actions_for(ex: dict, station: dict) -> list[dict]:
    """The actions the tablet offers, built from the exercise's allowed list and brain 2."""
    out = []
    for ref in (ex.get("actions") or {}).get("allow", []):
        kind, _, param = ref.partition(":")
        if kind == "set_control":
            c = (station.get("controls") or {}).get(param, {})
            bv = branch_values(ex, param)
            out.append({"ref": ref, "type": kind, "control": param, "label": f"שינוי {c.get('label', param)}", "labels": c.get("labels") or {},
                        "kind": "level" if bv is not None else c.get("kind", "continuous"),
                        "values": bv if bv is not None else c.get("values"), "range": None if bv is not None else c.get("range"),
                        "step": c.get("step"), "unit": c.get("unit", ""), "role": role_of_control(station, param)})
        elif kind == "reveal_source" and param in (station.get("references") or {}):
            doc = station["references"][param]
            out.append({"ref": ref, "type": kind, "reference": param, "label": f"השוואה ל{doc.get('name', param)}",
                        "entries": [{"id": e["id"], "name": e["name"], "unit": e.get("unit", "")} for e in doc.get("entries", [])]})
        elif kind == "reveal_source" and param in (station.get("records") or {}):
            doc = station["records"][param]
            out.append({"ref": ref, "type": kind, "record": param, "label": f"בדיקה ב{doc['name']}",
                        "categories": [{"id": k, "name": v} for k, v in doc["categories"].items()]})
        elif kind == "compare_runs":
            run = (ex.get("runs") or {}).get(param, {})
            out.append({"ref": ref, "type": kind, "run": param, "label": f"מעבר ל{run.get('label', param)}",
                        "text": run.get("text", "")})
        elif kind == "reveal_source":
            ins = (station.get("instruments") or {}).get(param, {})
            out.append({"ref": ref, "type": kind, "instrument": param, "label": f"השוואה למקור עצמאי · {ins.get('name', param)}",
                        "role": ins.get("measures"), "instances": instrument_channels(station, param)})
        elif kind == "step_series":
            c = (station.get("controls") or {}).get(param, {})
            out.append({"ref": ref, "type": kind, "control": param, "label": f"סדרה של {c.get('label', param)}",
                        "kind": c.get("kind", "continuous"), "values": c.get("values"), "range": c.get("range"),
                        "step": c.get("step"), "unit": c.get("unit", ""), "role": role_of_control(station, param)})
        elif kind == "wait":
            out.append({"ref": ref, "type": kind, "label": "בלי לשנות דבר: להמשיך לעקוב ולבדוק שהמצב נשמר"})
        else:
            out.append({"ref": ref, "type": kind, "label": ref})
    return out


def instrument_channels(station: dict, instrument: str) -> list[dict]:
    """The channels of an independent instrument, each with the station channel of the same instance."""
    ins = (station.get("instruments") or {}).get(instrument) or {}
    out = []
    for rc in ins.get("channels", []):
        inst = measure.channel_meta(station, rc).get("instance")
        sc = next((c for c in station.get("roles", {}).get(ins.get("measures", ""), [])
                   if measure.channel_meta(station, c).get("instance") == inst), None)
        out.append({"instance": inst, "channel": rc, "station_channel": sc, "name": measure.channel_meta(station, rc)["name"],
                    "station_name": measure.channel_meta(station, sc)["name"] if sc else ""})
    return out


def instrument_station_channel(station: dict, channel: str) -> str | None:
    for name in (station.get("instruments") or {}):
        for i in instrument_channels(station, name):
            if i["channel"] == channel:
                return i["station_channel"]
    return None


def reveal_target(flow, action: dict, instance, t) -> dict:
    """Where an independent reading is taken: a channel of the instrument and a moment the group saved, while
    the station ran normally, on the instance whose station reading changed there (a matched pair)."""
    st = flow.station
    pick = next((i for i in action.get("instances", []) if i["instance"] == instance), None)
    if pick is None or not pick["station_channel"]:
        raise PlanError("mismatch_pair", ["בחרו באיזה ערוץ של המקור העצמאי לקרוא"])
    try:
        t = float(t)
    except (TypeError, ValueError):
        raise PlanError("mismatch_pair", ["בחרו רגע מהטבלה"])
    row = flow.row_at(t)
    if row is None:
        raise PlanError("mismatch_pair", ["בחרו רגע ששמרתם בטבלה, כדי ששתי הקריאות יהיו מאותו רגע"])
    t = row["t"]
    if flow.off_states(t):
        raise PlanError("after_trip_only", [f"ברגע הזה {flow.off_states(t)[0]}"])
    base = flow.window_by_role("baseline")

    def moved(ch):
        v, b = flow.station_value(ch, t), _stat(base, ch)
        ok = isinstance(v, (int, float)) and isinstance(b, (int, float))
        return (abs(v - b) if ok else 0.0), v, b

    sc = pick["station_channel"]
    d, sv, bv = moved(sc)
    band = float(measure.sensor(st, sc).get("stable_band") or 0.0)
    biggest = max((moved(i["station_channel"])[0] for i in action.get("instances", []) if i["station_channel"]), default=0.0)
    # the instance under question: the one whose reading moved most there (or as much as it, within half)
    if d <= 2 * band or d < 0.5 * biggest:
        raise PlanError("mismatch_pair", [f"בחרתם {pick['name']} בשנייה {t:.1f}. ב{flow.row_label(row['role'])} "
                                          f"{pick['station_name']} השתנה פחות מערוץ אחר לעומת הבסיס "
                                          f"({measure.fmt(st, sc, bv)} ← {measure.fmt(st, sc, sv)})"])
    return {**pick, "t": t, "row": row["role"], "station_value": sv, "baseline": bv}


def reveal_center(flow, target: dict, pred: dict) -> float | None:
    expect = pred.get("expect", "baseline")
    if expect == "value":
        try:
            return float(pred.get("value"))
        except (TypeError, ValueError):
            return None
    return {"change": target["station_value"], "baseline": target["baseline"]}.get(expect)


def _build_reveal(flow, action: dict, data: dict) -> dict:
    st = flow.station
    target = reveal_target(flow, action, data.get("instance"), data.get("t"))
    pred = data.get("prediction") or {}
    if not str(pred.get("text", "")).strip() or not str(data.get("change_mind", "")).strip() or pred.get("half_width") in (None, ""):
        raise PlanError("test_without_prediction", ["לפני החשיפה: כתבו מה תצפו לראות במקור העצמאי, באיזה טווח, ומה ישנה את דעתכם"])
    center = reveal_center(flow, target, pred)
    if center is None:
        raise PlanError("test_without_prediction", ["בחרו למה אתם מצפים: לערך שבעמדה ברגע הזה, או לערך הבסיס"])
    half = abs(float(pred["half_width"]))
    rc, sc = target["channel"], target["station_channel"]
    plaus = measure.tolerance(st, rc, half, target["station_value"] - target["baseline"])
    if not plaus["ok"]:
        raise PlanError("test_without_prediction", [f"הטווח שקבעתם {plaus['text']}"])
    card = [{"kind": "pair", "channel": rc, "station_channel": sc, "t": target["t"],
             "text": f"{target['name']} מול {target['station_name']}, באותו רגע (שנייה {target['t']:.1f})"},
            {"kind": "station", "channel": sc, "value": target["station_value"],
             "text": f"{target['station_name']} בעמדה: {measure.fmt(st, sc, target['station_value'])}"},
            {"kind": "target", "channel": rc, "lo": center - half, "hi": center + half,
             "text": f"{target['name']}, התחזית שלכם: {measure.fmt(st, rc, center - half)} עד {measure.fmt(st, rc, center + half)}"}]
    return {"action": action, "changes": {}, "hold": [],
            "prediction": {**pred, "text": str(pred.get("text", "")).strip()[:300], "role": action.get("role"), "channel": rc,
                           "center": center, "half_width": half},
            "reveal": {k: target[k] for k in ("instance", "channel", "station_channel", "t", "row")},
            "change_mind": str(data.get("change_mind", "")).strip()[:300], "card": card}


def pair_verdict(flow, plan: dict, reading: dict, center: float) -> dict:
    """An independent reading against the prediction, beside the station's reading at the same moment."""
    st = flow.station
    half = float(plan["prediction"]["half_width"])
    lo, hi, v = center - half, center + half, reading["value"]
    ok = lo - 1e-9 <= v <= hi + 1e-9
    checks = [{"ok": True, "condition": True,
               "text": f"{reading['station_name']} בעמדה, שנייה {reading['t']:.1f}: {LTR}{measure.fmt(st, reading['station_channel'], reading['station_value'])}{PDI}"},
              {"ok": ok, "condition": False,
               "text": f"{reading['name']}, שנייה {reading['t']:.1f}: {LTR}{measure.fmt(st, reading['channel'], v)}{PDI}"
                       f" (הטווח שקבעתם: {LTR}{measure.fmt(st, reading['channel'], lo)}{PDI} עד {LTR}{measure.fmt(st, reading['channel'], hi)}{PDI})"}]
    if ok:
        return {"verdict": "matches", "checks": checks, "text": "הקריאה העצמאית תואמת את התחזית"}
    return {"verdict": "not_yet", "checks": checks, "text": "הקריאה העצמאית לא בטווח שקבעתם: התחזית טרם אומתה"}


def record_doc(flow, action: dict) -> dict:
    return (flow.station.get("records") or {}).get(action.get("record"), {})


def record_target(flow, action: dict, channel, t) -> dict:
    """Where the data record is read: a channel of the signals the group chose, at a moment it saved, while the
    station ran normally. The record says whether the reading shown there was measured at that moment."""
    st = flow.station
    mine = [c for r in flow.rec.get("signals", []) for c in st.get("roles", {}).get(r, []) if recorded(flow, c)]
    if channel not in mine:
        raise PlanError("mismatch_pair", ["בחרו ערוץ מהאותות שבחרתם, שהקריאה שלו נראתה לכם חשודה"])
    try:
        t = float(t)
    except (TypeError, ValueError):
        raise PlanError("mismatch_pair", ["בחרו רגע מהטבלה"])
    row = flow.row_at(t)
    if row is None:
        raise PlanError("mismatch_pair", ["בחרו רגע ששמרתם בטבלה, כדי שהרשומה תהיה מאותו רגע כמו הקריאה"])
    t = row["t"]
    if flow.off_states(t):
        raise PlanError("after_trip_only", [f"ברגע הזה {flow.off_states(t)[0]}"])
    snap = measure.snapshot(st, flow.engine.samples(), [channel], t)
    cell = (snap.values if snap else {}).get(channel) or {}
    return {"instance": channel, "channel": channel, "station_channel": channel, "name": measure.channel_meta(st, channel)["name"],
            "station_name": measure.channel_meta(st, channel)["name"], "t": t, "row": row["role"],
            "station_value": cell.get("value"), "quality": cell.get("quality", "ok"), "age": float(cell.get("age") or 0.0)}


def _shown(flow, ch: str, v) -> str:
    return LTR + measure.fmt(flow.station, ch, v) + PDI if isinstance(v, (int, float)) else "אין ערך"


def _build_record(flow, action: dict, data: dict) -> dict:
    doc = record_doc(flow, action)
    target = record_target(flow, action, data.get("channel"), data.get("t"))
    pred = data.get("prediction") or {}
    if pred.get("expect") not in doc["categories"] or not str(pred.get("text", "")).strip() or not str(data.get("change_mind", "")).strip():
        raise PlanError("test_without_prediction", [f"לפני החשיפה: בחרו מה תצפו שתראה {doc['name']}, כתבו למה, ומה ישנה את דעתכם"])
    card = [{"kind": "pair", "channel": target["channel"], "t": target["t"],
             "text": f"{doc['name']} של {target['name']}, ברגע ששמרתם (שנייה {target['t']:.1f})"},
            {"kind": "station", "channel": target["channel"], "value": target["station_value"],
             "text": f"{target['name']} בעמדה ברגע הזה: {_shown(flow, target['channel'], target['station_value'])}"},
            {"kind": "expect", "text": f"התחזית שלכם: {doc['categories'][pred['expect']]}"}]
    return {"action": action, "changes": {}, "hold": [],
            "prediction": {"expect": pred["expect"], "text": str(pred.get("text", "")).strip()[:300],
                           "role": next((r for r, chs in flow.station["roles"].items() if target["channel"] in chs), None),
                           "channel": target["channel"]},
            "reveal": {"record": action["record"], "instance": target["channel"], "channel": target["channel"],
                       "station_channel": target["channel"], "t": target["t"], "row": target["row"]},
            "change_mind": str(data.get("change_mind", "")).strip()[:300], "card": card}


def record_text(flow, action: dict, quality: str, age: float) -> str:
    cats = record_doc(flow, action)["categories"]
    return cats.get(quality, quality) + (f" ({LTR}{age:.0f} s{PDI} לפני הרגע הזה)" if quality == "stale" else "")


def record_verdict(flow, plan: dict, reading: dict, expect: str) -> dict:
    """What the data record says about a reading, against the category predicted before it showed."""
    doc = record_doc(flow, plan["action"])
    ok = reading["quality"] == expect
    checks = [{"ok": True, "condition": True,
               "text": f"{reading['name']} בעמדה, שנייה {reading['t']:.1f}: {_shown(flow, reading['channel'], reading['station_value'])}"},
              {"ok": ok, "condition": False,
               "text": f"{doc['name']}: {record_text(flow, plan['action'], reading['quality'], reading['age'])} "
                       f"(התחזית שלכם: {doc['categories'].get(expect, expect)})"}]
    if ok:
        return {"verdict": "matches", "checks": checks, "text": f"{doc['name']} תואמת את התחזית"}
    return {"verdict": "not_yet", "checks": checks, "text": f"{doc['name']} לא תואמת את התחזית: התחזית טרם אומתה"}


def _stat(w: dict | None, ch: str):
    if not w:
        return None
    s = (w.get("channels") or {}).get(ch)
    return None if s is None else s.get("mean")


def recorded(flow, ch: str | None) -> bool:
    return bool(ch) and ch in flow.engine.source.channels()


def _label(flow, role: str, ch: str) -> str:
    """A role with one channel is called by its role name on the tablet; an instance by its channel."""
    return flow.role_name(role) if len(flow.station["roles"].get(role, [])) == 1 else measure.channel_meta(flow.station, ch)["name"]


def _hold_items(flow, hold: list[str], base: dict | None) -> list[dict]:
    """What stays constant, as card items: a level as in the baseline, a value within the exercise's tolerance."""
    st, out = flow.station, []
    tol = (flow.ex.get("acceptance") or {}).get("tolerance") or {}
    for r in hold:
        hc = first_channel(st, r)
        if not recorded(flow, hc):            # a recording without this channel cannot check it
            continue
        meta = {**measure.channel_meta(st, hc), "name": _label(flow, r, hc)}
        bv = _stat(base, hc)
        if meta.get("kind") != "continuous" or not isinstance(bv, (int, float)):
            out.append({"role": r, "channel": hc, "kind": "equals", "value": bv,
                        "text": f"{meta['name']}: {measure.value_text(st, hc, bv)} (כמו ב{flow.row_label('baseline')})"})
        else:
            t = float(tol.get(r) or measure.sensor(st, hc).get("stable_band") or 0.0)
            out.append({"role": r, "channel": hc, "kind": "range", "lo": bv - t, "hi": bv + t,
                        "text": f"{meta['name']}: {measure.fmt(st, hc, bv - t)} עד {measure.fmt(st, hc, bv + t)} (נשאר קבוע)"})
    return out


# ---------------------------------------------------------------- a series (characterization)
LTR, PDI = "\u2066", "\u2069"     # numbers with units stay left to right inside a Hebrew line


def _build_series(flow, action: dict, data: dict) -> dict:
    """A series of values for one control: at least three, each allowed by the station, with what stays
    constant, which quantity is measured at each point, and what would change the group's mind."""
    st = flow.station
    raw = data.get("values") or []
    try:
        values = [float(v) for v in raw]
    except (TypeError, ValueError):
        raise PlanError("two_variables", ["כתבו את ערכי הסדרה כמספרים"])
    values = list(dict.fromkeys(round(v, 6) for v in values))
    if len(values) < 3:
        raise PlanError("two_variables", ["בסדרה צריך לפחות שלושה ערכים שונים, כדי לראות צורה של קשר"])
    for v in values:
        reasons = flow.engine.check({action["control"]: v})
        if reasons:
            raise PlanError("two_variables", reasons)
    hold = [r for r in (data.get("hold") or []) if r in st.get("roles", {})]
    if action["role"] in hold:
        raise PlanError("two_variables", ["אי אפשר גם לשנות וגם להשאיר קבוע את אותו דבר"])
    pred = data.get("prediction") or {}
    role = pred.get("role")
    if not role or role not in st.get("roles", {}) or role == action["role"] or not str(data.get("change_mind", "")).strip():
        raise PlanError("test_without_prediction", ["כתבו איזה גודל תמדדו בכל נקודה, ומה ישנה את דעתכם על הצורה שחזיתם"])
    ch = first_channel(st, role)
    base = flow.window_by_role("baseline")
    cc = first_channel(st, action["role"]) if action.get("role") else None
    unit = action.get("unit", "")
    nums = ", ".join(f"{v:g}" for v in values)
    card = [{"kind": "series", "control": action["control"], "channel": cc, "values": values,
             "text": f"{action['label'].replace('סדרה של ', '')}: {LTR}{nums} {unit}".rstrip() + PDI}]
    card += _hold_items(flow, hold, base)
    card.append({"kind": "measure", "role": role, "channel": ch, "text": f"בכל נקודה: {_label(flow, role, ch)}"})
    card.append({"kind": "stable", "seconds": flow.window_s, "text": f"בכל נקודה חלון יציב של {flow.window_s:g} שניות"})
    return {"action": action, "changes": {action["control"]: values[0]}, "hold": hold,
            "prediction": {"text": str(pred.get("text", "")).strip()[:300], "role": role, "channel": ch},
            "series": {"control": action["control"], "channel": cc, "values": values, "index": 0, "measure": ch, "role": role},
            "change_mind": str(data.get("change_mind", "")).strip()[:300], "card": card}


def series_points(flow, plan: dict) -> list[dict]:
    """The points of a series: the baseline (when its control value is not in the series) and a stable
    window per value, each with x (the control value) and y (the measured quantity)."""
    s = plan["series"]
    out = []
    base = flow.window_by_role("baseline")
    bx, by = _stat(base, s["channel"]), _stat(base, s["measure"])
    if isinstance(bx, (int, float)) and isinstance(by, (int, float)) and all(abs(bx - v) > 1e-6 for v in s["values"]):
        out.append({"x": bx, "y": by, "window": base["id"], "role": "baseline"})
    for w in flow.rec["windows"]:
        if w.get("role") == "series" and w.get("plan") == len(flow.rec["plans"]) - 1:
            y = _stat(w, s["measure"])
            if isinstance(y, (int, float)):
                out.append({"x": w["x"], "y": y, "window": w["id"], "role": "series"})
    return sorted(out, key=lambda p: p["x"])


def fit(points: list[dict]) -> dict | None:
    """A straight line through the points (least squares) and how well it fits (R²)."""
    if len(points) < 2:
        return None
    xs, ys = [p["x"] for p in points], [p["y"] for p in points]
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx == 0:
        return None
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx
    icpt = my - slope * mx
    ss = sum((y - my) ** 2 for y in ys)
    res = sum((y - (icpt + slope * x)) ** 2 for x, y in zip(xs, ys))
    return {"slope": slope, "intercept": icpt, "r2": 1.0 if ss == 0 else 1 - res / ss}


def shape_of(flow, points: list[dict], channel: str) -> str:
    """The shape the points show, in the archetype's names: flat (the spread is within twice the stable
    band), down, a straight rise (R² above the threshold), or a rise that bends."""
    f = fit(points)
    ys = [p["y"] for p in points]
    band = float(measure.sensor(flow.station, channel).get("stable_band") or 0.0)
    if f is None or max(ys) - min(ys) <= 2 * band:
        return "flat"
    if f["slope"] < 0:
        return "down"
    return "linear_up" if f["r2"] >= float((flow.archetype.get("shapes") or {}).get("linear_r2", 0.98)) else "curve_up"


def series_verdict(flow, plan: dict) -> dict:
    """The whole series against the shape the group predicted: first the conditions (what stayed constant,
    in every window), then the shape. It never names a cause."""
    st, s = flow.station, plan["series"]
    pts = series_points(flow, plan)
    names = (flow.archetype.get("shapes") or {}).get("names") or {}
    checks = []
    for item in plan["card"]:
        if item["kind"] not in ("range", "equals"):
            continue
        for w in (x for x in flow.rec["windows"] if x.get("role") == "series" and x.get("plan") == len(flow.rec["plans"]) - 1):
            v = _stat(w, item["channel"])
            ok = v is not None and (item["kind"] == "equals" and v == item["value"] or
                                    item["kind"] == "range" and item["lo"] - 1e-9 <= v <= item["hi"] + 1e-9)
            if not ok:
                checks.append({"ok": False, "condition": True, "missing": v is None,
                               "text": f"{measure.channel_meta(st, item['channel'])['name']} בנקודה {w['x']:g}: "
                                       f"{measure.fmt(st, item['channel'], v) if isinstance(v, (int, float)) else (v if v is not None else 'חסר')}"})
    for p in pts:
        checks.append({"ok": True, "condition": False, "missing": False,
                       "text": f"{LTR}{p['x']:g} {plan['action'].get('unit', '')}: {measure.fmt(st, s['measure'], p['y'])}{PDI}"})
    if any(c["condition"] for c in checks):
        bad = next(c for c in checks if c["condition"])
        return {"verdict": "invalid", "checks": checks, "text": f"תנאי הסדרה לא התקיימו: {bad['text']}", "shape": None}
    shape = shape_of(flow, pts, s["measure"])
    predicted = next((p.get("shape") for p in reversed(flow.rec["predictions"]) if p.get("shape")), None)
    said = names.get(shape, shape)
    if shape == predicted:
        return {"verdict": "matches", "checks": checks, "shape": shape, "text": f"הנקודות מסתדרות בצורה שחזיתם: {said}"}
    return {"verdict": "not_yet", "checks": checks, "shape": shape,
            "text": f"הנקודות לא מסתדרות בצורה שחזיתם ({names.get(predicted, predicted or '—')}). בגרף: {said}"}


# ---------------------------------------------------------------- a reference document (nameplate, datasheet)
def reference_entry(station: dict, doc: str, entry: str) -> dict | None:
    """An entry of a reference document, with its value (from the model's params, or its own `value`)."""
    d = (station.get("references") or {}).get(doc) or {}
    e = next((x for x in d.get("entries", []) if x["id"] == entry), None)
    if e is None:
        return None
    v = e.get("value", ((station.get("model") or {}).get("params") or {}).get(e.get("param", "")))
    return {**e, "value": float(v) if isinstance(v, (int, float)) else None, "doc": doc, "doc_name": d.get("name", doc)}


def category(flow, ratio: float) -> str:
    near = float((flow.archetype.get("reference") or {}).get("near", 0.1))
    return "near" if abs(ratio - 1) <= near + 1e-9 else ("below" if ratio < 1 else "above")


def _build_reference(flow, action: dict, data: dict) -> dict:
    """A measurement against an entry of a reference document: a saved row, a quantity of it, the entry that
    describes the same quantity in the same unit, and a prediction (below, near, above) before the value shows."""
    st = flow.station
    rows = {w["role"]: w for w in flow.rec["windows"] if w.get("stable")}
    row = data.get("row")
    if row not in rows:
        raise PlanError("missing_info", ["בחרו שורה ששמרתם בטבלה"])
    role = data.get("role")
    ch = first_channel(st, role) if role in st.get("roles", {}) else None
    m = _stat(rows[row], ch) if ch else None
    if not isinstance(m, (int, float)):
        raise PlanError("missing_info", ["בחרו גודל שמדדתם בשורה הזו"])
    e = reference_entry(st, action["reference"], str(data.get("entry", "")))
    if e is None:
        raise PlanError("wrong_reference", [f"בחרו שורה מ{action['label'].replace('השוואה ל', '')}"])
    unit = measure.channel_meta(st, ch)["unit"]
    if e.get("role") != role:
        why = e.get("note") or (f"היחידות שונות: {LTR}{e.get('unit', '')}{PDI} מול {LTR}{unit}{PDI}" if e.get("unit") != unit
                                else f"{e['name']} מתאר גודל אחר מ{_label(flow, role, ch)}")
        raise PlanError("wrong_reference", [f"השורה ״{e['name']}״ לא מתארת את הגודל ״{_label(flow, role, ch)}״. {why}"])
    names = (flow.archetype.get("reference") or {}).get("names") or {}
    pred = data.get("prediction") or {}
    if pred.get("expect") not in names or not str(data.get("change_mind", "")).strip():
        raise PlanError("test_without_prediction", ["לפני שהערך נחשף: בחרו אם המדידה תהיה מתחת לערך הנקוב, קרובה אליו או מעליו, וכתבו מה ישנה את דעתכם"])
    name = _label(flow, role, ch)
    card = [{"kind": "station", "channel": ch, "value": m,
             "text": f"{name} בשורה ״{flow.row_label(row)}״: {LTR}{measure.fmt(st, ch, m)}{PDI}"},
            {"kind": "reference", "text": f"מול: {e['doc_name']} · {e['name']}. הערך ייחשף אחרי האישור"},
            {"kind": "expect", "text": f"התחזית שלכם: {names[pred['expect']]}"}]
    return {"action": action, "changes": {}, "hold": [],
            "prediction": {"text": str(pred.get("text", "")).strip()[:300], "expect": pred["expect"], "role": role, "channel": ch},
            "reference": {"doc": action["reference"], "entry": e["id"], "row": row, "role": role, "channel": ch, "measured": m},
            "change_mind": str(data.get("change_mind", "")).strip()[:300], "card": card}


def reference_verdict(flow, plan: dict) -> dict:
    """The measured value against the entry, as a ratio, and the category against the prediction."""
    st, r = flow.station, plan["reference"]
    e = reference_entry(st, r["doc"], r["entry"])
    names = (flow.archetype.get("reference") or {}).get("names") or {}
    ratio = r["measured"] / e["value"] if e["value"] else 0.0
    cat = category(flow, ratio)
    unit = e.get("unit", "")
    checks = [{"ok": True, "condition": True, "text": f"{e['doc_name']} · {e['name']}: {LTR}{measure.fmt(st, r['channel'], e['value'])}{PDI}"},
              {"ok": True, "condition": True, "text": f"המדידה: {LTR}{measure.fmt(st, r['channel'], r['measured'])}{PDI}"},
              {"ok": cat == plan["prediction"]["expect"], "condition": False,
               "text": f"היחס: {LTR}{ratio * 100:.0f}%{PDI} מהערך הנקוב, {names.get(cat, cat)}"}]
    out = {"checks": checks, "category": cat, "ratio": ratio, "role": r["role"], "entry": e["id"],
           "value": e["value"], "unit": unit, "measured": r["measured"]}
    if cat == plan["prediction"]["expect"]:
        return {**out, "verdict": "matches", "text": f"ההשוואה תואמת את התחזית: {names.get(cat, cat)}"}
    return {**out, "verdict": "not_yet",
            "text": f"ההשוואה לא תואמת את התחזית ({names.get(plan['prediction']['expect'])}): {names.get(cat, cat)}"}


# ---------------------------------------------------------------- two runs
def _build_runs(flow, action: dict, data: dict) -> dict:
    """Run B of the exercise, with a direction (up, down, same) predicted for at least `min_roles` quantities."""
    st = flow.station
    cfg = flow.archetype.get("directions") or {}
    names, need = cfg.get("names") or {}, int(cfg.get("min_roles", 2))
    dirs = {r: d for r, d in ((data.get("prediction") or {}).get("directions") or {}).items()
            if r in st.get("roles", {}) and d in names and
            measure.channel_meta(st, first_channel(st, r)).get("kind") == "continuous"}
    if len(dirs) < need or not str(data.get("change_mind", "")).strip():
        raise PlanError("test_without_prediction", [f"לפני הרצה ב׳: בחרו כיוון לפחות ל־{need} גדלים, וכתבו מה ישנה את דעתכם"])
    run = (flow.ex.get("runs") or {}).get(action["run"]) or {}
    base = flow.window_by_role("baseline")
    hold = [r for r in ((flow.ex.get("acceptance") or {}).get("hold") or []) if r in st.get("roles", {})]
    card = [{"kind": "run", "text": f"{run.get('label', action['run'])}: {run.get('text', '')}".rstrip(": ")}]
    card += _hold_items(flow, hold, base)
    for r, d in dirs.items():
        ch = first_channel(st, r)
        card.append({"kind": "direction", "role": r, "channel": ch, "direction": d,
                     "text": f"{_label(flow, r, ch)}: {names[d]} (ב{flow.row_label('baseline')}: {LTR}{measure.fmt(st, ch, _stat(base, ch))}{PDI})"})
    card.append({"kind": "stable", "seconds": flow.window_s, "text": f"בכל הרצה חלון יציב של {flow.window_s:g} שניות"})
    return {"action": action, "changes": dict(run.get("set") or {}), "hold": hold,
            "prediction": {"text": str((data.get("prediction") or {}).get("text", "")).strip()[:300], "directions": dirs},
            "runs": {"run": action["run"], "label": run.get("label", action["run"])},
            "change_mind": str(data.get("change_mind", "")).strip()[:300], "card": card}


def direction_of(flow, ch: str, a, b) -> str | None:
    if not isinstance(a, (int, float)) or not isinstance(b, (int, float)):
        return None
    band = float(measure.sensor(flow.station, ch).get("stable_band") or 0.0)
    return "same" if abs(b - a) <= 2 * band else ("up" if b > a else "down")


def runs_verdict(flow, plan: dict, window: dict) -> dict:
    """Run B's window beside run A's: first the conditions (what stays equal, the window itself), then each
    predicted direction. It never names a cause."""
    st = flow.station
    base = flow.window_by_role("baseline")
    names = ((flow.archetype.get("directions") or {}).get("names")) or {}
    checks = []
    for item in plan["card"]:
        if item["kind"] in ("range", "equals"):
            v = _stat(window, item["channel"])
            ok = v is not None and (item["kind"] == "equals" and v == item["value"] or
                                    item["kind"] == "range" and item["lo"] - 1e-9 <= v <= item["hi"] + 1e-9)
            checks.append({"ok": ok, "condition": True, "missing": v is None,
                           "text": f"{measure.channel_meta(st, item['channel'])['name']} בשתי ההרצות: "
                                   f"{measure.fmt(st, item['channel'], _stat(base, item['channel'])) if isinstance(_stat(base, item['channel']), (int, float)) else _stat(base, item['channel'])}"
                                   f" ← {measure.fmt(st, item['channel'], v) if isinstance(v, (int, float)) else (v if v is not None else 'חסר')}"})
    bad = [c for c in checks if not c["ok"]]
    if not window.get("stable"):
        return {"verdict": "invalid", "checks": checks, "text": "ההשוואה לא תקפה עדיין: " + (window.get("reasons") or ["החלון לא יציב"])[0]}
    found = {}
    for item in plan["card"]:
        if item["kind"] != "direction":
            continue
        a, b = _stat(base, item["channel"]), _stat(window, item["channel"])
        d = direction_of(flow, item["channel"], a, b)
        found[item["role"]] = d
        checks.append({"ok": d == item["direction"], "condition": False, "missing": d is None,
                       "text": f"{_label(flow, item['role'], item['channel'])}: {LTR}{measure.fmt(st, item['channel'], a)}{PDI} ← "
                               f"{LTR}{measure.fmt(st, item['channel'], b)}{PDI} ({names.get(d, 'חסר')}; התחזית: {names.get(item['direction'])})"})
    if bad:
        return {"verdict": "invalid", "checks": checks, "directions": found, "text": f"תנאי ההשוואה לא התקיימו: {bad[0]['text']}"}
    wrong = [c for c in checks if not c["condition"] and not c["ok"]]
    if not wrong:
        return {"verdict": "matches", "checks": checks, "directions": found, "text": "כל הכיוונים שחזיתם תואמים את ההשוואה"}
    return {"verdict": "not_yet", "checks": checks, "directions": found,
            "text": f"{len(wrong)} מתוך {len(found)} כיוונים לא תואמים את התחזית"}


def build(flow, data: dict) -> dict:
    """Check a plan and return it with its acceptance card, or raise PlanError."""
    st, ex = flow.station, flow.ex
    allowed = {a["ref"]: a for a in actions_for(ex, st)}
    refs = data.get("actions") or ([data["action"]] if data.get("action") else [])
    if not refs:
        raise PlanError("two_variables", ["בחרו פעולה אחת לבדיקה"])
    chosen = [allowed.get(r) for r in refs]
    if any(a is None for a in chosen):
        raise PlanError("two_variables", ["הפעולה הזו לא זמינה בתרגיל"])
    varied = {a["control"] for a in chosen if a["type"] == "set_control"}
    if len(refs) > 1:
        raise PlanError("two_variables", ["בחרו שינוי אחד בכל פעם. כך תדעו מה גרם לתוצאה"])
    action = chosen[0]
    if action["type"] == "reveal_source" and action.get("reference"):
        return _build_reference(flow, action, data)
    if action["type"] == "reveal_source" and action.get("record"):
        return _build_record(flow, action, data)
    if action["type"] == "reveal_source":
        return _build_reveal(flow, action, data)
    if action["type"] == "step_series":
        return _build_series(flow, action, data)
    if action["type"] == "compare_runs":
        return _build_runs(flow, action, data)
    hold = [r for r in (data.get("hold") or []) if r in st.get("roles", {})]
    changes = {}
    if action["type"] == "set_control":
        value = data.get("value")
        if (st.get("controls") or {}).get(action["control"], {}).get("kind", "continuous") == "continuous":
            try:
                value = float(value)                  # a recorded branch offers a numeric control as a choice
            except (TypeError, ValueError):
                pass
        changes = {action["control"]: value}
        reasons = flow.engine.check(changes)
        if reasons:
            raise PlanError("two_variables", reasons)
        if action["role"] in hold:
            raise PlanError("two_variables", ["אי אפשר גם לשנות וגם להשאיר קבוע את אותו דבר"])
    pred = data.get("prediction") or {}
    role = pred.get("role")
    if not role or role not in st.get("roles", {}) or not str(data.get("change_mind", "")).strip() \
            or pred.get("half_width") in (None, ""):
        raise PlanError("test_without_prediction", ["כתבו תחזית: איזה אות, איזה ערך תצפו לראות, באיזה טווח, ומה ישנה את דעתכם"])
    ch = first_channel(st, role)
    base, change = flow.window_by_role("baseline"), flow.window_by_role("change")
    expect = pred.get("expect", "baseline")
    center = {"baseline": _stat(base, ch), "change": _stat(change, ch)}.get(expect)
    if expect == "value":
        center = float(pred.get("value"))
    if center is None:
        raise PlanError("test_without_prediction", ["אין עדיין מדידה שאפשר להשוות אליה"])
    half = abs(float(pred["half_width"]))
    b, c = _stat(base, ch), _stat(change, ch)
    expected_change = (c - b) if isinstance(b, (int, float)) and isinstance(c, (int, float)) else None
    plaus = measure.tolerance(st, ch, half, expected_change)
    if not plaus["ok"]:
        raise PlanError("test_without_prediction", [f"הטווח שקבעתם {plaus['text']}"])
    card = []
    label = lambda role, ch: _label(flow, role, ch)   # noqa: E731

    card += _hold_items(flow, hold, base)
    if action["type"] == "set_control" and action.get("role") and recorded(flow, first_channel(st, action["role"])):
        rc = first_channel(st, action["role"])
        card.append({"role": action["role"], "channel": rc, "kind": "equals", "value": changes[action["control"]],
                     "text": f"{label(action['role'], rc)}: {measure.value_text(st, rc, changes[action['control']])}"})
    meta = {**measure.channel_meta(st, ch), "name": label(role, ch)}
    card.append({"role": role, "channel": ch, "kind": "target", "lo": center - half, "hi": center + half,
                 "text": f"{meta['name']} לאימות: {measure.fmt(st, ch, center - half)} עד {measure.fmt(st, ch, center + half)}"})
    card.append({"kind": "stable", "seconds": flow.window_s, "text": f"חלון יציב של {flow.window_s:g} שניות"})
    return {"action": action, "changes": changes, "hold": hold, "prediction": {**pred, "channel": ch, "center": center},
            "change_mind": str(data.get("change_mind", "")).strip()[:300], "card": card}


def verdict(flow, plan: dict, window: dict) -> dict:
    """The verdict of a verification window against the card, in the order of the documents: conditions
    of the test, the window itself, then the predicted value (docs/21, section 9.5). It never names a cause."""
    st = flow.station
    checks = []
    for item in plan["card"]:
        if item["kind"] in ("range", "equals"):
            v = _stat(window, item["channel"])
            ok = v is not None and (item["kind"] == "equals" and v == item["value"] or
                                    item["kind"] == "range" and item["lo"] - 1e-9 <= v <= item["hi"] + 1e-9)
            name = measure.channel_meta(st, item["channel"])["name"]
            checks.append({"ok": ok, "text": f"{name}: {LTR + measure.fmt(st, item['channel'], v) + PDI if isinstance(v, (int, float)) else (measure.value_text(st, item['channel'], v) if v is not None else 'חסר')}",
                           "condition": True, "missing": v is None})
    missing = [c for c in checks if c["missing"]]
    if missing:
        return {"verdict": "invalid", "checks": checks, "text": f"הבדיקה לא תקפה עדיין: חסר {missing[0]['text'].split(':')[0]}"}
    if not window.get("stable"):
        return {"verdict": "invalid", "checks": checks, "text": "הבדיקה לא תקפה עדיין: " + (window.get("reasons") or ["החלון לא יציב"])[0]}
    bad = [c for c in checks if not c["ok"]]
    target = next(i for i in plan["card"] if i["kind"] == "target")
    v = _stat(window, target["channel"])
    in_range = v is not None and target["lo"] - 1e-9 <= v <= target["hi"] + 1e-9
    checks.append({"ok": in_range, "text": f"{measure.channel_meta(st, target['channel'])['name']}: {LTR}{measure.fmt(st, target['channel'], v)}{PDI}"
                   f" (הטווח שקבעתם: {LTR}{measure.fmt(st, target['channel'], target['lo'])}{PDI} עד {LTR}{measure.fmt(st, target['channel'], target['hi'])}{PDI})",
                   "condition": False, "missing": False})
    if bad:
        return {"verdict": "invalid", "checks": checks, "text": f"תנאי הבדיקה לא התקיימו: {bad[0]['text']}"}
    if in_range:
        return {"verdict": "matches", "checks": checks, "text": "מדידת האימות תואמת את התחזית"}
    return {"verdict": "not_yet", "checks": checks, "text": "התחזית טרם אומתה"}
