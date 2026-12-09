"""Content contracts (docs/21, sections 3 and 7; docs/23, stage 1).

JSON Schemas for every kind of content the structure reads: station types (brain 2), recording file
formats, archetypes, exercises (v2) and scenarios (brain 3). Names of components (steps, actions,
predicates, model kinds, faults, ability rules, triggers) are enums taken from the registry, so content
can use only what the structure knows. `check_content()` validates the files and their cross references;
`brains.problems()` runs it, so the server refuses to start on broken content, and the tests run it too.
"""
from __future__ import annotations

import re
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator

from . import registry

CONTENT = Path(__file__).resolve().parents[3] / "content"
DIRS = {
    "station": CONTENT / "brains" / "stations",
    "format": CONTENT / "brains" / "formats",
    "scenario": CONTENT / "brains" / "scenarios",
    "archetype": CONTENT / "archetypes",
    "exercise": CONTENT / "exercises",
}

_STR = {"type": "string", "minLength": 1}
_STRS = {"type": "array", "items": _STR}
_NUM = {"type": "number"}


def _enum(kind: str) -> dict:
    return {"type": "string", "enum": registry.names(kind)}


def _predicate() -> dict:
    """An advance rule: {all: [...]}, {any: [...]}, {not: ...}, or {<registered predicate>: args}."""
    return {"$defs": {"p": {"type": "object", "minProperties": 1, "maxProperties": 2, "properties": {
        "all": {"type": "array", "items": {"$ref": "#/$defs/p"}},
        "any": {"type": "array", "items": {"$ref": "#/$defs/p"}},
        "not": {"$ref": "#/$defs/p"},
        **{n: {} for n in registry.names("predicate")},
        # modifiers that go with a predicate in the same object
        "gte": _NUM, "lte": _NUM, "stable": {"type": "boolean"}, "for": _STR, "role": _STR, "of": _STR,
    }, "additionalProperties": False}}}


def station_schema() -> dict:
    return {
        "type": "object", "required": ["id", "title", "path", "roles"],
        "properties": {
            "id": _STR, "title": _STR, "short": {"type": "string"}, "describe": {"type": "string"},
            "default": {"type": "boolean"}, "setup": {"type": "string"}, "envelope": {"type": "string"},
            "ingest": _STRS,
            "instances": {"type": "array", "items": {"type": "object", "required": ["id", "name", "mode"], "properties": {
                "id": _STR, "name": _STR, "mode": {"enum": ["recording", "sim", "live"]}, "status": {"type": "string"},
                "components": _STRS}}},
            "path": {"type": "array", "items": {"type": "object", "required": ["id", "name"]}},
            "roles": {"type": "object", "additionalProperties": _STRS},
            "role_names": {"type": "object", "additionalProperties": _STR},
            "symptom_roles": _STRS, "guard_roles": _STRS, "decisive_roles": _STRS,
            "safety": {"type": "object"}, "station_check": {"type": "array"},
            "channel_attrs": {"type": "object", "additionalProperties": {"type": "object", "properties": {
                "instance": _STR, "value_kind": {"enum": ["rms", "peak", "mean", "instant"]}}}},
            "extra_channels": {"type": "array", "items": {"type": "object", "required": ["key", "name", "source", "kind"],
                "properties": {"key": _STR, "name": _STR, "unit": {"type": "string"},
                               "source": {"enum": ["station", "reference", "command", "state"]},
                               "kind": {"enum": ["continuous", "step", "categorical"]},
                               "instance": _STR, "value_kind": {"enum": ["rms", "peak", "mean", "instant"]}}}},
            "controls": {"type": "object", "additionalProperties": {"type": "object", "required": ["channel"], "properties": {
                "channel": _STR, "label": _STR, "unit": {"type": "string"}, "kind": {"enum": ["continuous", "level"]}, "cause": _STR, "gender": {"enum": ["m", "f", "mpl", "fpl"]},
                "range": {"type": "array", "items": _NUM, "minItems": 2, "maxItems": 2}, "step": _NUM, "values": _STRS,
                "labels": {"type": "object", "additionalProperties": _STR}}}},
            "states": {"type": "object", "additionalProperties": {"type": "object", "required": ["channel", "values"]}},
            "model": {"type": "object", "required": ["kind"], "properties": {
                "kind": _enum("model"), "params": {"type": "object"},
                "table": {"type": "array", "items": {"type": "object", "required": ["when", "set"], "properties": {
                    "when": {"type": "object"}, "set": {"type": "object"}}}},
                "expr": {"type": "object", "additionalProperties": {"type": ["string", "number"]}},
                "roles": {"type": "object", "additionalProperties": {"type": ["string", "number"]}},
                "plugin": _STR, "dynamics": {"type": "object"}}},
            "sensors": {"type": "object", "properties": {"by_role": {"type": "object", "additionalProperties": {
                "type": "object", "properties": {"noise": _NUM, "stable_band": _NUM, "stable_slope": _NUM, "resolution": _NUM}}}}},
            "instruments": {"type": "object", "additionalProperties": {"type": "object", "required": ["name", "measures", "channels"],
                "properties": {"name": _STR, "measures": _STR, "channels": _STRS, "noise": _NUM, "reveal": {"enum": ["gated", "open"]}}}},
            "faults": {"type": "object", "properties": {"allowed": {"type": "array", "items": _enum("fault")}}},
            # the data record: per reading, measured then, missing, or measured earlier (A-MEAS-FAULT on a recording)
            "records": {"type": "object", "additionalProperties": {"type": "object", "required": ["name", "categories"], "properties": {
                "name": _STR, "categories": {"type": "object", "required": ["ok", "missing", "stale"],
                                             "additionalProperties": False, "properties": {k: _STR for k in ("ok", "missing", "stale")}}},
                "additionalProperties": False}},
            # reference documents (nameplate, datasheet): entries compared with a role (A-REFERENCE)
            "references": {"type": "object", "additionalProperties": {"type": "object", "required": ["name", "entries"], "properties": {
                "name": _STR, "entries": {"type": "array", "minItems": 1, "items": {"type": "object", "required": ["id", "name", "unit", "role"],
                    "properties": {"id": _STR, "name": _STR, "unit": {"type": "string"}, "role": {"type": ["string", "null"]},
                                   "param": _STR, "value": _NUM, "note": _STR}, "additionalProperties": False}}}}},
        },
    }


def format_schema() -> dict:
    return {"type": "object", "required": ["id", "fields", "numeric", "run", "time", "timestamp", "station", "origin"],
            "properties": {"id": _STR, "title": {"type": "string"}, "fields": _STRS, "numeric": _STRS, "text_signal": _STRS,
                           "run": _STR, "time": _STR, "timestamp": _STR, "station": _STR, "origin": _STR,
                           "time_step_s": _NUM, "student_hypothesis": _STR, "teacher_prefix": _STR,
                           "encoding": _STR, "require_bom": {"type": "boolean"}}}


PHASES = ["prep", "task", "baseline", "change", "hypothesize", "test", "verify", "conclude"]


def archetype_schema() -> dict:
    step = {"type": "object", "required": ["type"], "properties": {"type": _enum("step"), "config": {"type": "object"}}}
    # "active", not "on": YAML reads a bare `on:` key as the boolean true.
    phase = {"type": "object", "required": ["active"], "properties": {
        "active": {"type": "boolean"}, "title": _STR, "prompt": _STR, "steps": {"type": "array", "items": step},
        "clock": {"enum": ["run", "hold"]},       # does run time move in this phase (docs/21, section 6)
        "advance_when": {"$ref": "#/$defs/p"}}}
    return {
        **_predicate(),
        "type": "object", "required": ["id", "title", "question", "phases", "tests_allowed", "abilities"],
        "properties": {
            "id": _STR, "title": _STR, "question": _STR, "window_s": _NUM,
            "phases": {"type": "object", "required": PHASES, "properties": {p: phase for p in PHASES}, "additionalProperties": False},
            "tests_allowed": {"type": "array", "items": _enum("action"), "minItems": 1},
            "abilities": {"type": "array", "items": _enum("ability_rule"), "minItems": 4, "maxItems": 4},
            "triggers": {"type": "object", "propertyNames": _enum("trigger"),
                         "additionalProperties": {"type": "object", "required": ["move", "text"], "properties": {"move": _STR, "text": _STR}}},
            "hints": {"type": "array", "items": _STR, "maxItems": 3},
            "transfer": {"type": "object", "properties": {"question": _STR, "concepts": _STRS}},
            "scaffolds": {"type": "object", "additionalProperties": {"type": "object"}},
            "generator": {"type": "object", "properties": {"title": _STR, "task": _STR, "conclusion": _STR}},
            "loops": {"type": "object"},
            "scope": {"type": "object", "properties": {"overclaim": _STRS}},
            # the shapes of a relation a group may predict (characterization), and the straight-line threshold
            "shapes": {"type": "object", "required": ["names"], "properties": {
                "linear_r2": _NUM, "names": {"type": "object", "additionalProperties": _STR}}},
            # a measurement against a reference value: "near" is within this fraction (A-REFERENCE)
            "reference": {"type": "object", "required": ["names"], "properties": {
                "near": _NUM, "min_roles": {"type": "integer", "minimum": 1},
                "names": {"type": "object", "required": ["below", "near", "above"], "additionalProperties": _STR}}},
            # the directions a quantity may take between two runs (A-COMPARE-RUNS)
            "directions": {"type": "object", "required": ["names"], "properties": {
                "min_roles": {"type": "integer", "minimum": 1},
                "names": {"type": "object", "required": ["up", "down", "same"], "additionalProperties": _STR}}},
        },
    }


def exercise_schema() -> dict:
    return {
        "type": "object", "required": ["id", "archetype", "station", "source", "title", "signals"],
        "properties": {
            "id": _STR, "archetype": _STR, "station": _STR, "status": {"enum": ["draft", "approved"]},
            "source": {"type": "object", "required": ["kind"], "properties": {
                "kind": {"enum": ["sim", "recording", "live"]}, "scenario": _STR, "run": _STR, "branches": {"type": "object"}}},
            "concepts": _STRS, "level": _STR, "title": _STR,
            "tenant": _STR,              # an exercise a school made with the generator: that school only
            "signals": {"type": "object", "required": ["required"], "properties": {"required": _STRS, "suggested": _STRS}},
            "change": {"type": "object", "properties": {"by": {"enum": ["scripted", "teacher", "student", "none"]}, "event": _STR}},
            "actions": {"type": "object", "properties": {"allow": _STRS}},
            "acceptance": {"type": "object"},
            "extra_scenarios": {"type": "object", "additionalProperties": {
                "type": "object", "required": ["title"], "additionalProperties": False, "properties": {
                    "title": _STR, "note": _STR, "student_text": _STR, "log": _STR, "set": {"type": "object"},
                    "branch": {"type": "object", "required": ["run"], "properties": {"run": _STR, "from_s": {"type": "number"}}}}}},
            "hypotheses": {"type": "object", "properties": {"codes": _STRS, "min_count": {"type": "integer", "minimum": 1}}},
            "texts": {"type": "object", "additionalProperties": {"type": "string"}},
            "key": {"type": "object"},
            "generated_by": {"type": "object"},
            "replaces": _STR,              # the recording exercise this one takes the place of (docs/23, stage 10)
            # the numeric question after the exercise (plan L10); its answer is in key.extension
            "extension": {"type": "object", "required": ["question"], "additionalProperties": False,
                          "properties": {"question": _STR, "unit": {"type": "string"}}},
            # the exercise's own words where its test differs from the archetype's usual one (prompt, title; hints)
            "phases": {"type": "object", "propertyNames": {"enum": PHASES}, "additionalProperties": {
                "type": "object", "properties": {"prompt": _STR, "title": _STR}, "additionalProperties": False}},
            "hints": {"type": "array", "minItems": 1, "items": _STR},
            "triggers": {"type": "object", "additionalProperties": {"type": "object", "required": ["text"],
                                                                    "properties": {"text": _STR}, "additionalProperties": False}},
            # runs after the first (A-COMPARE-RUNS): what the group is told, and what the station is set to
            "runs": {"type": "object", "additionalProperties": {"type": "object", "required": ["label", "set"], "properties": {
                "label": _STR, "text": {"type": "string"}, "set": {"type": "object", "minProperties": 1}}}},
        },
    }


def scenario_schema() -> dict:
    when = {"type": "object", "minProperties": 1, "properties": {
        "at_s": _NUM, "after": _STR, "delay_s": _NUM, "teacher_trigger": {"type": "boolean"}}, "additionalProperties": False}
    inject = {"type": "object", "propertyNames": _enum("fault")}
    return {
        "type": "object", "required": ["id", "station", "seed", "duration_s", "initial"],
        "properties": {
            "id": _STR, "station": _STR, "seed": {"type": "integer"}, "duration_s": _NUM, "dt": _NUM,
            "initial": {"type": "object", "additionalProperties": {"type": ["number", "string"]}},
            "table": {"type": "array", "items": {"type": "object", "required": ["controls", "values"]}},
            "events": {"type": "array", "items": {"type": "object", "required": ["id", "when"], "properties": {
                "id": _STR, "when": when, "set": {"type": "object"}, "inject": inject,
                "then": {"type": "object", "required": ["after_s"], "properties": {
                    "after_s": _NUM, "set": {"type": "object"}, "inject": inject, "log": {"type": "string"}}},
                "log": {"type": "string"}, "visible_to": {"enum": ["student", "teacher"]}}}},
            "title": {"type": "string"}, "table": {"type": "array"},
        },
    }


SCHEMAS = {"station": station_schema, "format": format_schema, "archetype": archetype_schema,
           "exercise": exercise_schema, "scenario": scenario_schema}


def validate(kind: str, doc: dict) -> list[str]:
    v = Draft202012Validator(SCHEMAS[kind]())
    return [f"{'/'.join(str(p) for p in e.absolute_path) or '(שורש)'}: {e.message}" for e in
            sorted(v.iter_errors(doc), key=lambda e: list(map(str, e.absolute_path)))]


def _load_dir(kind: str) -> dict[str, tuple[Path, dict]]:
    d = DIRS[kind]
    out = {}
    for p in sorted(d.glob("*.yaml")) if d.exists() else []:
        doc = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        out[doc.get("id", p.stem)] = (p, doc)
    return out


def check_content() -> list[str]:
    """Schema and cross-reference checks of all structured content. Empty list = consistent."""
    return check_docs({k: _load_dir(k) for k in DIRS})


def check_docs(loaded: dict[str, dict[str, tuple]]) -> list[str]:
    """The same checks on content given in memory ({kind: {id: (path, doc)}}): the generator checks a
    proposal together with everything that is already in the library."""
    out: list[str] = []
    for kind, items in loaded.items():
        for i, (p, doc) in items.items():
            out += [f"{kind} {i} ({p.name}): {m}" for m in validate(kind, doc)]
    stations = {i: d for i, (_, d) in loaded["station"].items()}
    formats = set(loaded["format"])
    archetypes = {i: d for i, (_, d) in loaded["archetype"].items()}
    scenarios = {i: d for i, (_, d) in loaded["scenario"].items()}
    from . import content
    base_channels = set(content.channel_index())

    def channels_of(st: dict) -> set[str]:
        return base_channels | {c["key"] for c in st.get("extra_channels", [])}

    for sid, st in stations.items():
        chs = channels_of(st)
        for f in st.get("ingest", []):
            if f not in formats:
                out.append(f"station {sid}: unknown file format {f}")
        for role, keys in st.get("roles", {}).items():
            out += [f"station {sid}: role {role} channel {k} is not a channel" for k in keys if k not in chs]
            if st.get("role_names") is not None and role not in st["role_names"]:
                out.append(f"station {sid}: role {role} has no name for the tablet (role_names)")
        for name, c in st.get("controls", {}).items():
            if c["channel"] not in chs:
                out.append(f"station {sid}: control {name} channel {c['channel']} is not a channel")
        for name, c in st.get("states", {}).items():
            if c["channel"] not in chs:
                out.append(f"station {sid}: state {name} channel {c['channel']} is not a channel")
        for name, ins in st.get("instruments", {}).items():
            out += [f"station {sid}: instrument {name} channel {k} is not a channel" for k in ins["channels"] if k not in chs]
            if ins["measures"] not in st.get("roles", {}):
                out.append(f"station {sid}: instrument {name} measures unknown role {ins['measures']}")
        for k in st.get("channel_attrs", {}):
            if k not in chs:
                out.append(f"station {sid}: channel_attrs for unknown channel {k}")
        for role in st.get("sensors", {}).get("by_role", {}):
            if role not in st.get("roles", {}):
                out.append(f"station {sid}: sensors for unknown role {role}")
        m = st.get("model") or {}
        for role in (m.get("roles") or {}):
            if role not in st.get("roles", {}):
                out.append(f"station {sid}: model gives a value to unknown role {role}")
        from .expr import ExprError, names as expr_names
        known = set(m.get("params") or {}) | set(st.get("controls", {})) | set(st.get("states", {})) | set(m.get("expr") or {})
        known |= {k for row in m.get("table") or [] for k in row.get("set", {})}
        level_values = {v for c in st.get("controls", {}).values() for v in c.get("values", [])} | \
                       {v for c in st.get("states", {}).values() for v in c.get("values", [])}
        for where, src in [*((f"expr {k}", v) for k, v in (m.get("expr") or {}).items()),
                           *((f"role {k}", v) for k, v in (m.get("roles") or {}).items()),
                           *((f"table {k}", v) for row in m.get("table") or [] for k, v in row.get("set", {}).items())]:
            try:
                unknown = expr_names(src) - known - level_values
            except ExprError as e:
                out.append(f"station {sid}: model {where}: {e}")
                continue
            if unknown:
                out.append(f"station {sid}: model {where} uses unknown names {sorted(unknown)}")
    if len([s for s in stations.values() if s.get("default")]) > 1:
        out.append("stations: more than one station type is marked default")

    for xid, ex in ((i, d) for i, (_, d) in loaded["exercise"].items()):
        a, st = archetypes.get(ex.get("archetype")), stations.get(ex.get("station"))
        if a is None:
            out.append(f"exercise {xid}: unknown archetype {ex.get('archetype')}")
        if st is None:
            out.append(f"exercise {xid}: unknown station {ex.get('station')}")
            continue
        roles = st.get("roles", {})
        for r in (ex.get("signals") or {}).get("required", []) + (ex.get("signals") or {}).get("suggested", []):
            if r not in roles:
                out.append(f"exercise {xid}: signal role {r} is not a role of station {st['id']}")
        for act in (ex.get("actions") or {}).get("allow", []):
            kind, _, param = act.partition(":")
            if a and kind not in a.get("tests_allowed", []):
                out.append(f"exercise {xid}: action {kind} is not allowed by archetype {a['id']}")
            if kind in ("set_control", "step_series") and param and param not in st.get("controls", {}):
                out.append(f"exercise {xid}: control {param} is not a control of station {st['id']}")
            if kind == "reveal_source" and param and not any(param in st.get(k, {}) for k in ("instruments", "references", "records")):
                out.append(f"exercise {xid}: {param} is neither an instrument, a reference document nor a data record of station {st['id']}")
            if kind == "compare_runs" and param not in (ex.get("runs") or {}):
                out.append(f"exercise {xid}: run {param} is not defined in the exercise's runs")
        for key, spec in ((ex.get("source") or {}).get("branches") or {}).items():
            ctl, eq, _ = key.partition("=")
            if not eq or ctl not in st.get("controls", {}):
                out.append(f"exercise {xid}: branch {key} is not control=value of station {st['id']}")
            if not isinstance(spec, dict) or not (spec.get("run") or spec.get("continue")):
                out.append(f"exercise {xid}: branch {key} needs a run or continue: true")
        kind = (ex.get("source") or {}).get("kind")
        for sid, sc in (ex.get("extra_scenarios") or {}).items():
            if bool(sc.get("set")) == bool(sc.get("branch")):
                out.append(f"exercise {xid}: extra scenario {sid} needs either set or branch")
            if sc.get("branch") and kind != "recording":
                out.append(f"exercise {xid}: extra scenario {sid} has a recorded branch in a {kind} exercise")
            for k, v in (sc.get("set") or {}).items():
                if k not in st.get("controls", {}):
                    out.append(f"exercise {xid}: extra scenario {sid} sets {k}, not a control of station {st['id']}")
                elif kind == "recording" and f"{k}={v}" not in ((ex.get("source") or {}).get("branches") or {}):
                    out.append(f"exercise {xid}: extra scenario {sid} sets {k}={v} with no recorded branch")
        if ex.get("extension"):
            kx = (ex.get("key") or {}).get("extension") or {}
            if not isinstance(kx.get("answer"), (int, float)) or not isinstance(kx.get("tolerance", 0), (int, float)):
                out.append(f"exercise {xid}: the extension question needs key.extension with a numeric answer")
        rep = ex.get("replaces")
        if rep and not re.fullmatch(r"EX-\d\d", str(rep)):           # an old exercise id that now opens this one
            out.append(f"exercise {xid}: replaces {rep}, which is not an id of a retired exercise (EX-NN)")
        for trig in (ex.get("triggers") or {}):
            if a and trig not in (a.get("triggers") or {}):
                out.append(f"exercise {xid}: trigger {trig} is not a trigger of archetype {a['id']}")
        for rid, run in (ex.get("runs") or {}).items():
            for k in (run.get("set") or {}):
                if k not in st.get("controls", {}):
                    out.append(f"exercise {xid}: run {rid} sets {k}, not a control of station {st['id']}")
        for doc_id, doc in (st.get("references") or {}).items():
            for e in doc.get("entries", []):
                if e.get("role") and e["role"] not in st.get("roles", {}):
                    out.append(f"station {st['id']}: reference {doc_id}.{e['id']} names unknown role {e['role']}")
                if "value" not in e and e.get("param") not in ((st.get("model") or {}).get("params") or {}):
                    out.append(f"station {st['id']}: reference {doc_id}.{e['id']} has no value and no model param {e.get('param')}")
        src = ex.get("source") or {}
        if src.get("kind") == "sim":
            sc = scenarios.get(src.get("scenario"))
            if sc is None:
                out.append(f"exercise {xid}: unknown scenario {src.get('scenario')}")
            elif sc.get("station") != st["id"]:
                out.append(f"exercise {xid}: scenario {sc['id']} is for station {sc.get('station')}")

    for scid, sc in scenarios.items():
        st = stations.get(sc.get("station"))
        if st is None:
            out.append(f"scenario {scid}: unknown station {sc.get('station')}")
            continue
        controls = st.get("controls", {})
        for k in sc.get("initial", {}):
            if k not in controls:
                out.append(f"scenario {scid}: initial value for unknown control {k}")
        allowed = set((st.get("faults") or {}).get("allowed", []))
        for ev in sc.get("events", []):
            for k in (ev.get("set") or {}):
                if k not in controls and k not in st.get("states", {}):
                    out.append(f"scenario {scid}: event {ev['id']} sets unknown control or state {k}")
            for f in (ev.get("inject") or {}):
                if f not in allowed:
                    out.append(f"scenario {scid}: event {ev['id']} injects fault {f}, not allowed at station {st['id']}")
    return out
