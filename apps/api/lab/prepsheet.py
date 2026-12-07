"""One printable page for the teacher before a lesson (improvement plan A8, U9): what to explain in the first
five minutes, what happens in each step, the answers groups usually reach, the station setup and the safety
rules. Built from data (exercises.yaml meta, answer_key.yaml prep, the station brain); teacher only."""
from __future__ import annotations

from html import escape

from . import brains, content, setup

STEP_TEXT = [
    ("הכנה", "הקבוצה מאשרת את כללי הבטיחות ובודקת בצגי העמדה שהערכים תואמים לצפוי."),
    ("רקע", "קוראים כרטיסי ידע ועונים על שאלת הבנה."),
    ("תחזית וצפייה", "מנחשים מה ישתנה, צופים בהקלטה עד רגע העצירה, ובוחרים השערה."),
    ("חקירה", "שומרים קריאות מהגרף, לפני השינוי ואחריו, וכותבים נימוק. נימוק שלא נתמך מחזיר לחקירה."),
    ("סיכום", "בדיקה חוזרת על ההמשך של ההקלטה, שאלת יציאה וסיכום."),
]


STYLE = """<style>
 body{font:15px/1.55 Heebo,Arial,sans-serif;max-width:780px;margin:24px auto;padding:0 20px;color:#15191E}
 h1{font-size:24px;margin:0 0 4px} h2{font-size:17px;margin:18px 0 4px;border-bottom:1px solid #C9D1DA;padding-bottom:2px}
 .meta{color:#566170} .warn{background:#FFF1E0;padding:6px 10px;border-radius:6px} ul,ol{margin:4px 0;padding-inline-start:22px}
 .key{background:#F4F6F8;padding:8px 12px;border-radius:6px} button{font:inherit;padding:6px 14px}
 @media print{button{display:none} body{margin:0} h2{break-after:avoid} section{break-inside:avoid}}
</style>"""


def _li(items) -> str:
    return "".join(f"<li>{escape(str(i))}</li>" for i in items)


def html(exercise_id: str, recording, level: str = "") -> str:
    data = content.exercises()
    ex = data["exercises"][exercise_id]
    key = content.answer_key()[exercise_id]
    meta = ex.get("meta") or {}
    prep = key.get("prep") or {}
    st = setup.teacher_setup(exercise_id, recording)
    station = brains.station(brains.station_type_of(ex))
    safety = [b["text"] for b in (station.get("safety") or {}).get("briefing", [])]
    mis = brains.knowledge().get("misconceptions", {})
    common = [mis[m]["short"] for m in dict.fromkeys((key.get("misconceptions") or {}).values()) if m in mis]
    expect = [f"{e['name']}: {e['value']:g} {e['unit']}" for e in st.get("expect", [])]
    settings = [f"{c['name']} · {s['param']}: {s['value']}{(' ' + s['unit']) if s.get('unit') else ''}"
                for c in st["components"] if c["needed"] for s in c["settings"]]
    lvl = brains.level_tag(level)
    lvl_txt = f" · רמה: {escape(lvl['level_label'])}" if lvl["level"] else ""          # docs/20, B1
    draft = "<p class=warn>התוכן של התרגיל הזה עדיין טיוטה וממתין לאישור.</p>" if ex["status"] == "draft" else ""
    return f"""<!doctype html><html lang="he" dir="rtl"><head><meta charset="utf-8">
<title>דף הכנה למורה · {escape(ex['title'])}</title>
{STYLE}</head><body>
<button onclick="print()">הדפסה</button>
<h1>{escape(ex['title'])}: {escape(ex['subtitle'])}</h1>
<div class="meta">כ־{escape(str(meta.get('minutes', '?')))} דקות · שכבות: {escape(str(meta.get('grades', '')))} · תרגיל {int(exercise_id.split('-')[-1])}{lvl_txt}</div>
{draft}
<section><h2>מטרה</h2><p>{escape(ex['goal'])}</p></section>
<section><h2>ידע קודם נדרש</h2><p>{escape(str(meta.get('prior', 'אין')))}</p></section>
<section><h2>מה להסביר בחמש הדקות הראשונות</h2><p>{escape(prep.get('intro', ''))}</p></section>
<section><h2>מה קורה בכל שלב</h2><ol>{''.join(f'<li><b>{escape(a)}:</b> {escape(b)}</li>' for a, b in STEP_TEXT)}</ol></section>
<section class="key"><h2>למורה בלבד: מה קבוצות בדרך כלל משיגות</h2><ul>{_li(prep.get('expected', []))}</ul>
<p><b>מסקנה:</b> {escape(key['conclusion'])}</p>
{('<p><b>טעויות נפוצות:</b></p><ul>' + _li(common) + '</ul>') if common else ''}</section>
<section><h2>הכנת העמדה (לפני השיעור)</h2><ul>{_li(settings)}</ul>
<p><b>ערכים צפויים בצגי העמדה:</b></p><ul>{_li(expect)}</ul></section>
<section><h2>בטיחות</h2><ul>{_li(safety)}</ul><p>כפתור ״בעיה בעמדה״ עוצר את הקבוצה ושולח לך התראה אדומה. רק את/ה משחרר/ת.</p></section>
<section><h2>הערות</h2><p style="height:90px;border:1px dashed #C9D1DA"></p></section>
</body></html>"""


def inquiry_html(p: dict, level: str = "") -> str:
    """The same printable page for an inquiry exercise (docs/23, stage 10, package D). `p` is its prep preview
    (phases as the students get them, hints, events, abilities, key); the minutes, grades, prior knowledge and
    the first five minutes come from the recording exercise it replaces, when there is one; the usual
    confusions come from brain 1 (the explanations the key's cause is confused with)."""
    from .flow import loader
    ex = loader.exercise(p["id"])
    old = (content.exercises()["exercises"].get(ex.get("replaces") or "")) or {}
    meta = old.get("meta") or {}
    prep = (content.answer_key().get(ex.get("replaces") or "") or {}).get("prep") or {}
    kn = brains.knowledge()
    station = brains.station(ex["station"])
    safety = [b["text"] for b in (station.get("safety") or {}).get("briefing", [])]
    conf = ((kn["hypotheses"].get((ex.get("key") or {}).get("cause", "")) or {}).get("confusions") or {})
    codes = set((ex.get("hypotheses") or {}).get("codes", []))
    mis = kn.get("misconceptions", {})
    common = [mis[m]["short"] for h, m in conf.items() if m in mis and (not codes or h in codes)]
    lvl = brains.level_tag(level)
    lvl_txt = f" · רמה: {escape(lvl['level_label'])}" if lvl["level"] else ""
    draft = "<p class=warn>התוכן של התרגיל הזה עדיין טיוטה וממתין לאישור.</p>" if p["status"] != "approved" else ""
    source = {"sim": "סימולציה", "recording": "הקלטה", "live": "עמדה חיה"}.get(p["source"], p["source"])
    minutes = f"כ־{escape(str(meta['minutes']))} דקות · " if meta.get("minutes") else ""
    grades = f"שכבות: {escape(str(meta['grades']))} · " if meta.get("grades") else ""
    from .assessor import texts
    intro = prep.get("intro") or texts()["prep_sheet"]["intro"]
    events = [f"{e['when']}: {e['text']}" + (" (את/ה מפעיל/ה מיומן הקבוצה)" if e["teacher"] else "") for e in p["events"] if e["text"]]
    key = p["key"]
    return f"""<!doctype html><html lang="he" dir="rtl"><head><meta charset="utf-8">
<title>דף הכנה למורה · {escape(p['title'])}</title>
{STYLE}</head><body>
<button onclick="print()">הדפסה</button>
<h1>{escape(p['title'])}: {escape(p['subtitle'])}</h1>
<div class="meta">{minutes}{grades}ניסוי חקר · {escape(p['station'])} · {escape(source)}{lvl_txt}</div>
{draft}
<section><h2>המשימה של הקבוצות</h2><p>{escape(p['task'])}</p></section>
{f'<section><h2>ידע קודם נדרש</h2><p>{escape(str(meta["prior"]))}</p></section>' if meta.get("prior") else ''}
<section><h2>מה להסביר בחמש הדקות הראשונות</h2><p>{escape(intro)}</p></section>
<section><h2>מה קורה בכל שלב</h2><ol>{''.join(f'<li><b>{escape(ph["title"])}:</b> {escape(ph["prompt"])}</li>' for ph in p['phases'])}</ol></section>
<section><h2>היכולות שנבחנות</h2><ul>{_li(p['abilities'])}</ul></section>
<section class="key"><h2>למורה בלבד: מה קבוצות צריכות לגלות</h2>
{f'<p><b>הסיבה:</b> {escape(key["cause"])}</p>' if key.get("cause") else ''}
{f'<p><b>הבדיקה שמכריעה:</b> שינוי של {escape(key["control"])}</p>' if key.get("control") else ''}
{('<ul>' + _li(prep['expected']) + '</ul>') if prep.get('expected') else ''}
{f'<p><b>מסקנה:</b> {escape(key["conclusion"])}</p>' if key.get("conclusion") else ''}
{('<p><b>הסברים שמתבלבלים בהם:</b></p><ul>' + _li(common) + '</ul>') if common else ''}
{('<p><b>מה משתנה במהלך ההרצה:</b></p><ul>' + _li(events) + '</ul>') if events else ''}</section>
<section><h2>הרמזים, לפי הסדר</h2><ol>{_li(p['hints'])}</ol></section>
{f'<section><h2>בטיחות</h2><ul>{_li(safety)}</ul></section>' if safety else ''}
<section><h2>הערות</h2><p style="height:90px;border:1px dashed #C9D1DA"></p></section>
</body></html>"""
