"""The component registry (docs/21, section 3; docs/23, stage 1).

The structure layer is a closed set of named, versioned components. Content (archetypes, exercises,
scenarios, stations) may use only what is registered here, and the content checks reject anything else.
A new component is code and a new entry here; a new archetype, exercise or station is data only.

Each entry: kind, name, version, params (a JSON Schema fragment for its config in content), and a
plain description. Implementations attach later (`implement`), stage by stage; `implemented` says which
are live, so a content file can be validated today and run once its components exist.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

KINDS = ("step", "action", "predicate", "model", "fault", "ability_rule", "trigger", "widget", "capture", "verify")


@dataclass
class Component:
    kind: str
    name: str
    version: int
    description: str
    params: dict = field(default_factory=dict)
    impl: Callable[..., Any] | None = None

    @property
    def implemented(self) -> bool:
        return self.impl is not None


_REG: dict[tuple[str, str], Component] = {}


def register(kind: str, name: str, version: int, description: str, params: dict | None = None) -> Component:
    if kind not in KINDS:
        raise ValueError(f"unknown component kind {kind}")
    c = Component(kind, name, version, description, params or {})
    _REG[(kind, name)] = c
    return c


def implement(kind: str, name: str, fn: Callable[..., Any]) -> None:
    _REG[(kind, name)].impl = fn


def get(kind: str, name: str) -> Component | None:
    return _REG.get((kind, name))


def names(kind: str) -> list[str]:
    return sorted(n for k, n in _REG if k == kind)


def versions(kind: str, used: list[str]) -> dict[str, int]:
    """The versions an exercise pins (docs/21, section 6: an exercise is locked to its components)."""
    return {n: _REG[(kind, n)].version for n in used if (kind, n) in _REG}


def catalog() -> list[dict]:
    return [{"kind": c.kind, "name": c.name, "version": c.version, "description": c.description,
             "implemented": c.implemented} for c in sorted(_REG.values(), key=lambda c: (c.kind, c.name))]


# ---------------------------------------------------------------- the closed set (stage 1: declared)
# Step types: the building blocks of the eight phases of the flow skeleton (docs/21, section 6).
for _n, _d in [
    ("briefing", "אישור תדריך בטיחות של העמדה"),
    ("background", "כרטיסי רקע לפי רמה, לא חוסם"),
    ("readiness_check", "שאלת מוכנות קצרה, לא חוסמת"),
    ("choose_signals", "בחירת האותות להשוואה"),
    ("predict", "תחזית: טקסט, כיוון לכל אות, ציור אופציונלי"),
    ("capture", "שמירת מדידה: חלון יציב או שורת מדידה"),
    ("await_change", "המתנה לשינוי: מתוסרט, מורה, תלמיד או אין"),
    ("hypothesize", "השערות בכתיבה חופשית, עם ציפייה לכל אחת והסבר מוביל"),
    ("plan_test", "הצעת בדיקה: פעולה אחת, מה נשאר קבוע, תחזית, טווח קבלה"),
    ("run_test", "ביצוע הבדיקה דרך מנוע ההרצה"),
    ("verify", "אימות: חלון, זוג קריאות או התאמת סדרה, והכרעה"),
    ("conclude", "מסקנה עם מספרים, יחידות ושורות מהטבלה"),
    ("transfer", "שאלת העברה עם בדיקת מושגים"),
    ("recheck", "בדיקה חוזרת באותו מקור עצמאי, ברגע אחר"),
]:
    register("step", _n, 1, _d)

# Action types of a test (docs/21, section 9.1). Parameters are filled from brain 2 and the exercise.
register("action", "set_control", 1, "שינוי בקרה אחת לערך או לרמה",
         {"type": "object", "required": ["control"], "properties": {"control": {"type": "string"}, "values": {"type": "array"}}})
register("action", "reveal_source", 1, "חשיפת קריאה ממכשיר ייחוס, לפי מופע וזמן",
         {"type": "object", "properties": {"instrument": {"type": "string"}}})
register("action", "show_channel", 1, "הוספת ערוץ לתצוגה, או \"לא הוקלט\"",
         {"type": "object", "properties": {"channels": {"type": "array", "items": {"type": "string"}}}})
register("action", "compare_runs", 1, "השוואה בין שתי הרצות או שני תנאים")
register("action", "step_series", 1, "סדרת ערכים לבקרה אחת (אפיון קשר)",
         {"type": "object", "required": ["control"], "properties": {"control": {"type": "string"}, "values": {"type": "array"}}})
register("action", "wait", 1, "המתנה")

# Predicates of the advance rules (docs/21, section 6). A closed set: an unknown name is rejected.
for _n, _d in [
    ("saved", "נשמרה רשומה בתפקיד (בסיס, שינוי, אימות…), אופציונלית יציבה"),
    ("count", "מספר רשומות מסוג מסוים"),
    ("stable", "החלון האחרון בתפקיד יציב"),
    ("verdict", "ההכרעה האחרונה"),
    ("has", "שדה מולא (ציפייה לכל השערה, תחזית…)"),
    ("level_at_least", "רמת השיעור"),
    ("teacher_ok", "המורה אישר/ה"),
    ("module_on", "מודול פעיל בשיעור"),
]:
    register("predicate", _n, 1, _d)

# Station model kinds (docs/21, section 4.2).
register("model", "table", 1, "נקודות עבודה מכוילות לכל צירוף בקרות")
register("model", "expr", 1, "ביטויים ב־CEL (אותה שפה כמו המעטפה)")
register("model", "table+expr", 1, "טבלה, והשלמה בביטויים לנקודה שאינה בטבלה")
register("model", "plugin", 1, "מודול Python רשום, לפיזיקה מורכבת")

# Fault transforms, by layer (truth / reported / reference).
for _n, _d in [
    ("zero", "הערך יורד לאפס"), ("offset", "הזזה קבועה"), ("scale", "הכפלה במקדם"),
    ("missing", "אין דגימה"), ("stale", "הערך המוצג נמדד ברגע מוקדם"), ("freeze", "הערך קופא"),
    ("state", "מעבר מצב (למשל חסימת יציאה)"), ("couple", "שינוי בערוץ אחד גורר שינוי באחרים לפי מקדם"),
]:
    register("fault", _n, 1, _d)

# Capture kinds and verify kinds.
register("capture", "window", 1, "חלון יציב באורך קבוע")
register("capture", "snapshot", 1, "שורת מדידה: כל האותות באותה דגימה")
register("verify", "window", 1, "חלון אימות מול טווח הקבלה")
register("verify", "pair", 1, "זוג קריאות מותאם (אותו מופע, רגע, גודל ויחידה)")
register("verify", "series_fit", 1, "התאמת קשר בסדרת מדידות")
register("verify", "reference", 1, "מדידה מול ערך ממסמך ייחוס (לוחית, דף נתונים), כיחס")
register("verify", "runs", 1, "שתי הרצות זו לצד זו: כיוון השינוי של כל גודל")

# Ability rules: how an ability of the rubric is computed from the flow records (docs/21, section 11).
for _n, _d in [
    ("valid_measurements", "החלונות והשורות שנשמרו תקפים (יציבים, מותאמים)"),
    ("one_variable", "הבדיקה שינתה משתנה אחד בלבד"),
    ("prediction_first", "תחזית נרשמה לפני הבדיקה"),
    ("conclusion_with_units", "מסקנה עם מספרים ויחידות שמצביעה על שורות"),
    ("event_order", "האירועים מוקמו נכון על ציר הזמן"),
    ("matched_comparison", "השוואה באותו מופע, רגע ויחידה"),
    ("independent_check", "אימות במקור עצמאי"),
    ("recheck_other_time", "בדיקה חוזרת בזמן אחר"),
    ("scope_of_conclusion", "מסקנה בהיקף שהנתונים מצדיקים"),
    ("reference_choice", "בחירת ערך ייחוס נכון"),
    ("reference_conclusion", "מסקנה שמשווה לערך הנקוב במספרים"),
    ("parallel_comparison", "השוואה מקבילה בין הרצות"),
    ("quantitative_conclusion", "מסקנה כמותית על קשר"),
    ("shape_prediction", "תחזית לצורת הקשר"),
]:
    register("ability_rule", _n, 1, _d)

# Mentor triggers (docs/21, section 10.2). Texts are templates in the archetype.
for _n, _d in [
    ("transition_point", "נקודה או חלון מיד אחרי שינוי"),
    ("single_signal_reason", "נימוק שמזכיר אות אחד"),
    ("guess_without_evidence", "השערה בלי ציפייה או בלי ראיה"),
    ("test_without_prediction", "ניסיון לאשר בדיקה בלי תחזית"),
    ("two_variables", "בדיקה שמשנה יותר ממשתנה אחד"),
    ("result_arrived", "הכרעה זמינה"),
    ("after_trip_only", "כל השורות אחרי מעבר מצב (עצירה)"),
    ("command_as_measure", "פקודה מתועדת נלקחה כמדידה"),
    ("mismatch_pair", "זוג קריאות לא מותאם"),
    ("claims_name", "שם לתקלה בלי זוג קריאות"),
    ("missing_info", "חסר ערוץ או ייחוס"),
    ("wrong_reference", "ערך ייחוס של גודל אחר או ביחידות אחרות"),
    ("overclaim", "מסקנה רחבה ממה שהנתונים מראים"),
]:
    register("trigger", _n, 1, _d)

# Widgets of the schema-driven workbench (docs/22, section 0), by channel kind and parameter type.
for _n, _d in [
    ("continuous", "גרף קו"), ("step", "גרף מדרגות"), ("categorical", "פס מצבים"),
    ("param_control", "בורר ערכים לבקרה"), ("param_instance", "בורר מופעים"), ("param_time", "בורר זמן"),
    ("param_instrument", "בורר מקור"),
]:
    register("widget", _n, 1, _d)
