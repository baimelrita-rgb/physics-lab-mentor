"""Exercise generator (architecture doc: "מחולל התרגילים").

    label (brain 3) + station type (brain 2) + concepts (brain 1)
      -> 2 structure, derived in code: stop point, windows, evidence rules, channels, hypotheses
      -> 3 student texts, written through the AI gateway (Claude or the simulated provider)
      -> 4 validators: station fit, answer wall, solvable by a simulated group, discriminating, safety
      -> 5 proposal in the content tab -> 6 the teacher adds it to the library (as draft) and approves

Only step 3 uses a model. The answer, the evidence and the time windows never come from it.
"""
from __future__ import annotations

import copy
import hashlib
import itertools
import json
import time

from . import brains, content, editor, envelope

AUTHOR_SYSTEM = """אתה כותב תרגילי מעבדה לתלמידי תיכון בפיזיקה, בעברית פשוטה וקצרה.
מבנה התרגיל כבר נקבע (מה משתנה, מתי, ואילו ערוצים מוכיחים). אתה כותב רק את הטקסטים.
כללים מחייבים:
- אסור שאף טקסט לתלמיד יגלה את הסיבה לשינוי או ירמוז עליה. אסור להשתמש באף מילה מרשימת forbidden.
- שלושה רמזים, מהכללי לממוקד, כל אחד שאלה קצרה שמסתיימת בסימן שאלה. הרמזים מכוונים לערוצים ב־evidence_channels בלי לומר מה יראו בהם.
- אל תמציא מספרים. השתמש רק בשנייה stop_s ובשמות הערוצים שקיבלת.
- אל תורה על פעולה פיזית בעמדה: התלמידים עובדים על הקלטה.
- conclusion ו־subtitle מיועדים למורה בלבד, ושם מותר לכתוב את הסיבה (teacher_only.cause_label)."""

AUTHOR_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["title", "subtitle", "goal", "predict_prompt", "observe_prompt", "hints", "recheck_prompt",
                 "exit_question", "conclusion"],
    "properties": {
        "title": {"type": "string"}, "subtitle": {"type": "string"}, "goal": {"type": "string"},
        "predict_prompt": {"type": "string"}, "observe_prompt": {"type": "string"},
        "hints": {"type": "array", "items": {"type": "string"}},
        "recheck_prompt": {"type": "string"}, "exit_question": {"type": "string"},
        "conclusion": {"type": "string"},
    },
}


class AuthoringError(Exception):
    pass


# ---------------------------------------------------------------- step 2: structure
def _names(chs: list[str]) -> list[str]:
    idx = content.channel_index()
    return [idx[c]["name"] for c in chs if c in idx]


def derive(rid: str, recordings: dict) -> dict:
    """Exercise structure from a label. Pure code: same label, same structure."""
    from .ingest import resolve
    lab = brains.labels().get(rid)
    if not lab:
        raise AuthoringError(f"no label for recording {rid}")
    rec = resolve(recordings, rid)
    if rec is None:
        raise AuthoringError(f"recording {rid} not found")
    k = brains.knowledge()
    st_id = lab["station_type"]
    st = brains.station(st_id)
    cause = lab["cause"]
    hyp = k["hypotheses"][cause]
    last = rec.duration                      # the last second of the recording
    a, b = lab["change"]
    effects = lab.get("effects") or {}
    steady = lab.get("steady") or []
    faults = lab.get("faults") or []
    role = lambda ch: brains.role_of(st_id, ch)                       # noqa: E731
    by_role = lambda chs, roles: [c for r in roles for c in chs if role(c) == r]   # noqa: E731
    symptom = by_role(list(effects), st.get("symptom_roles", [])) or list(effects)[:1]

    if lab.get("runs"):                                               # comparison of two runs
        split = a
        stop = last
        windows = {"before": [0, split - 1], "after": [split, last], "recheck": [split, last]}
        evidence = []
        for ch in list(effects)[:2]:
            evidence += [{"any_of": [ch], "window": [0, split - 1], "label": f"{_names([ch])[0]} בהרצה הראשונה"},
                         {"any_of": [ch], "window": [split, last], "label": f"{_names([ch])[0]} בהרצה השנייה"}]
        initial = symptom
    elif faults:
        f = faults[0]
        ch, kind = f["channel"], f["kind"]
        stop = f["window"][1] - 1 if kind == "missing" else b - 1
        windows = {"before": [0, f["window"][0] - 1], "after": [f["window"][0], stop], "recheck": [stop + 1, last]}
        if kind == "missing":
            siblings = [c for c in brains.role_channels(st_id, role(ch)) if c != ch]
            evidence = [{"any_of": siblings, "window": windows["after"], "label": f"{' או '.join(_names(siblings))} במהלך הפער"},
                        {"any_of": [ch], "window": windows["after"], "quality": "missing", "label": f"{_names([ch])[0]} במהלך הפער"}]
            initial = brains.role_channels(st_id, role(ch))
        else:
            moved = list(effects)[:1]
            evidence = [{"any_of": [ch], "window": windows["after"], "quality": "stale", "label": f"{_names([ch])[0]} בזמן השינוי"},
                        {"any_of": moved, "window": windows["after"], "label": f"{_names(moved)[0]} בזמן השינוי"}]
            initial = [ch] + moved
    else:                                                             # something in the station changed
        end = lab["hold"][1] if lab.get("hold") else last
        stop = min(b + 6, end - 3)
        windows = {"before": [0, a - 1], "after": [b + 1, stop], "recheck": [stop + 1, last]}
        guard = by_role(steady, st.get("guard_roles", []))[:1] or steady[:1]
        moved = by_role(list(effects), st.get("decisive_roles", [])) or [c for c in effects if c not in symptom]
        evidence = []
        if guard:
            evidence += [{"any_of": guard, "window": windows["before"], "label": f"{_names(guard)[0]} לפני"},
                         {"any_of": guard, "window": windows["after"], "label": f"{_names(guard)[0]} אחרי"}]
        evidence.append({"any_of": moved, "window": windows["after"], "label": f"{' או '.join(_names(moved[:2]))} אחרי"})
        initial = symptom

    ev_channels = list(dict.fromkeys(c for e in evidence for c in e["any_of"][:1]))
    predict = list(dict.fromkeys(initial[:1] + ev_channels))[:3]
    openable = [c for chs in st["roles"].values() for c in chs if c not in initial and c in content.channel_index()]
    options = [h for h in k["hypotheses"] if h == cause or h in hyp.get("confusions", {})] + [brains.open_answer_code()]
    options = list(dict.fromkeys(options))

    concepts = hyp.get("concepts", [])
    fault_kind = faults[0]["kind"] if faults else None
    check = None
    for cid in concepts + ["C-ENERGY-PATH"]:
        for q in k["concepts"][cid].get("checks", []):
            if q.get("for_fault") in (None, fault_kind):
                check = {**q, "card": k["concepts"][cid]["card"]}
                break
        if check:
            break
    cards = list(dict.fromkeys([k["concepts"][c]["card"] for c in ["C-ENERGY-PATH"] + concepts]))[:3]

    exercise = {
        "title": "", "subtitle": "", "status": "draft", "goal": "", "recording": rid, "station_type": st_id,
        "stop_s": stop, "windows": windows, "cards": cards,
        "check": {"question": check["question"], "choices": list(check["choices"]), "highlight_card": check["card"]},
        "initial_channels": initial, "openable_channels": openable,
        "predict": {"prompt": "", "channels": predict},
        "observe_prompt": "", "hypothesis_options": options, "hints": [], "recheck_prompt": "", "exit_question": "",
        "generated": {"label": rid},
    }
    key = {
        "leak_terms": list(dict.fromkeys(list(hyp.get("leak_terms", [])) + [hyp["label"]])),
        "check_answer": check["answer"], "cause": cause, "evidence": evidence,
        "misconceptions": dict(hyp.get("confusions", {})), "conclusion": "",
        "scenario": [], "live": {"ok": False, "note": "נוצר מתווית של הקלטה; לא נבדק בעמדה חיה"},
    }
    return {"exercise": exercise, "key": key,
            "request": {"station": st["title"], "symptom": _names(initial), "evidence_channels": _names(ev_channels),
                        "concepts": [k["concepts"][c]["title"] for c in concepts], "stop_s": stop,
                        "fault": fault_kind, "comparison": bool(lab.get("runs")),
                        "teacher_only": {"cause_label": hyp["label"], "evidence": [e["label"] for e in evidence]},
                        "forbidden": key["leak_terms"]}}


# ---------------------------------------------------------------- step 3: texts (simulated provider)
def simulated_texts(req: dict) -> dict:
    """What the simulated provider writes for task "author": fixed templates filled with the
    channel names and the stop point. No cause, no invented numbers."""
    sym = (req.get("symptom") or ["הערוצים"])[0]
    ev = (req.get("evidence_channels") or [sym]) + [sym]
    stop = req.get("stop_s")
    teacher = req.get("teacher_only", {})
    if req.get("fault"):
        goal = f"להבין מה מראים הנתונים של {sym}, והאם אפשר לסמוך עליהם כדי להסביר מה קרה בעמדה."
        predict = "מה לדעתכם יראו הערוצים האלה בהמשך ההקלטה?"
    elif req.get("comparison"):
        goal = f"להשוות בין שתי הרצות ולהסביר מה גרם להבדל ב{sym}, על סמך קריאות מהעמדה."
        predict = "בהקלטה יש שתי הרצות. מה לדעתכם יהיה שונה ביניהן בכל ערוץ?"
    else:
        goal = f"להסביר מה גרם לשינוי ב{sym}, ולבסס את ההסבר על קריאות מהעמדה."
        predict = f"בעוד רגע ישתנה משהו בעמדה, והערוץ ״{sym}״ ישתנה. מה לדעתכם יקרה לכל אחד מהערוצים?"
    return {
        "title": f"מה קרה בערוץ ״{sym}״?",
        "subtitle": teacher.get("cause_label", ""),
        "goal": goal,
        "predict_prompt": predict,
        "observe_prompt": f"צפו בהקלטה עד שנייה {stop}. מה השתנה, ומתי?",
        "hints": [f"מה קרה ל{sym} לפני רגע השינוי ואחריו?",
                  f"איזה ערוץ יכול להבדיל בין ההשערות שלכם? אולי {ev[0]}?",
                  f"מה הראו {ev[0]} ו{ev[1]} באותן שניות?"],
        "recheck_prompt": f"ההקלטה ממשיכה אחרי שנייה {stop}. האם מה שראיתם עדיין נכון בהמשך?",
        "exit_question": "אילו הייתם בודקים את אותה שאלה בעמדה אמיתית, איזו מדידה הייתם עושים קודם, ולמה?",
        "conclusion": f"{teacher.get('cause_label', '')}. הראיות: {', '.join(teacher.get('evidence', []))}.",
    }


def write_texts(draft: dict, gateway, feedback: list[str] | None = None) -> str:
    """Fill the student and teacher texts through the gateway. Returns the provider name."""
    req = dict(draft["request"])
    user = json.dumps(req, ensure_ascii=False)
    if feedback:
        user += "\n\nהניסוח הקודם נפסל בבדיקה: " + "; ".join(feedback) + ". כתוב שוב ותקן."
    from .llm import MODEL_PHRASE
    out = gateway._run("author", AUTHOR_SYSTEM, user, AUTHOR_SCHEMA, MODEL_PHRASE)
    ex, key = draft["exercise"], draft["key"]
    ex.update(title=out["title"].strip(), subtitle=out["subtitle"].strip(), goal=out["goal"].strip(),
              observe_prompt=out["observe_prompt"].strip(), hints=[h.strip() for h in out["hints"]][:3],
              recheck_prompt=out["recheck_prompt"].strip(), exit_question=out["exit_question"].strip())
    ex["predict"]["prompt"] = out["predict_prompt"].strip()
    key["conclusion"] = out["conclusion"].strip()
    return gateway.provider_name


# ---------------------------------------------------------------- step 4: validators
class _Clock:
    t = 0.0

    def __call__(self):
        return self.t


def _session(ex: dict, key: dict, rec):
    from .session import Session
    pinned = {"exercise": copy.deepcopy(ex), "key": copy.deepcopy(key),
              "redirects": content.answer_key().get("misconception_redirects", {}), "version": "draft"}
    clock = _Clock()
    return Session("EX-00", rec, clock=clock, pinned=pinned), clock


def solve(ex: dict, key: dict, rec, hypothesis: str | None = None) -> dict:
    """A simulated group plays the exercise with the readings the evidence rules ask for.
    With the true cause it must close; with another hypothesis it must not pass."""
    s, clock = _session(ex, key, rec)
    s.answer_theory(key["check_answer"]); s.advance()
    s.submit_prediction({ex["predict"]["channels"][0]: "down"}); s.advance()
    clock.t = 10_000; s.advance()
    s.choose_hypothesis(hypothesis or key["cause"]); s.advance()
    ids = []
    for e in key["evidence"]:
        ch = e["any_of"][0]
        if ch not in s.open_channels:
            s.open_channel(ch, "same")
        ids.append(s.add_reading(ch, min(e["window"][1], s.visible_t()))["id"])
    s.advance()
    from .reasoncheck import model_reason
    chans = {c for e in key["evidence"] for c in e["any_of"]}
    fb = s.submit_reason(model_reason(key, {c: s.direction(c) for c in chans}), ids)
    out = {"outcome": fb["outcome"], "passed": fb["passed"], "closed": False}
    if fb["passed"] and s.state == "RECHECK":
        clock.t = 20_000
        ch = key["evidence"][-1]["any_of"][0]
        s.add_reading(ch, min(ex["stop_s"] + 2, s.visible_t())); s.advance()
    if fb["passed"] and s.state == "EXIT":
        concepts = (key.get("exit_check") or {}).get("concepts") or ["מה שראינו"]
        s.submit_exit(f"לדעתנו זה קשור ל{concepts[0]} כמו שראינו בגרף"); out["closed"] = s.state == "CLOSED"
    return out


def validate(ex: dict, key: dict, rec) -> list[dict]:
    """Every check the teacher sees next to a proposal. ok=False blocks adding it to the library."""
    checks = []
    st = brains.station(ex["station_type"])
    known = {c for chs in st["roles"].values() for c in chs}
    used = set(ex["initial_channels"] + ex["predict"]["channels"]) | {c for e in key["evidence"] for c in e["any_of"]}
    missing = sorted(used - known)
    checks.append({"id": "station", "title": "מתאים לעמדה", "ok": not missing,
                   "detail": "כל הערוצים קיימים בעמדה" if not missing else f"ערוצים שאין בעמדה: {', '.join(missing)}"})
    errs = editor.validate("EX-00", ex, key)
    checks.append({"id": "wall", "title": "חומת התשובה וכללי התוכן", "ok": not errs,
                   "detail": "אף טקסט לתלמיד לא חושף את התשובה; שלושה רמזים שהם שאלות" if not errs
                   else "; ".join(f"{e['path']}: {e['message']}" for e in errs)})
    try:
        r = solve(ex, key, rec)
        ok = r["passed"] and r["closed"]
        detail = "קבוצה מדומה פתרה עם הקריאות שהמפתח דורש, עד הסיום" if ok else f"לא נפתר: {r['outcome']}"
    except Exception as e:                                   # noqa: BLE001
        ok, detail = False, f"לא נפתר: {e}"
    checks.append({"id": "solvable", "title": "פתיר", "ok": ok, "detail": detail})
    labels = brains.knowledge()["hypotheses"]
    # "Not enough evidence" citing the faulty reading itself is a valid answer when the measurement
    # is the story (diagnosis: insufficient_valid), so it is not counted against a fault exercise.
    fault = labels[key["cause"]].get("kind") == "fault"
    wrong = [h for h in ex["hypothesis_options"] if h != key["cause"] and not (fault and brains.is_open_answer(h))]
    leaks = []
    for h in wrong:
        try:
            if solve(ex, key, rec, h)["passed"]:
                leaks.append(h)
        except Exception:                                    # noqa: BLE001
            pass
    checks.append({"id": "discriminating", "title": "מבדיל בין השערות", "ok": not leaks,
                   "detail": (f"אף אחת מ־{len(wrong)} ההשערות האחרות לא עוברת עם אותן קריאות"
                             + (". „אין די ראיות“ עם הקריאה הפגומה הוא תשובה תקפה" if fault else "")) if not leaks
                   else f"עוברות גם: {', '.join(labels[h]['label'] for h in leaks)}"})
    hits = envelope.for_recording(rec)
    stops = [h for h in hits if h.get("level") == "stop"]
    checks.append({"id": "safety", "title": "מעטפת הבטיחות", "ok": True,
                   "detail": "אין חריגה מהמעטפת בהקלטה" if not hits else
                   f"{len(stops)} חריגות עצירה ו־{len(hits) - len(stops)} התקרבויות בהקלטה. המורה תקבל התראה בשיעור; בעמדה חיה דרוש אישור תלם"})
    return checks


# ---------------------------------------------------------------- step 5: proposals
def proposal_id(rid: str) -> str:
    return "P-" + hashlib.sha256(f"{rid}:{time.time()}".encode()).hexdigest()[:8]


def generate(rid: str, recordings: dict, gateway) -> dict:
    """Label -> proposal with validator results. Texts are rewritten once if the answer wall fails."""
    from .ingest import resolve
    draft = derive(rid, recordings)
    rec = resolve(recordings, rid)
    provider = write_texts(draft, gateway)
    checks = validate(draft["exercise"], draft["key"], rec)
    wall = next(c for c in checks if c["id"] == "wall")
    if not wall["ok"]:
        provider = write_texts(draft, gateway, [wall["detail"]])
        checks = validate(draft["exercise"], draft["key"], rec)
    return {"id": proposal_id(rid), "label": rid, "exercise": draft["exercise"], "key": draft["key"],
            "checks": checks, "ok": all(c["ok"] for c in checks), "provider": provider,
            "created": time.strftime("%Y-%m-%dT%H:%M:%S")}


def next_exercise_id() -> str:
    used = {int(e.split("-")[-1]) for e in content.exercises()["exercises"] if e.split("-")[-1].isdigit()}
    return f"EX-{max(used | {0}) + 1:02d}"


# ---------------------------------------------------------------- store (tenant content layer)
def proposals() -> dict:
    return content.overrides().get("proposals", {})


def save_proposal(p: dict):
    layer = content.overrides()
    props = layer.setdefault("proposals", {})
    props[p["id"]] = p
    for old in sorted(props, key=lambda k: props[k]["created"])[:-20]:      # keep the 20 newest
        props.pop(old)
    editor._save(layer)


def drop_proposal(pid: str):
    layer = content.overrides()
    if layer.get("proposals", {}).pop(pid, None) is not None:
        editor._save(layer)


def add_to_library(pid: str, who: str) -> str:
    """A proposal that passed every check becomes a draft exercise in the library."""
    p = proposals().get(pid)
    if not p:
        raise AuthoringError("proposal not found")
    if not all(c["ok"] for c in p["checks"]):
        raise AuthoringError("the proposal did not pass every check")
    eid = next_exercise_id()
    layer = content.overrides()
    ex = dict(p["exercise"], status="draft")
    layer.setdefault("library", {})[eid] = {"exercise": ex, "key": p["key"],
                                            "from": {"proposal": pid, "label": p["label"], "provider": p["provider"],
                                                     "created": p["created"], "added_by": who}}
    layer["proposals"].pop(pid, None)
    layer.setdefault("history", []).append({"exercise": eid, "at": time.strftime("%Y-%m-%dT%H:%M:%S"), "by": who,
                                            "field": "generated", "old": None, "new": p["label"]})
    editor._save(layer)
    return eid


def label_rows() -> list[dict]:
    """Every labeled recording, with the exercises that already use it."""
    k = brains.knowledge()["hypotheses"]
    exs = content.exercises()["exercises"]
    return [{"id": rid, "cause": lab["cause"], "cause_label": k[lab["cause"]]["label"],
             "station": brains.station(lab["station_type"])["title"],
             "used_by": sorted(e for e, v in exs.items() if v.get("recording") == rid),
             "labeled_by": lab.get("labeled_by", ""), "labeled_at": str(lab.get("labeled_at", ""))}
            for rid, lab in brains.labels().items()]
