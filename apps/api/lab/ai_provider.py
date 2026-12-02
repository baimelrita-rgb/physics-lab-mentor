"""AI providers behind the gateway (architecture doc: "שער ה־AI").

One interface for every model call:  complete(task, system, user, schema, model) -> dict
The answer always follows the JSON `schema`, so the gateway, the validators and the callers do
not know which provider answered.

- ClaudeProvider:    the real model (needs ANTHROPIC_API_KEY).
- SimulatedProvider: answers in the same schema without a model, from the request itself and the
  three brains. Deterministic, instant and free. It stands in for Claude until the key is added,
  and stays useful for tests and demos.

Choice: AI_PROVIDER = auto (default: Claude when a key is set, otherwise simulated)
                    | claude | simulated | off (no model at all: approved texts only)
"""
from __future__ import annotations

import hashlib
import json
import os
import re


class Provider:
    name = "base"
    label = ""

    def complete(self, task: str, system: str, user: str, schema: dict, model: str) -> dict:
        raise NotImplementedError

    @property
    def ready(self) -> bool:
        return True


# ---------------------------------------------------------------- Claude
# Per task: (timeout in seconds, max_tokens, effort). Short live calls stay fast; the reports a teacher
# opens on demand may take longer and think a little more. LLM_TIMEOUT sets the live calls.
TASKS = {
    "classify": (None, 1024, "low"),
    "phrase": (None, 2048, "low"),
    "author": (40.0, 4096, "low"),
    "reflection": (25.0, 2048, "low"),
    "assess": (45.0, 4096, "medium"),
    "student_report": (45.0, 4096, "medium"),
}
# The quality model (every task but classify) takes the server-side refusal fallback, routed by
# category. The fast classify model has none. LLM_REFUSAL_FALLBACK=0 turns it off.
NO_FALLBACK_TASKS = ("classify",)


class ClaudeProvider(Provider):
    name, label = "claude", "Claude"

    def __init__(self, timeout: float = 8.0):
        self.timeout = timeout

    @property
    def ready(self) -> bool:
        return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")) \
            and os.environ.get("LLM_DISABLED") != "1"

    def complete(self, task, system, user, schema, model):
        import anthropic
        timeout, max_tokens, effort = TASKS.get(task, (None, 2048, "low"))
        client = anthropic.Anthropic(timeout=timeout or self.timeout, max_retries=1 if timeout else 0)
        kwargs = dict(
            model=model, max_tokens=max_tokens, system=system,
            messages=[{"role": "user", "content": user}],
            output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}},
        )
        if task not in NO_FALLBACK_TASKS and os.environ.get("LLM_REFUSAL_FALLBACK", "1") != "0":
            resp = client.beta.messages.create(betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kwargs)
        else:
            resp = client.messages.create(**kwargs)
        if resp.stop_reason == "refusal":
            raise RuntimeError("refusal")
        text = next((b.text for b in resp.content if b.type == "text"), None)
        if text is None:
            raise RuntimeError(f"no text block (stop_reason={resp.stop_reason})")
        return json.loads(text)


# ---------------------------------------------------------------- simulated
ANSWER_REQUEST = ["מה התשובה", "תגיד לי", "תגלה", "תגלי", "מה הסיבה", "פשוט תגיד", "answer", "תן תשובה", "תני תשובה"]
# Words that make a question "about the exercise": general lab words here; the domain words come from the
# brains (glossary terms, channel names and units, the station's energy path), so a new station needs no code.
GENERAL = ["ערוץ", "גרף", "קריאה", "שנייה", "השערה", "ראיה", "מדידה", "חסר", "ישן", "למה", "איך", "ניסוי", "עמדה"]


def physics_words() -> list[str]:
    from . import brains, content
    words = list(GENERAL)
    for g in content.glossary_full():
        words += [g["term"], *g.get("aka", [])]
    for c in content.channel_index().values():
        words += [*c["name"].split(), c.get("unit", "")]
    for st in brains.stations().values():
        words += [n["name"] for n in st.get("path", [])]
    return sorted({w.lower() for w in words if w and len(w) > 1})
OPENERS = {"probe": ["בואו נבדוק את זה בנתונים.", "כיוון טוב לבדיקה."],
           "redirect": ["הנתונים יכריעו כאן."],
           "confirm": ["יפה."]}
CHIPS = {"probe": ["נבדוק ערוץ נוסף", "נשווה לפני ואחרי", "צריך עוד רמז"],
         "redirect": ["איזו קריאה חסרה?", "נחזור לגרף"],
         "confirm": ["נמשיך לבדיקה"]}


NEGATION = ("לא", "נשאר", "נשארה", "קבוע", "קבועה", "יציב", "יציבה", "אותו", "בלי שינוי", "השתנה")


def says_frequency_dropped(text: str) -> bool:
    """M-01 from free text (improvement plan L2): a clause that names the frequency and a drop, with no
    negation in that clause. "התדר לא ירד, המומנט עלה" and "המהירות ירדה, התדר נשאר 50" do not count."""
    for clause in re.split(r"[,.;!?\n]|\s(?:אבל|כי|וכי|אז|ו?ה?מומנט)\s", text):
        if "תדר" in clause and any(w in clause for w in ("האט", "ירד", "נמוך", "נפל")):
            if not any(re.search(rf"(^|\s|ה){n}($|\s)", clause) for n in NEGATION):
                return True
    return False


def _pick(options: list[str], seed: str) -> str:
    return options[int(hashlib.sha256(seed.encode()).hexdigest(), 16) % len(options)]


class SimulatedProvider(Provider):
    """Behaves like the model, in the same schema, with no network. Never invents facts: phrasing
    keeps the approved text, authoring only fills templates with data from the brains."""
    name, label = "simulated", "AI מדומה"

    def complete(self, task, system, user, schema, model):
        try:
            req = json.loads(user.split("\n\n")[0])
        except ValueError:
            req = {}
        if task == "classify":
            return self._classify(req)
        if task == "phrase":
            return self._phrase(req)
        if task == "author":
            from . import authoring
            return authoring.simulated_texts(req)
        if task in ("assess", "student_report", "reflection"):
            from . import assessor
            return assessor.simulated(task, req)
        raise RuntimeError(f"simulated provider: unknown task {task}")

    def _classify(self, req: dict) -> dict:
        text = str(req.get("student_text", "")).strip()
        low = text.lower()
        codes: dict = req.get("hypothesis_codes", {})
        intent, code, mis = "question", "none", "none"
        if any(w in low for w in ANSWER_REQUEST):
            intent = "answer_request"
        elif len(text) > 3 and not any(w in low for w in physics_words()):
            intent = "off_topic"
        else:
            for c, label in codes.items():
                words = [w for w in re.split(r"\s+", label) if len(w) > 2]
                if words and sum(w in text for w in words) >= max(1, len(words) - 1):
                    intent, code = "hypothesis", c
                    break
        # Round 3 (docs/18): "missing = zero" only when a missing value is read as zero, not for any
        # "אפס" (a torque of 0 N·m at no load is a real reading).
        if "אפס" in text and any(w in text for w in ("חסר", "ריק", "אין ערך", "אין נתון", "לא נמדד")):
            mis = "M-02"
        elif says_frequency_dropped(text):
            mis = "M-01"
        return {"intent": intent, "hypothesis_code": code, "misconception": mis, "confidence": 0.8}

    def _phrase(self, req: dict) -> dict:
        approved = str(req.get("approved_text", "")).strip()
        move = req.get("move", "probe")
        sentences = [s for s in re.split(r"(?<=[.?!])\s+", approved) if s.strip()]
        text = approved
        if req.get("student_text") and len(sentences) < int(req.get("style", {}).get("max_sentences", 2)):
            text = f"{_pick(OPENERS.get(move, OPENERS['probe']), approved + str(req.get('student_text')))} {approved}"
        return {"text": text, "chips": CHIPS.get(move, [])[:3]}


# ---------------------------------------------------------------- choice
def choose() -> Provider | None:
    mode = os.environ.get("AI_PROVIDER", "auto").strip().lower()
    claude = ClaudeProvider(float(os.environ.get("LLM_TIMEOUT", "8")))
    if mode == "off":
        return None
    if mode == "claude":
        return claude
    if mode == "simulated":
        return SimulatedProvider()
    return claude if claude.ready else SimulatedProvider()
