"""Advance rules as data (docs/21, section 6). A closed set of predicates, registered in the registry;
an archetype combines them with all / any / not. They read the flow's records, never a channel name."""
from __future__ import annotations

from .. import registry


def holds(rule: dict | None, f) -> bool:
    if not rule:
        return True
    if "all" in rule:
        return all(holds(r, f) for r in rule["all"])
    if "any" in rule:
        return any(holds(r, f) for r in rule["any"])
    if "not" in rule:
        return not holds(rule["not"], f)
    name = next(k for k in rule if k in PREDICATES)
    return PREDICATES[name](rule, f)


def _saved(rule, f) -> bool:
    role = rule["saved"]
    hits = [w for w in f.rec["windows"] if w.get("role") == role] + [s for s in f.rec["snapshots"] if s.get("label") == role]
    if not hits:
        return False
    return (not rule.get("stable")) or any(h.get("stable", True) for h in hits)


def _count(rule, f) -> bool:
    what = rule["count"]
    n = {"hypotheses": len(f.current_hypotheses()), "signals": len(f.rec["signals"]),
         "predictions": len(f.rec["predictions"]), "windows": len(f.rec["windows"]),
         "snapshots": len(f.rec["snapshots"]), "plans": len(f.rec["plans"]),
         "reveals": len(f.rec.get("reveals", [])), "reveal_times": f.reveal_times(),
         "reference_roles": len({r["role"] for r in f.rec.get("references", [])})}.get(what, 0)
    return n >= rule.get("gte", 1) and n <= rule.get("lte", 10 ** 9)


def _has(rule, f) -> bool:
    what = rule["has"]
    if what == "required_signals":
        return set(f.required_signals()) <= set(f.rec["signals"])
    if what == "task_reason":
        return bool(f.rec.get("task_reason"))
    if what == "prediction":
        return bool(f.rec["predictions"])
    if what == "expectation":
        hs = f.current_hypotheses()
        return bool(hs) and all(h.get("expect") for h in hs)
    if what == "leading":
        hv = f.rec["hypotheses"][-1] if f.rec["hypotheses"] else None
        return bool(hv) and hv.get("leading") is not None
    if what == "test_run":
        # a run of the latest plan, made after the last verdict (a loop back to "test" needs a new plan)
        runs, verdicts = f.rec["runs"], f.rec["verdicts"]
        # (an independent reading gets its verdict at once: it counts until the group loops back)
        return bool(runs) and runs[-1]["plan"] == len(f.rec["plans"]) - 1 and not runs[-1].get("looped") and \
            (not verdicts or runs[-1]["plan"] > verdicts[-1]["plan"] or bool(verdicts[-1].get("immediate")))
    if what == "conclusion":
        return bool((f.rec.get("conclusion") or {}).get("ok"))
    if what == "transfer":
        return bool((f.rec.get("transfer") or {}).get("accepted"))
    return False


def _verdict(rule, f) -> bool:
    return bool(f.rec["verdicts"]) and f.rec["verdicts"][-1]["verdict"] == rule["verdict"]


def _stable(rule, f) -> bool:
    ws = [w for w in f.rec["windows"] if w.get("role") == rule["stable"]]
    return bool(ws) and ws[-1].get("stable")


def _level_at_least(rule, f) -> bool:
    from .. import brains
    ids = brains.level_ids()
    return f.level in ids and ids.index(f.level) >= ids.index(rule["level_at_least"])


def _teacher_ok(rule, f) -> bool:
    return bool(f.rec.get("teacher_ok", {}).get(rule["teacher_ok"]))


def _module_on(rule, f) -> bool:
    mods = f.modules or {}
    return bool(mods.get(rule["module_on"])) if isinstance(mods, dict) else rule["module_on"] in mods


PREDICATES = {"saved": _saved, "count": _count, "has": _has, "verdict": _verdict, "stable": _stable,
              "level_at_least": _level_at_least, "teacher_ok": _teacher_ok, "module_on": _module_on}
for _n, _fn in PREDICATES.items():
    registry.implement("predicate", _n, _fn)
