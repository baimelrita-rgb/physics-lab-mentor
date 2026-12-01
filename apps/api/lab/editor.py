"""Teacher content editing (UI doc · teacher screens · "content").

Edits are stored as a layer over the repository files (content_overrides.json in the state folder),
with a history of every change. The repository YAML stays the reviewed source of truth: the
teacher can revert an exercise to it, or export the changes to update the repository.

Rules enforced on every save:
- student-facing texts must not contain any of the exercise's leak terms (the answer wall);
- hints are questions (end with "?"), exactly three, short;
- the theory check has 2-4 choices and the right answer is one of them;
- any change returns the exercise to "draft" until a teacher approves it again.
"""
from __future__ import annotations

import copy
import json
import os
import time

import yaml

from . import content

# path -> (label, kind, audience)
EX_FIELDS = {
    "title": ("שם התרגיל", "text", "teacher"),
    "subtitle": ("כותרת משנה", "text", "teacher"),
    "goal": ("מטרה", "text", "student"),
    "check.question": ("שאלת הבנה", "text", "student"),
    "check.choices": ("תשובות לבחירה", "list", "student"),
    "predict.prompt": ("שאלת תחזית", "text", "student"),
    "observe_prompt": ("הנחיה לצפייה", "text", "student"),
    "hints": ("רמזים", "list", "student"),
    "recheck_prompt": ("בדיקה חוזרת", "text", "student"),
    "exit_question": ("שאלת יציאה", "text", "student"),
    "exit_question_simple": ("שאלת יציאה בתצוגה פשוטה", "text", "student"),
    "check.explain": ("הסבר אחרי שתי טעויות בשאלת ההבנה", "text", "student"),
    # Round 2, 6.3: the exercise's details for the teacher, editable here too.
    "meta.minutes": ("משך משוער (דקות)", "text", "teacher"),
    "meta.grades": ("שכבות גיל", "text", "teacher"),
    "meta.prior": ("ידע קודם", "text", "teacher"),
}
KEY_FIELDS = {
    "check_answer": ("התשובה הנכונה", "index", "teacher"),
    "conclusion": ("מסקנה מצופה", "text", "teacher"),
    "leak_terms": ("מילים שאסור למנטור ולתלמיד לראות", "list", "teacher"),
}
MAX_TEXT, MAX_HINT = 400, 220
OPTIONAL = {"exit_question_simple", "check.explain", "meta.minutes", "meta.grades", "meta.prior"}


class EditError(Exception):
    pass


def _save(data: dict):
    f = content.overrides_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, f)
    content.reload()


def _get(d: dict, path: str):
    try:
        return content.get_path(d, path)
    except (KeyError, TypeError):
        return None


def current(eid: str) -> dict:
    ex = content.exercises()["exercises"].get(eid)
    if ex is None:
        raise EditError("exercise not found")
    key = content.answer_key()[eid]
    base_ex = content.base_exercise(eid)
    base_key = content.base_key(eid)
    layer = content.overrides()
    meta = layer.get("meta", {}).get(eid, {})
    fields = []
    for path, (label, kind, aud) in EX_FIELDS.items():
        if path == "recheck_prompt" and "recheck_prompt" not in base_ex:
            continue
        fields.append({"path": path, "label": label, "kind": kind, "audience": aud, "source": "exercise",
                       "value": _get(ex, path), "changed": _get(ex, path) != _get(base_ex, path)})
    for path, (label, kind, aud) in KEY_FIELDS.items():
        fields.append({"path": path, "label": label, "kind": kind, "audience": aud, "source": "key",
                       "value": key.get(path), "changed": key.get(path) != base_key.get(path)})
    return {
        "id": eid, "number": int(eid.split("-")[-1]), "status": ex["status"], "base_status": base_ex["status"],
        "version": version(eid),
        "approved_by": meta.get("approved_by"), "approved_at": meta.get("approved_at"),
        "fields": fields, "errors": validate(eid),
        "fixed": {"recording": ex["recording"], "stop_s": ex["stop_s"], "windows": ex.get("windows"),
                  "cause": content.exercises()["hypotheses"].get(key["cause"], key["cause"]),
                  "evidence": [e["label"] for e in key["evidence"]]},
        "history": [h for h in layer.get("history", []) if h["exercise"] == eid][-30:][::-1],
        # Round 2, 6.3: with review on, a teacher's change waits here until the coordinator approves it.
        "review": review_on(),
        "pending": [{"path": k, "label": (EX_FIELDS.get(k) or KEY_FIELDS.get(k) or (k,))[0], "value": v}
                    for k, v in layer.get("pending", {}).get(eid, {}).items()],
    }


def review_on() -> bool:
    return bool(content.overrides().get("settings", {}).get("review"))


def set_review(on: bool):
    layer = content.overrides()
    layer.setdefault("settings", {})["review"] = bool(on)
    _save(layer)


def validate(eid: str, ex: dict | None = None, key: dict | None = None) -> list[dict]:
    ex = ex if ex is not None else content.exercises()["exercises"][eid]
    key = key if key is not None else content.answer_key()[eid]
    errs = []

    def err(path, msg):
        errs.append({"path": path, "message": msg})

    terms = [t for t in (key.get("leak_terms") or []) if t.strip()]
    if not terms:
        err("leak_terms", "צריך לפחות מילה אחת שחושפת את התשובה, כדי שהמנטור יידע ממה להימנע.")
    for path, (label, kind, aud) in EX_FIELDS.items():
        v = _get(ex, path)
        if (v is None or v == "") and (path == "recheck_prompt" or path in OPTIONAL):
            continue
        values = [str(x) for x in v] if isinstance(v, list) else [str(v)]
        if not values or any(not (x or "").strip() for x in values):
            err(path, "שדה ריק.")
            continue
        for x in values:
            if len(x) > MAX_TEXT:
                err(path, f"ארוך מדי ({len(x)} תווים, עד {MAX_TEXT}).")
        if aud == "student":
            for x in values:
                hit = [t for t in terms if t in x]
                if hit:
                    err(path, f"חושף את התשובה: ״{hit[0]}״.")
    hints = ex.get("hints") or []
    if len(hints) != 3:
        err("hints", "צריך בדיוק שלושה רמזים.")
    for i, h in enumerate(hints):
        if h and not h.strip().endswith(("?", "؟")):
            err("hints", f"רמז {i + 1} צריך להיות שאלה (להסתיים בסימן שאלה).")
        if h and len(h) > MAX_HINT:
            err("hints", f"רמז {i + 1} ארוך מדי ({len(h)} תווים, עד {MAX_HINT}).")
    choices = _get(ex, "check.choices") or []
    if not 2 <= len(choices) <= 4:
        err("check.choices", "צריך 2 עד 4 תשובות.")
    if len(set(choices)) != len(choices):
        err("check.choices", "יש תשובה כפולה.")
    if not isinstance(key.get("check_answer"), int) or not 0 <= key["check_answer"] < len(choices):
        err("check_answer", "התשובה הנכונה צריכה להיות אחת מהתשובות.")
    elif answer_in_cards(ex, choices[key["check_answer"]]):
        err("check.choices", "התשובה לשאלת ההבנה כתובה בכרטיסים. שאלה טובה דורשת להשתמש במה שבכרטיס, לא להעתיק אותו.")
    return errs


def _flat(text: str) -> str:
    import re
    return re.sub(r"[\s.,:;!?\"'״־\-()]+", " ", (text or "").replace(",", "")).strip().lower()


def answer_in_cards(ex: dict, answer: str) -> bool:
    """Plan L7: the comprehension question must not be answered by reading a card. True when the correct answer,
    word for word or by every number in it, is written in the exercise's cards (as a student reads them)."""
    import re
    cards = content.exercises()["knowledge_cards"]
    text = _flat(" ".join(f"{cards[c]['title']} {cards[c]['body']} {cards[c].get('formula', '')}" for c in ex.get("cards", []) if c in cards))
    a = _flat(answer)
    if len(a) >= 6 and a in text:
        return True
    nums = re.findall(r"\d+(?:\.\d+)?", answer.replace(",", ""))
    return bool(nums) and all(re.search(rf"(?<![\d.]){re.escape(n)}(?![\d])", text) for n in nums)


class Conflict(EditError):
    """Someone else saved this exercise after the editor was opened (QA F-08)."""


def version(eid: str) -> str:
    """A short fingerprint of everything editable in an exercise; changes on every save by anyone."""
    import hashlib, json
    ex, key = content.exercises()["exercises"][eid], content.answer_key()[eid]
    snap = {p: _get(ex, p) for p in EX_FIELDS} | {p: key.get(p) for p in KEY_FIELDS} | {"status": ex["status"]}
    return hashlib.sha256(json.dumps(snap, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]


def save(eid: str, changes: dict, user: str, base_version: str | None = None, direct: bool = True) -> dict:
    """changes: {path: value} for EX_FIELDS and KEY_FIELDS paths. base_version: the version the
    editor was opened on; a save over someone else's newer save is refused, not silently merged."""
    if eid not in content.exercises()["exercises"]:
        raise EditError("exercise not found")
    if base_version is not None and base_version != version(eid):
        raise Conflict("changed meanwhile")
    unknown = set(changes) - set(EX_FIELDS) - set(KEY_FIELDS)
    if unknown:
        raise EditError(f"field not editable: {sorted(unknown)[0]}")
    ex = copy.deepcopy(content.exercises()["exercises"][eid])
    key = copy.deepcopy(content.answer_key()[eid])
    clean = {}
    for path, value in changes.items():
        kind = (EX_FIELDS.get(path) or KEY_FIELDS[path])[1]
        if kind == "text":
            value = " ".join(str(value).split())
        elif kind == "list":
            if not isinstance(value, list):
                raise EditError(f"{path} must be a list")
            value = [" ".join(str(x).split()) for x in value]
            if path == "leak_terms":
                value = [x for x in value if x]
        elif kind == "index":
            value = int(value)
        clean[path] = value
        content.set_path(ex if path in EX_FIELDS else key, path, value)
    errors = validate(eid, ex, key)
    if errors:
        return {"saved": False, "errors": errors}

    layer = content.overrides()
    now = time.strftime("%Y-%m-%dT%H:%M:%S")
    if not direct and review_on():
        # Round 2, 6.3: the change is kept aside; the students keep the approved version until the coordinator approves.
        pend = layer.setdefault("pending", {}).setdefault(eid, {})
        for path, value in clean.items():
            pend[path] = value
            layer.setdefault("history", []).append({"exercise": eid, "at": now, "by": user, "field": path,
                                                    "old": _get(ex, path) if path in EX_FIELDS else key.get(path),
                                                    "new": value, "pending": True})
        _save(layer)
        return {"saved": True, "pending": True, "changed": list(clean), "errors": []}
    changed = []
    for path, value in clean.items():
        src = "exercises" if path in EX_FIELDS else "answer_key"
        old = _get(content.exercises()["exercises"][eid], path) if src == "exercises" else content.answer_key()[eid].get(path)
        if old == value:
            continue
        layer.setdefault(src, {}).setdefault(eid, {})[path] = value
        layer.setdefault("history", []).append({"exercise": eid, "at": now, "by": user, "field": path,
                                                "old": old, "new": value})
        changed.append(path)
    if changed:
        # Any change returns the exercise to draft until a teacher approves it again.
        layer.setdefault("exercises", {}).setdefault(eid, {})["status"] = "draft"
        layer.setdefault("meta", {}).pop(eid, None)
        _save(layer)
    return {"saved": True, "changed": changed, "errors": []}


def approve(eid: str, user: str) -> dict:
    layer = content.overrides()
    pend = layer.get("pending", {}).pop(eid, None)
    if pend:                                           # round 2, 6.3: the coordinator approves waiting changes
        _save(layer)
        res = save(eid, pend, user, direct=True)
        if not res["saved"]:
            layer = content.overrides()
            layer.setdefault("pending", {})[eid] = pend
            _save(layer)
            raise EditError("fix the errors before approving")
    errors = validate(eid)
    if errors:
        raise EditError("fix the errors before approving")
    layer = content.overrides()
    layer.setdefault("exercises", {}).setdefault(eid, {})["status"] = "approved"
    now = time.strftime("%Y-%m-%dT%H:%M:%S")
    layer.setdefault("meta", {})[eid] = {"approved_by": user, "approved_at": now}
    layer.setdefault("history", []).append({"exercise": eid, "at": now, "by": user, "field": "status",
                                            "old": content.exercises()["exercises"][eid]["status"], "new": "approved"})
    _save(layer)
    return current(eid)


def revert(eid: str, user: str) -> dict:
    """Back to the repository version (history is kept)."""
    layer = content.overrides()
    for src in ("exercises", "answer_key", "meta"):
        layer.get(src, {}).pop(eid, None)
    layer.setdefault("history", []).append({"exercise": eid, "at": time.strftime("%Y-%m-%dT%H:%M:%S"), "by": user,
                                            "field": "revert", "old": None, "new": None})
    _save(layer)
    return current(eid)


def export_yaml() -> str:
    """The changes only, to be applied to content/*.yaml in the repository."""
    layer = content.overrides()
    out = {"exercises.yaml": layer.get("exercises", {}), "answer_key.yaml": layer.get("answer_key", {}),
           "approvals": layer.get("meta", {})}
    head = ("# Content changes made in the teacher screen. Apply them to content/exercises.yaml and\n"
            "# content/answer_key.yaml in the repository (dotted keys are nested fields).\n")
    return head + yaml.safe_dump(out, allow_unicode=True, sort_keys=True)
