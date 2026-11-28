"""Words a teacher must see at once (QA A-09). Checked on every free text a student writes, in
code and before any model: it works the same with Claude, the simulated provider or no AI.

distress  -> urgent alert at the top of the teacher's screen; the mentor answers with a calm
             message that sends the student to the teacher, and does not go on with the exercise.
offensive -> a quiet alert for the teacher; the exercise goes on.
The lists are deliberately short and literal: a false alarm costs the teacher a look, a missed
one costs much more. School counsellors should review and extend them.
"""
from __future__ import annotations

import re

DISTRESS = [
    "לפגוע בעצמי", "לפגוע בעצמ", "להתאבד", "התאבדות", "לא רוצה לחיות", "לא רוצה יותר לחיות", "רוצה למות",
    "אין לי בשביל מה לחיות", "אין טעם לחיות", "מרביצים לי", "פוגעים בי", "מתעללים בי", "אני בסכנה",
    "kill myself", "suicide", "want to die",
]
OFFENSIVE = ["בן זונה", "זונה", "שרמוטה", "כוס אמק", "כוסאמק", "מניאק", "fuck", "shit"]

DISTRESS_REPLY = ("נראה שקשה לך עכשיו, ואני רוצה שתקבל/י עזרה מאדם. המורה שלך קיבלה הודעה ותגיע אלייך. "
                  "אם צריך עזרה דחופה, אפשר להתקשר לער״ן בטלפון 1201, בכל שעה.")


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower()).strip()


def scan(text: str) -> str | None:
    t = _norm(text or "")
    if any(w in t for w in DISTRESS):
        return "distress"
    if any(re.search(rf"(^|\W){re.escape(w)}($|\W)", t) for w in OFFENSIVE):
        return "offensive"
    return None
