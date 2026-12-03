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


def actions_for(ex: dict, station: dict) -> list[dict]:
    """The actions the tablet offers, built from the exercise's allowed list and brain 2."""
    out = []
    for ref in (ex.get("actions") or {}).get("allow", []):
        kind, _, param = ref.partition(":")
        if kind == "set_control":
            c = (station.get("controls") or {}).get(param, {})
            out.append({"ref": ref, "type": kind, "control": param, "label": f"שינוי {c.get('label', param)}",
                        "kind": c.get("kind", "continuous"), "values": c.get("values"), "range": c.get("range"),
                        "step": c.get("step"), "unit": c.get("unit", ""), "role": role_of_control(station, param)})
        elif kind == "reveal_source":
            ins = (station.get("instruments") or {}).get(param, {})
            out.append({"ref": ref, "type": kind, "instrument": param, "label": f"השוואה למקור עצמאי · {ins.get('name', param)}",
                        "role": ins.get("measures"), "instances": instrument_channels(station, param)})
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
               "text": f"{reading['station_name']} בעמדה, שנייה {reading['t']:.1f}: {measure.fmt(st, reading['station_channel'], reading['station_value'])}"},
              {"ok": ok, "condition": False,
               "text": f"{reading['name']}, שנייה {reading['t']:.1f}: {measure.fmt(st, reading['channel'], v)}"
                       f" (הטווח שקבעתם: {measure.fmt(st, reading['channel'], lo)} עד {measure.fmt(st, reading['channel'], hi)})"}]
    if ok:
        return {"verdict": "matches", "checks": checks, "text": "הקריאה העצמאית תואמת את התחזית"}
    return {"verdict": "not_yet", "checks": checks, "text": "הקריאה העצמאית לא בטווח שקבעתם: התחזית טרם אומתה"}


def _stat(w: dict | None, ch: str):
    if not w:
        return None
    s = (w.get("channels") or {}).get(ch)
    return None if s is None else s.get("mean")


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
    if action["type"] == "reveal_source":
        return _build_reveal(flow, action, data)
    hold = [r for r in (data.get("hold") or []) if r in st.get("roles", {})]
    changes = {}
    if action["type"] == "set_control":
        value = data.get("value")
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
    tol = (ex.get("acceptance") or {}).get("tolerance") or {}
    def label(role, ch):
        """A role with one channel is called by its role name on the tablet; an instance by its channel."""
        return flow.role_name(role) if len(st["roles"].get(role, [])) == 1 else measure.channel_meta(st, ch)["name"]

    for r in hold:
        hc = first_channel(st, r)
        meta = {**measure.channel_meta(st, hc), "name": label(r, hc)}
        bv = _stat(base, hc)
        if meta.get("kind") != "continuous" or not isinstance(bv, (int, float)):
            card.append({"role": r, "channel": hc, "kind": "equals", "value": bv,
                         "text": f"{meta['name']}: {bv if bv is not None else '—'} (כמו בבסיס)"})
        else:
            t = float(tol.get(r) or measure.sensor(st, hc).get("stable_band") or 0.0)
            card.append({"role": r, "channel": hc, "kind": "range", "lo": bv - t, "hi": bv + t,
                         "text": f"{meta['name']}: {measure.fmt(st, hc, bv - t)} עד {measure.fmt(st, hc, bv + t)} (נשאר קבוע)"})
    if action["type"] == "set_control" and action.get("role"):
        rc = first_channel(st, action["role"])
        card.append({"role": action["role"], "channel": rc, "kind": "equals", "value": changes[action["control"]],
                     "text": f"{label(action['role'], rc)}: {changes[action['control']]}"})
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
            checks.append({"ok": ok, "text": f"{name}: {measure.fmt(st, item['channel'], v) if isinstance(v, (int, float)) else (v if v is not None else 'חסר')}",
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
    checks.append({"ok": in_range, "text": f"{measure.channel_meta(st, target['channel'])['name']}: {measure.fmt(st, target['channel'], v)}"
                   f" (הטווח שקבעתם: {measure.fmt(st, target['channel'], target['lo'])} עד {measure.fmt(st, target['channel'], target['hi'])})",
                   "condition": False, "missing": False})
    if bad:
        return {"verdict": "invalid", "checks": checks, "text": f"תנאי הבדיקה לא התקיימו: {bad[0]['text']}"}
    if in_range:
        return {"verdict": "matches", "checks": checks, "text": "מדידת האימות תואמת את התחזית"}
    return {"verdict": "not_yet", "checks": checks, "text": "התחזית טרם אומתה"}
