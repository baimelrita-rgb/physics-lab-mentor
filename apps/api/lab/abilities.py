"""The rubric of an inquiry exercise: the four abilities of its archetype (docs/21, section 11).

Each ability is a registered rule computed from the flow's records (never from a channel name), 0–2,
with the reason taken from the records. The teacher confirms; the total (out of 8) feeds the gradebook.
Words (titles, what each score means) are content: content/brains/abilities.yaml.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml

from . import registry

FILE = Path(__file__).resolve().parents[3] / "content" / "brains" / "abilities.yaml"


@lru_cache
def texts() -> dict:
    return yaml.safe_load(FILE.read_text(encoding="utf-8"))["abilities"]


def _valid_measurements(f) -> tuple[int, str]:
    saved = f.rec["windows"] + f.rec["snapshots"]
    if not saved:
        return 0, "לא נשמרה מדידה"
    refused = len(f.rec["refused"])
    return (2, f"{len(saved)} מדידות תקפות, בלי ניסיון שנדחה") if not refused else \
           (1, f"{len(saved)} מדידות תקפות, אחרי {refused} ניסיונות שנדחו")


def _one_variable(f) -> tuple[int, str]:
    if not f.rec["plans"]:
        return 0, "לא הוצעה בדיקה"
    rejected = sum(1 for e in f.rec["log"] if e["type"] == "plan.refused" and e.get("trigger") == "two_variables")
    return (2, "שינוי אחד מההצעה הראשונה") if not rejected else (1, f"שינוי אחד אחרי {rejected} הצעות שנדחו")


def _prediction_first(f) -> tuple[int, str]:
    if not f.rec["plans"]:
        return 0, "אין תחזית לפני בדיקה"
    early = bool(f.rec["predictions"])
    return (2, "תחזית אחרי הבסיס וגם לפני הבדיקה") if early else (1, "תחזית לפני הבדיקה")


def _conclusion_with_units(f) -> tuple[int, str]:
    c = f.rec.get("conclusion")
    if not c:
        return 0, "אין מסקנה"
    n, rows = c.get("numbers_with_units", 0), len(c.get("rows", []))
    if n >= 2 and rows >= 2:
        return 2, f"{n} מספרים עם יחידות, {rows} שורות"
    return 1, f"{n} מספרים עם יחידות, {rows} שורות"


RULES = {"valid_measurements": _valid_measurements, "one_variable": _one_variable,
         "prediction_first": _prediction_first, "conclusion_with_units": _conclusion_with_units}
for _name, _fn in RULES.items():
    registry.implement("ability_rule", _name, _fn)


def suggest(f) -> list[dict]:
    out = []
    for aid in f.archetype["abilities"]:
        rule = RULES.get(aid)
        score, why = rule(f) if rule else (None, "יחושב בשלב מאוחר יותר")
        t = texts().get(aid, {"title": aid, "levels": ["", "", ""]})
        out.append({"id": aid, "title": t["title"], "score": score, "why": why,
                    "meaning": t["levels"][score] if score is not None else ""})
    return out
