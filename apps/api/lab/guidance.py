"""Guidance while a group gathers evidence (improvement plan wave 1, L4 and L5).

Teachers in the study saw groups loop between "reason" and "evidence" with the same fixed message.
The diagnosis already knows which evidence item is missing; here it becomes a message that gets
clearer step by step without naming the cause:

    1st rejection   how many readings are still missing
    2nd rejection   the part of the energy path they come from
    3rd and later   the channel and the seconds

Every message passes the exercise's leak terms; if one slips in, the group gets level 1.

L5: when a group opens a channel with an expectation, the measured direction (before window vs after
window) is compared with it. A mismatch becomes a question, not a verdict: "you expected a rise and
measured a drop. Does that fit your hypothesis?", with a "change hypothesis" button on the screen.
"""
from __future__ import annotations

from . import brains, content

DIR_NOUN = {"up": "עלייה", "down": "ירידה", "same": "אין שינוי"}
MEASURED = {"up": "נמדדה עלייה", "down": "נמדדה ירידה", "same": "לא נמדד שינוי משמעותי"}
EXPECT_NOUN = {"up": "לעלייה", "down": "לירידה", "same": "שלא יהיה שינוי"}


def _part_of(channel: str, station_type: str) -> str | None:
    """Name of the energy-path part where this channel is measured (station brain, data)."""
    group = content.channel_index()[channel]["group"]
    st = brains.stations().get(station_type) or {}
    for part in st.get("path", []):
        if group in part.get("groups", []):
            return part["name"]
    return None


def _leaks(text: str, leak_terms: list[str]) -> bool:
    return any(t and t in text for t in leak_terms)


def missing_message(items: list[dict], level: int, station_type: str, leak_terms: list[str]) -> str:
    """items: evidence items of the key that the cited readings do not cover."""
    n = len(items)
    first = "חסרה עוד ראיה אחת." if n == 1 else f"חסרות עוד {n} ראיות."
    if level <= 1 or not items:
        return first
    item = items[0]
    if level == 2:
        # Round 3 (docs/18): point to what is on the student's screen: the part names in the channel list
        # (not the energy path, which the investigation screen does not show).
        part_of = {c["key"]: g["title"] for g in content.channels()["groups"] for c in g["channels"]}
        parts = [p for p in dict.fromkeys(part_of.get(c) for c in item["any_of"]) if p]
        which = "אותה" if n == 1 else "אחת מהן"
        msg = f"{first} חפשו {which} בין הערוצים של ״{' או '.join(parts)}״ ברשימת הערוצים." if parts else first
    else:
        idx = content.channel_index()
        names = " או ".join(dict.fromkeys(idx[c]["name"] for c in item["any_of"]))
        lo, hi = item["window"]
        want = {"missing": " (גם קריאה ריקה נחשבת)", "stale": " (שימו לב מתי הערך נמדד)"}.get(item.get("quality", ""), "")
        msg = f"{first} חסרה קריאה של {names} בשניות {lo}–{hi}{want}."
    return first if _leaks(msg, leak_terms) else msg


def redirect(mid: str, approved: str, open_channels: list[str]) -> str:
    """A misconception redirect that asks to open a channel the group already opened becomes a
    question about what that channel shows (L4)."""
    m = brains.knowledge().get("misconceptions", {}).get(mid, {})
    ch = m.get("asks_channel")
    if ch and ch in open_channels:
        name = content.channel_index()[ch]["name"]
        return f"פתחתם את {name}. מה הוא מראה לגבי ההשערה שלכם?"
    return approved


CHANGE_HINT = "אם הנתונים לא מתיישבים עם ההשערה, אפשר ללחוץ ״שנו השערה״ ולבחור השערה אחרת."


def after_redirect(approved: str, level: int, items: list[dict], station_type: str, leak_terms: list[str]) -> str:
    """A group that keeps a hypothesis the data rejects heard the same redirect again and again (owner's
    test, Dec 2026). Second time: say that the hypothesis may change. Third time on: also name the
    channel and seconds still missing, as in missing_message. Never the cause itself."""
    if level <= 1:
        return approved
    msg = f"{approved} {CHANGE_HINT}"
    if level >= 3 and items:
        detail = missing_message(items[:1], 3, station_type, leak_terms)
        if detail != missing_message(items[:1], 1, station_type, leak_terms):
            msg += " " + detail.split(". ", 1)[-1]
    return msg


def contradiction(channel: str, expected: str | None, actual: str | None) -> dict | None:
    if expected not in DIR_NOUN or actual not in DIR_NOUN or expected == actual:
        return None
    name = content.channel_index()[channel]["name"]
    return {"channel": channel, "name": name, "expected": expected, "actual": actual,
            "text": f"ציפיתם {EXPECT_NOUN[expected]} ב{name}, ובפועל {MEASURED[actual]}. זה מתיישב עם ההשערה שלכם?"}
