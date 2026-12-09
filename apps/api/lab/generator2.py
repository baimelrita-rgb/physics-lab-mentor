"""The exercise generator v2 (docs/21, section 2.5; docs/23, stage 6).

    archetype × station type × (control) × level  ->  exercise + scenario + validator report

The structure is derived in code from brain 2 (controls, the model's operating points, the envelope);
the words come from the archetype's templates (the AI gateway may rephrase them later, never the answer).
A proposal passes the same checks as a hand-written exercise: schema and cross references, solvable by a
simulated group, discriminating (testing the wrong explanation does not match), a visible change, inside
the envelope, no leak words, the level, and not a duplicate. Nothing here names a station or a channel.
"""
from __future__ import annotations

import copy
import hashlib
import re
import time
from pathlib import Path

import yaml

from . import brains, content, contracts, measure, tests_plan
from .flow import loader
from .flow.student_sim import solve
from .run import SimSource, RunEngine, StationModel

PROPOSALS = contracts.CONTENT / "proposals"


class GeneratorError(ValueError):
    pass


def _nice(v: float, step: float | None) -> float:
    if step:
        v = round(v / step) * step
    return float(f"{v:.6g}")


def _initial_and_change(spec: dict) -> tuple:
    if spec.get("kind") == "level":
        vals = spec.get("values") or []
        if len(vals) < 2:
            raise GeneratorError("לבקרה יש פחות משתי רמות")
        return vals[0], vals[1]
    lo, hi = spec["range"]
    a = _nice(lo + 0.625 * (hi - lo), spec.get("step"))
    b = _nice(min(hi, a + 0.25 * (hi - lo)), spec.get("step"))
    return a, b


def _fill(t: str, slots: dict) -> str:
    return re.sub(r"\{(\w+)\}", lambda m: str(slots.get(m.group(1), m.group(0))), t)


def generate(archetype_id: str, station_id: str, control: str | None = None, level: str | None = None) -> dict:
    a = loader.archetype(archetype_id)
    if "set_control" not in a.get("tests_allowed", []):
        raise GeneratorError("המחולל יודע לבנות כרגע תרגילי התערבות (ארכיטיפ שבדיקתו משנה בקרה)")
    st = brains.station(station_id)
    controls = {k: c for k, c in (st.get("controls") or {}).items() if c.get("cause")}
    if not controls:
        raise GeneratorError("לעמדה אין בקרות עם השערה (cause) במוח 2")
    control = control or next(iter(controls))
    if control not in controls:
        raise GeneratorError(f"{control} אינה בקרה של העמדה")
    initial = {k: _initial_and_change(c)[0] for k, c in (st.get("controls") or {}).items()}
    to = _initial_and_change(controls[control])[1]
    model = StationModel(st, initial)
    before, after = model.operating_point(initial), model.operating_point({**initial, control: to})
    # which roles move, which stay (numbers only), judged by the station's own stable bands
    moved, steady = [], []
    for r, v0 in before.items():
        v1 = after.get(r)
        if not isinstance(v0, (int, float)) or not isinstance(v1, (int, float)):
            continue
        ch = st["roles"][r][0]
        band = float(measure.sensor(st, ch).get("stable_band") or 0.0) or 1e-6
        (moved if abs(v1 - v0) > 3 * band else steady).append((abs(v1 - v0) / band, r))
    moved.sort(reverse=True)
    if not moved:
        raise GeneratorError("השינוי בבקרה לא משנה אף אות בעמדה")
    control_role = tests_plan.role_of_control(st, control)
    sym_pref = [r for r in st.get("symptom_roles", []) if r in {m[1] for m in moved}]
    symptom = sym_pref[0] if sym_pref else next(r for _, r in moved if r != control_role)
    guards = [r for r in st.get("guard_roles", []) if r in {s[1] for s in steady}] or [r for _, r in steady][:1]
    other_roles = [tests_plan.role_of_control(st, k) for k in controls if k != control]
    suggested = list(dict.fromkeys(r for r in [control_role, *other_roles, *[r for _, r in moved]] if r and r not in [symptom, *guards]))
    cause = controls[control]["cause"]
    hyps = brains.knowledge()["hypotheses"]
    codes = list(dict.fromkeys([cause, *[c["cause"] for c in controls.values()], *(hyps.get(cause, {}).get("confusions") or {}),
                                *[h for h, v in hyps.items() if v.get("kind") == "none"]]))
    names = st.get("role_names") or {}
    spec = controls[control]
    unit = f" {spec.get('unit')}" if spec.get("unit") else ""
    gender = measure.channel_meta(st, st["roles"][symptom][0]).get("gender", "m")
    may = {"f": "עשויה להשתנות", "fpl": "עשויות להשתנות", "mpl": "עשויים להשתנות"}.get(gender, "עשוי להשתנות")
    verb = {"f": "השתנתה", "fpl": "השתנו", "mpl": "השתנו"}
    changed, symptom_changed = verb.get(spec.get("gender", "m"), "השתנה"), verb.get(gender, "השתנה")
    slots = {"symptom": names.get(symptom, symptom), "control": spec.get("label", control), "may_change": may, "changed": changed, "symptom_changed": symptom_changed,
             "from": f"{(spec.get('labels') or {}).get(initial[control], initial[control])}{unit}",
             "to": f"{(spec.get('labels') or {}).get(to, to)}{unit}"}
    tpl = a.get("generator") or {}
    digest = hashlib.sha256(f"{archetype_id}|{station_id}|{control}|{initial}|{to}|{level}".encode()).hexdigest()[:6].upper()
    xid, sid = f"EXG-{digest}", f"SCG-{digest}"
    scenario = {"id": sid, "station": station_id, "title": f"נוצר במחולל: {slots['control']} {slots['from']} → {slots['to']}",
                "seed": int(digest, 16) % 100000, "duration_s": 180, "dt": 1.0, "initial": initial,
                "events": [{"id": "EV-CHANGE", "when": {"after": "baseline_saved", "delay_s": 3}, "set": {control: to},
                            "log": f"{spec.get('label', control)} השתנתה".replace("השתנתה", "השתנה") if spec.get("kind") != "level" else f"{spec.get('label', control)} {'שונתה' if spec.get('gender') == 'f' else 'שונו' if spec.get('gender') in ('mpl', 'fpl') else 'שונה'}",
                            "visible_to": "student"}]}
    exercise = {"id": xid, "archetype": archetype_id, "station": station_id, "status": "draft",
                "source": {"kind": "sim", "scenario": sid}, "concepts": list(hyps.get(cause, {}).get("concepts", [])),
                "title": _fill(tpl.get("title", "{symptom}"), slots),
                "signals": {"required": [*guards, symptom], "suggested": suggested},
                "change": {"by": "scripted", "event": "EV-CHANGE"},
                "actions": {"allow": [f"set_control:{k}" for k in controls]},
                "acceptance": {"hold": guards},
                "hypotheses": {"codes": codes, "min_count": 2},
                "texts": {"task": _fill(tpl.get("task", ""), slots)},
                "key": {"cause": cause, "control": control, "conclusion": _fill(tpl.get("conclusion", ""), slots)},
                "generated_by": {"archetype": archetype_id, "station": station_id, "control": control, "level": level or "",
                                 "at": time.strftime("%Y-%m-%d %H:%M")}}
    if level:
        exercise["level"] = level
    return {"id": xid, "exercise": exercise, "scenario": scenario, "report": validate(exercise, scenario, level)}


def validate(ex: dict, sc: dict, level: str | None = None) -> list[dict]:
    """The validators of docs/21 section 2.5, each {check, ok, detail} in Hebrew for the content tab."""
    out = []

    def add(check, ok, detail=""):
        out.append({"check": check, "ok": bool(ok), "detail": detail})

    loaded = {k: contracts._load_dir(k) for k in contracts.DIRS}
    loaded["exercise"] = {**loaded["exercise"], ex["id"]: (Path(f"{ex['id']}.yaml"), ex)}
    loaded["scenario"] = {**loaded["scenario"], sc["id"]: (Path(f"{sc['id']}.yaml"), sc)}
    problems = [p for p in contracts.check_docs(loaded) if ex["id"] in p or sc["id"] in p]
    add("מבנה והפניות", not problems, "; ".join(problems[:3]))
    st = brains.station(ex["station"])
    src = SimSource(st, sc)
    eng = RunEngine(src, lambda: 0.0)
    reasons = [r for ev in sc.get("events", []) for r in eng.check(ev.get("set") or {})]
    add("מעטפת בטיחות", not reasons, "; ".join(reasons[:2]))
    right = solve(ex, scenario=sc)
    add("פתיר", right["ended"] == "done", "קבוצה מדומה מסיימת" if right["ended"] == "done" else "; ".join(right["reasons"][:2]))
    wrong = solve(ex, scenario=sc, wrong=True)
    add("מבחין בין הסברים", wrong["verdict"] != "matches", "בדיקה של ההסבר השגוי לא מאומתת" if wrong["verdict"] != "matches" else "גם הבדיקה השגויה מאומתת")
    leaks = brains.knowledge()["hypotheses"].get(ex["key"]["cause"], {}).get("leak_terms", [])
    student_text = " ".join([ex["title"], (ex.get("texts") or {}).get("task", ""), *[e.get("log", "") for e in sc.get("events", [])]])
    hit = [t for t in leaks if t in student_text]
    add("לא חושף את התשובה", not hit, ", ".join(hit))
    if level:
        late = [c for c in ex.get("concepts", []) if brains._rank(brains.concept_level(c) or level) > brains._rank(level)]
        add("מתאים לרמה", not late, ", ".join(late))
    same = [x for x, d in loader.exercises().items() if d.get("generated_by", {}).get("control") == ex["generated_by"]["control"]
            and d.get("station") == ex["station"] and d.get("archetype") == ex["archetype"] and x != ex["id"]]
    add("לא כפול", not same, ", ".join(same))
    return out


def _tenant_ok(doc: dict, tenant: str) -> bool:
    return doc.get("tenant", content.DEFAULT_TENANT) == tenant


def save(proposal: dict, tenant: str = content.DEFAULT_TENANT) -> str:
    """A proposal belongs to the school that asked for it (a shared server, no sharing between schools)."""
    proposal["tenant"] = tenant
    PROPOSALS.mkdir(parents=True, exist_ok=True)
    (PROPOSALS / f"{proposal['id']}.yaml").write_text(yaml.safe_dump(proposal, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return proposal["id"]


def proposals(tenant: str = content.DEFAULT_TENANT) -> list[dict]:
    if not PROPOSALS.exists():
        return []
    return [d for d in (yaml.safe_load(p.read_text(encoding="utf-8")) for p in sorted(PROPOSALS.glob("*.yaml")))
            if _tenant_ok(d, tenant)]


def accept(pid: str, tenant: str = content.DEFAULT_TENANT) -> str:
    """Adds a proposal that passed every check to the school's library, as a draft exercise with its scenario."""
    p = PROPOSALS / f"{pid}.yaml"
    prop = yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else None
    if not prop or not _tenant_ok(prop, tenant):
        raise GeneratorError("ההצעה לא נמצאה")
    if tenant != content.DEFAULT_TENANT:
        prop["exercise"]["tenant"] = tenant
    if not all(r["ok"] for r in prop["report"]):
        raise GeneratorError("אפשר להוסיף לספרייה רק הצעה שעברה את כל הבדיקות")
    for kind, doc in (("scenario", prop["scenario"]), ("exercise", prop["exercise"])):
        d = contracts.DIRS[kind]
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{doc['id']}.yaml").write_text("# נוצר במחולל התרגילים (docs/21, סעיף 2.5)\n" +
                                             yaml.safe_dump(doc, allow_unicode=True, sort_keys=False), encoding="utf-8")
    p.unlink()
    loader.reload()
    return prop["exercise"]["id"]


def drop(pid: str, tenant: str = content.DEFAULT_TENANT):
    p = PROPOSALS / f"{pid}.yaml"
    if p.exists() and _tenant_ok(yaml.safe_load(p.read_text(encoding="utf-8")) or {}, tenant):
        p.unlink()


def copy_of(d: dict) -> dict:
    return copy.deepcopy(d)
