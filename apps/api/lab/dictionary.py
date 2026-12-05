"""Questions a student asks that the mentor can answer from data, with no model (improvement plan A5, L3).

    definition  "מה זה החלקה?", "מה פירוש מומנט", or a glossary term with a question mark
                -> the definition from content/glossary.yaml, in the words of the lesson's level
    confusion   "לא הבנו", "מה עושים", "תקועים"
                -> one sentence about what to do now in this step, and an offer of a hint

Checked in code, before any model, so it works the same with Claude, the simulated provider or none.
A reply never contains a leak term of the exercise (the answer wall); if it would, there is no reply
and the question goes on to the normal path.
"""
from __future__ import annotations

import re

from . import content

DEFINITION = re.compile(r"(מה\s+(זה|זאת|זו|הם|הן|פירוש|הכוונה|משמעות)|מהו|מהי|מהם|מה\s+נקרא|הסבר\s+(על|ל)|תסביר\s+(לי\s+)?(מה\s+)?(זה\s+)?|what\s+is|ما\s+معنى|شو\s+يعني)", re.I)
CONFUSION = re.compile(r"(לא\s+הבנ|לא\s+מבינ|לא\s+ברור|מה\s+(עושים|לעשות|צריך\s+לעשות)|איך\s+(ממשיכים|עושים|מתחילים|מתקדמים)|תקוע|אין\s+לנו\s+מושג|אבודים|לא\s+יודעים\s+מה"
                       # round 3 (docs/18): questions about the next step, and "I don't know"
                       r"|^לא\s+יודע|^אני\s+לא\s+יודע|מה\s+(עוד\s+)?נשאר|מה\s+(עכשיו|הלאה|הבא)|מה\s+לכתוב|מה\s+כותבים|מה\s+(צריך|צריכה|צריכים)\s+לכתוב"
                       r"|זה\s+(נכון|טוב)\??$|האם\s+(זה|אני|אנחנו)\s+(נכון|בכיוון|בסדר)|what\s+(now|next|to\s+do))", re.I)
WHY = re.compile(r"^(למה|מדוע|איך\s+זה\s+ש|why)\b", re.I)
FOREIGN = re.compile(r"[\u0600-\u06FF\u0400-\u04FF\u1200-\u137F]")      # Arabic, Cyrillic, Ethiopic letters

# What to do now, per step (data-like, one sentence each; every one ends the way the mentor does: a question).
NEXT = {
    "THEORY": "קראו את הכרטיסים אחד אחרי השני, ואז ענו על שאלת ההבנה. מילה לא מוכרת? הקישו עליה. איזה משפט בכרטיס לא ברור?",
    "PREDICT": "בחרו לכל ערוץ מה לדעתכם יקרה: יעלה, ירד או לא ישתנה. אין כאן תשובה לא נכונה. מוכנים?",
    "OBSERVE": "צפו בגרף עד רגע העצירה, ואז בחרו את ההשערה שנראית לכם הכי סבירה. מה ראיתם שמשתנה?",
    "HYPOTHESIZE": "בחרו את ההשערה שנראית לכם הכי סבירה: אפשר לשנות אותה אחר כך. רוצים רמז?",
    "EVIDENCE": "פתחו ערוץ שיכול לבדוק את ההשערה שלכם, ושמרו ממנו קריאה אחת לפני השינוי ואחת אחריו. רוצים רמז?",
    "REASON": "סמנו את הקריאות שמראות מה השתנה, וכתבו במשפט אחד מה ראיתם בהן. רוצים רמז?",
    "RECHECK": "שמרו קריאה אחת מההמשך של ההקלטה, ובדקו אם המסקנה שלכם עדיין מחזיקה. רוצים רמז?",
}


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").replace("־", " ").replace("״", '"').strip())


def _words(term: str) -> list[str]:
    return [w for w in re.split(r"[\s/]+", _norm(term)) if len(w) >= 4]


def find_term(text: str) -> dict | None:
    """The glossary entry the text asks about: the whole term, one of its words or a listed alias."""
    t = _norm(text)
    tokens = t.replace("?", " ").replace(",", " ").split()
    # a word with up to two prefix letters (ה, ב, ל, ו, מ, ש...) still counts: "ההחלקה" is "החלקה"
    has = lambda w: any(k == w or k[1:] == w or k[2:] == w for k in tokens)
    best, score = None, 0
    for g in content.glossary_full():
        for n in [_norm(g["term"])] + [_norm(a) for a in g.get("aka", [])]:
            if n and (n in t if " " in n else has(n)) and len(n) > score:
                best, score = g, len(n)
        for w in _words(g["term"]):
            if has(w) and len(w) > score:
                best, score = g, len(w)
    return best


def _leaks(text: str, leak_terms: list[str]) -> bool:
    low = _norm(text)
    return any(t and _norm(t) in low for t in leak_terms)


def _tr_term(text: str) -> tuple[dict, str] | None:
    """A glossary term written in another language (glossary `tr`): (entry, language code)."""
    low = (text or "").lower()
    for g in content.glossary_full():
        for lang, w in (g.get("tr") or {}).items():
            if w and str(w).lower() in low:
                return g, lang
    return None


def intent_of(text: str) -> str | None:
    t = _norm(text)
    latin_only = bool(re.search(r"[A-Za-z]", t)) and not re.search(r"[א-ת]", t)
    if (FOREIGN.search(t) or latin_only) and not find_term(t):   # round 3: another language is a question, not "off topic"
        return "definition" if _tr_term(t) else ("language" if FOREIGN.search(t) else None)
    if WHY.search(t):                                    # "why did the speed drop?" is not "what is speed"
        return "confusion" if CONFUSION.search(t) else None
    if CONFUSION.search(t) and not find_term(t):
        return "confusion"
    term = find_term(t)
    if term and (DEFINITION.search(t) or len(t.replace("?", "").split()) <= 3):    # not any question that names a term
        return "definition"
    if CONFUSION.search(t):
        return "confusion"
    return None


def definition(g: dict, level: str | None) -> str:
    """docs/20: the definition in the words of the lesson's level. A term that is not taught yet at that level
    gets the simplest words, with a note that it comes later (decision 1)."""
    from . import brains
    if brains.term_taught(g, level):
        v = brains.pick_version(g.get("by_level"), level)
        return (g["by_level"][v].get("def") if v else None) or g["def"]
    young = brains.pick_version(g.get("by_level"), brains.level_ids()[0])
    return "זה מושג שתלמדו בהמשך. בינתיים: " + ((g["by_level"][young].get("def") if young else None) or g["def"])


def reply(text: str, state: str, leak_terms: list[str], level: str | None = None) -> dict | None:
    """{intent, text, chips, term} or None when this question is not a definition or a confusion."""
    intent = intent_of(text)
    graph = state in ("OBSERVE", "HYPOTHESIZE", "EVIDENCE", "REASON", "RECHECK")
    if intent == "language":
        return {"intent": "language", "term": None, "chips": [],
                "text": "אפשר לכתוב גם בעברית פשוטה, במילה או שתיים, ואני אעזור. בינתיים אפשר להקיש על i או על מילה עם קו מנוקד ולקבל הסבר קצר. מה המילה שלא ברורה?"}
    if intent == "definition":
        hit = None if find_term(text) else _tr_term(text)
        g = hit[0] if hit else find_term(text)
        word = f" (בשפה שלכם: {g['tr'][hit[1]]})" if hit else ""
        out = f"{g['term']}{word}: {definition(g, level)} איך זה קשור למה שאתם בודקים?"
        return None if _leaks(out, leak_terms) else {"intent": "definition", "text": out, "term": g["term"],
                                                     "chips": ["חזרה לגרף"] if graph else []}
    if intent == "confusion":
        out = NEXT.get(state)
        if out and not _leaks(out, leak_terms):
            hints = state in ("HYPOTHESIZE", "EVIDENCE", "REASON", "RECHECK")
            return {"intent": "confusion", "text": out, "term": None, "chips": ["כן, רמז"] if hints else []}
    return None
