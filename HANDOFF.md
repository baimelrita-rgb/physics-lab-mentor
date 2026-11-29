# מסמך העברה · מנטור מעבדה לפיזיקה

מסמך זה מרכז את כל מה שצריך כדי להמשיך את העבודה בצ'אט חדש או אצל משתמש אחר, בלי לאבד מידע. כל הקוד, המסמכים והבדיקות נמצאים במאגר בגרסתם העדכנית. נכון ל־29 בנובמבר 2026, commit אחרון לפני ההעברה: `e3746e1` ועליו commit ההעברה.

**הצעד הבא שסוכם:** לממש את **גל 1** של [תכנית השיפורים בעקבות מבחן המורים](docs/14-improvement-plan-after-teacher-study.md) (פירוט בסעיף 6).

---

## 1. מה המערכת

מערכת הדרכה למעבדת פיזיקה. קבוצות תלמידים עובדות על טאבלט ליד עמדת ניסוי (עמדה 1: מנוע השראה תלת־פאזי עם וסת תדר ובלם), ומאבחנות שינוי בהקלטה של העמדה במבנה קבוע של 8 שלבים: רקע ושאלת הבנה → תחזית → צפייה עד נקודת עצירה → השערה → ראיות (קריאות מהגרף) → נימוק → בדיקה חוזרת → שאלת יציאה. "מנטור" (Claude, או רכיב מדומה כשאין מפתח) מנחה בשאלות ולא נותן תשובות. המורה מנהלת את השיעור ממסך חי (כרטיסי קבוצות, התראות, רמזים, השהיה, מחוון מוצע, ייצוא ציונים).

שפת הממשק: עברית, RTL. בעלת המוצר עובדת בעברית ומבקשת עדכונים בעברית בכל צעד.

## 2. מצב נוכחי

| תחום | מצב |
|---|---|
| שלבי פיתוח 1–10 (תלמיד, מורה, Claude, דמו, עמדה חיה, כניסת מורים, הכנת שיעור, כיתה, תלמידים, תוכן) | הושלמו. פירוט ב־[README.md](README.md) |
| חבילות MVP 1–7 (SQLite, מחזור חיים של שיעור, הגנת גישה, tenant→מעבדה→עמדה, נעילת גרסת תוכן, גיבוי מוצפן ושחזור, פריסה בענן, CI, release) | הושלמו. [docs/06](docs/06-mvp-improvement-plan.md) |
| חבילות MVP 8–12 | לא בוצעו: 8 (הערכת Claude מול תלמידים מדומים) ממתינה למפתח API; 9–12 תלויות בתלם (מפת רגיסטרים, עמדה חיה) |
| שיפורי UI, 24 פריטים ב־4 גלים | הושלמו. [docs/09](docs/09-ui-improvement-plan.md) |
| ארכיטקטורה: שער AI עם ספק מתחלף, שלושת המוחות כנתונים, מחולל תרגילים | הושלמו (6 שלבים). [docs/12](docs/12-three-brains-architecture.md) |
| QA מלא | 99 תוצאות: 87 עברו, 6 חלקי, 0 נכשלו, 6 לא הורצו (דורשים עמדה פיזית, מפתח API, ענן או אנשים). [docs/11](docs/11-qa-report.md) |
| מבחן משתמשים: 10 מורים מדומים | הושלם. ממוצע 5.3/10, כולם "אולי". [docs/13](docs/13-teacher-study-report.md), דוחות מלאים ב־[docs/ux-study/reports](docs/ux-study/reports) |
| תכנית שיפורים בעקבות המבחן | נכתבה, **לא מומשה**. [docs/14](docs/14-improvement-plan-after-teacher-study.md) |
| בדיקות אוטומטיות | 139 עוברות (`apps/api`). בנייה של `apps/web` נקייה |
| פריסה אמיתית | מוכנה (Docker + Caddy + GitHub Actions) אבל לא בוצעה: חסרים שרת (VM) ודומיין |

## 3. איך מריצים

```bash
./run.sh
```
פותח את המערכת ב־http://localhost:8000 במצב הדגמה (בלי כניסת מורה). מתקין תלויות ובונה את המסכים לפי הצורך.

```bash
cd apps/api && python3 -m pytest -q
```
כל הבדיקות האוטומטיות (139).

```bash
cd apps/web && npm install && npm run build
```
בניית המסכים (React + Vite + TypeScript).

```bash
tests/qa/run_qa.sh
```
תוכנית ה־QA המלאה: API ושני טאבלטים מדומים ב־Playwright. כעשר דקות. תוצאות ב־`tests/qa/out/`.

```bash
python3 tools/seed_demo_class.py
```
כיתת הדגמה י׳2 עם 15 תלמידים וארבעה שיעורים. מחיקה עם `--remove`.

```bash
python3 tools/add_teacher.py USERNAME "שם המורה"
```
הוספת חשבון מורה (למצב `DEMO=0`), או איפוס סיסמה. אפשר גם `--role content_admin` (מנהל תוכן), `--tenant` ו־`--labs`. כלומר בסיס לתפקידים כבר קיים; מה שחסר לרכז (סעיף A7 בתכנית) הוא ממשק ניהול מורים, אישור תוכן רק בידי רכז, וכיתות לפי שנה.

```bash
tools/tutorial/make_video.sh
```
סרטון הדרכה מוקלט.

**מבחן המורים:** `tests/ux/BRIEF.md` הוא התדריך שכל "מורה" (סוכן) קיבל. `tests/ux/launch.sh PORT LOGIN "NAME"` מקים שרת פרטי עם כיתה וסימולטור עמדה, `resume.sh` מפעיל מחדש בלי למחוק נתונים, `stop.sh` עוצר. תיקיית הנתונים נקבעת ב־`UX_STATE_ROOT` (ברירת מחדל `/tmp/lab-ux`).

### משתני סביבה עיקריים

| משתנה | משמעות |
|---|---|
| `AI_PROVIDER` | `auto` (ברירת מחדל: Claude אם יש מפתח, אחרת מדומה), `claude`, `simulated`, `off` |
| `ANTHROPIC_API_KEY` | מפתח Claude. בעלת המוצר תוסיף אותו בעצמה. לא להדביק מפתחות בצ'אט |
| `LLM_MODEL_PHRASE`, `LLM_MODEL_CLASSIFY`, `LLM_TIMEOUT` | מודל לניסוח, מודל לסיווג, זמן המתנה |
| `DEMO` | `1` = בלי כניסת מורה (מקומי). `0` = חשבונות מורים |
| `COOKIE_SECURE` | `0` למקומי ב־http, `1` בשרת אמיתי |
| `STATE_DIR` | תיקיית הנתונים (ברירת מחדל `var/state`) |
| `REPLAY_SPEED`, `STUCK_SECONDS`, `LESSON_HOURS` | מהירות ניגון הקלטות, סף "תקוע", סגירה אוטומטית של שיעור |
| `SECRET_KEY`, `TEACHER_TOKEN`, `EDGE_TOKEN`, `TRUST_PROXY`, `ERROR_WEBHOOK_URL` | פריסה. ראו `deploy/env.example` |

הבדיקות רצות עם `AI_PROVIDER=off` (ב־`apps/api/tests/conftest.py`), כך שהן לא תלויות במפתח.

## 4. מבנה הקוד

| מקום | תפקיד |
|---|---|
| `apps/api/lab/app.py` | FastAPI: כל נקודות ה־API, middleware של tenant ואבטחה |
| `apps/api/lab/session.py` | מכונת המצבים של קבוצה (8 שלבים), קריאות, נימוק, רמזים, יד מורמת |
| `apps/api/lab/diagnosis.py` | מנוע האבחון: האם הנימוק נתמך בראיות לפי מפתח התשובות |
| `apps/api/lab/teacher.py` | כרטיסים, התראות, דחיפות, **המחוון המוצע (`rubric`)**, תפיסות שגויות, ייצוא CSV |
| `apps/api/lab/llm.py`, `ai_provider.py` | שער ה־AI: `Gateway` עם ספקים מתחלפים (Claude / מדומה), מאמתים, נפילה לטקסט מאושר |
| `apps/api/lab/brains.py` | טעינת שלושת המוחות ובדיקות עקביות. השרת לא עולה אם המוחות סותרים |
| `apps/api/lab/authoring.py` | מחולל תרגילים מהקלטה מתויגת, עם 5 מאמתים |
| `apps/api/lab/wellbeing.py` | זיהוי מילות מצוקה ושפה פוגענית בטקסט חופשי של תלמידים |
| `apps/api/lab/editor.py`, `content.py` | עריכת תוכן, אישור, היסטוריה, גרסאות, שכבת overrides לכל tenant |
| `apps/api/lab/store.py`, `ops.py`, `security.py`, `auth.py`, `org.py` | אחסון SQLite, גיבוי, הגנות, חשבונות, ארגון |
| `apps/web/src/Station.tsx` | מסך התלמיד (טאבלט) |
| `apps/web/src/Teacher.tsx`, `Prep.tsx`, `ClassView.tsx`, `Students.tsx`, `Content.tsx` | מסכי המורה |
| `content/exercises.yaml`, `answer_key.yaml` | התרגילים, ומפתח התשובות (לשרת בלבד) |
| `content/brains/` | מוח 1 ידע (`knowledge.yaml`), מוח 2 סוגי עמדות (`stations/`), מוח 3 תיוג הקלטות (`labels.yaml`) |
| `data/` | הקלטות סינתטיות (N01–N03 תקינות, E01–E04 עם אירועים) |
| `tools/simulator/` | סימולטור בקר העמדה (`station_agent.py`) |
| `deploy/`, `.github/workflows/` | Docker Compose + Caddy, CI ו־release |

## 5. עקרונות והחלטות שכבר התקבלו

- **שלושת המוחות כנתונים:** כל מה שתלוי בתוכן (מושגים, השערות, תפיסות שגויות, מבנה עמדה, תיוג הקלטות) כתוב בקבצי YAML. הקוד רק מפעיל. תרגיל או עמדה חדשים לא אמורים לדרוש שינוי קוד.
- **חומת התשובה:** טקסט שמגיע לתלמיד עובר בדיקת "מילים שחושפות את התשובה" (`leak_terms` במפתח). המנטור לא מחליט אם התלמיד צודק; מנוע האבחון מחליט.
- **שער AI מתחלף:** עד שיתווסף מפתח, `SimulatedProvider` עונה עם טקסטים מאושרים בלבד. החלפה ל־Claude היא רק הגדרת `ANTHROPIC_API_KEY`. כל ניסוח של Claude עובר מאמתים, ובכישלון חוזר לטקסט המאושר.
- **המורה מאשרת ציון.** המחוון הוא הצעה.
- **בטיחות ומצוקה נבדקות בקוד, לפני כל מודל** (`wellbeing.py`), ומגיעות למורה כהתראה דחופה.
- **נעילת גרסת תוכן לכל קבוצה:** קבוצה ממשיכה על הנוסח שבו התחילה גם אם התוכן נערך באמצע.
- **פרטיות:** נשמר שם תצוגה בלבד לתלמיד, בלי פרטים מזהים.

## 6. הצעד הבא: גל 1 של תכנית השיפורים

המסמך המלא: [docs/14-improvement-plan-after-teacher-study.md](docs/14-improvement-plan-after-teacher-study.md). הגל הראשון סוגר את כל מה שמורים סימנו "חוסם", לפני שיעור אמיתי ראשון. **הסיבות אומתו בקוד:**

| פריט | הבעיה | הסיבה בקוד | איפה |
|---|---|---|---|
| A1 · L9 · U7 | "המנוע מריח שרוף" לא מגיע למורה; אין תדריך בטיחות לתלמידים | `wellbeing.scan` מכסה רק מצוקה ושפה, לא סכנה בעמדה | `lab/wellbeing.py`, שלב "הגדרה ובטיחות" ב־`Prep.tsx` |
| A2 · U6 | רמז שנשלח לקבוצה אחת מגיע לאחרת | השרת ממיין כרטיסים לפי דחיפות (`cards.sort` ב־`teacher.live`), והכרטיס זז מתחת לסמן | `lab/teacher.py` (`live`), `Teacher.tsx` |
| A4 · L1 | "חחח" קיבל 8/8; תחזית הפוכה קיבלה 2; סה״כ לא תואם לתאים | `teacher.rubric` לא בודק נכונות תחזית, לא קורא את הנימוק, ומוריד ניכוי שלא מוצג; "אין די ראיות" עם קריאה פגומה אחת נחשב תקף | `lab/teacher.py` (`rubric`, `deduction`), `lab/diagnosis.py` |
| L2 | תפיסה שגויה M-01 נדבקה לקבוצה הכי טובה | הסיווג המדומה מזהה M-01 לפי "תדר" + "ירד" בלי טיפול בשלילה | `lab/ai_provider.py` (`_classify`), `teacher.misconceptions_of` |
| L4 · L5 · L6 · U1 · U2 | 9/10 לא הבינו איך שומרים קריאה; אי אפשר לשנות השערה; לולאת נימוק↔ראיות | "שמירת קריאה" היא כותרת והשמירה בלחיצה על כרטיס הערך; אין חסימת כפילות; `choose_hypothesis` כבר מותר בשלבי ראיות ונימוק אבל אין כפתור; הודעת הדחייה קבועה | `Station.tsx`, `lab/session.py`, `lab/diagnosis.py` |
| A5 · L3 · U4 | "מה זה החלקה?" נענה "לא קשור לתרגיל" | אין כוונה של הגדרה או בלבול; כל טקסט בלי מילת פיזיקה מסווג off_topic; המילון קיים אבל המנטור לא משתמש בו | `lab/ai_provider.py`, `lab/llm.py` (`INTENTS`), `content/glossary.yaml` |
| A3 · U13 | כניסה חוזרת יוצרת קבוצה כפולה | כל `join` יוצר session חדש | `lab/app.py` (`join`) |

שער הקבלה של גל 1: כל התרחישים מהמבחן (חחח, תחזית הפוכה, "מריח שרוף", "מה זה החלקה", רמז בזמן שהכרטיסים זזים) עוברים כבדיקות אוטומטיות. אחרי גל 2: מבחן חוזר עם אותם 10 מורים (`tests/ux/`), יעד ממוצע 7.5+ ו־7 "כן".

## 7. החלטות פתוחות של בעלת המוצר

- **המאגר ציבורי ומכיל את מפתח התשובות** (`content/answer_key.yaml`). הנושא הועלה; ההחלטה אם להפוך לפרטי היא של בעלת המוצר.
- **מפתח API של Claude:** בעלת המוצר תוסיף אותו כמשתנה סביבה. אחרי זה: חבילת MVP 8 (הערכה מול תלמידים מדומים, `tools/eval/adversarial.py`).
- **רשימות מילות מצוקה וסכנה:** לעבור עם יועצת בית הספר ורכז הבטיחות לפני שיעור עם תלמידים אמיתיים.
- **רמת הפירוט של "מה חסר" (L4):** עלול לחשוף את התשובה; ההצעה היא שיעבור דרך בדיקת המילים האסורות.
- **תוכן תרגילים 3–5:** בנוסח שבמאגר חלק מהרמזים אינם שאלות, ולכן העורך לא יאפשר לשמור בהם שינוי עד שיתוקנו. תרגילים 2–5 עדיין "טיוטה" וממתינים לאישור.
- **עמדה חיה:** תלויה באישור מפת הרגיסטרים של תלם (חבילות 9–12).
- **פריסה בענן:** צריך שרת ודומיין.

## 8. כללי עבודה שהיו נהוגים

- לעבוד צעד אחר צעד בלי לבקש אישור בין שלבים, ולעדכן בעברית מה נעשה בכל צעד.
- כל שינוי: בדיקות עוברות (`pytest`), בנייה נקייה, ולמסכים בדיקה בדפדפן (Playwright) עם צילום.
- commit ו־push ל־`main` בסוף כל חבילה. הודעת commit באנגלית שמתארת מה ולמה. לא לכתוב מזהה מודל בהודעות commit, בקוד או במסמכים.
- לא לשמור מפתחות או סודות בקוד, במשתני סביבה גלויים או בצ'אט.
- לא לשלוח פרטים אישיים של בעלת המוצר לשירותים חיצוניים.

## 9. מסמכים

כל המסמכים נמצאים ב־`docs/` בגרסתם העדכנית (יוצאו ל־Markdown). תרשימים מוטמעים לא עוברים בייצוא ומסומנים במקומם; הם נמצאים במסמכים המקוונים. הקישורים המקוונים פרטיים לבעלת החשבון המקורית, ומי שמקבל את העבודה צריך שהיא תשתף אותם.

| מסמך | במאגר | מקוון |
|---|---|---|
| PRD וארכיטקטורה (5 לשוניות) | [docs/01-prd/](docs/01-prd/) | https://claude.ai/artifact/Qp8Ey9Nwfwt5EsJEkNJN9h |
| מסמך ארכיטקטורה טכנית | [docs/02](docs/02-technical-architecture.md) | https://claude.ai/artifact/6pff3qbF7h9RtZFoohCUr1 |
| מסמך UI ו־UX | [docs/03](docs/03-ui-ux.md) | https://claude.ai/artifact/JzAyZsGBACvLPHRxLV5u91 |
| תכנית פיתוח ודיזיין טכני | [docs/04](docs/04-dev-plan-technical-design.md) | https://claude.ai/artifact/JHtKGDTzqAsdJUnHzXTX3H |
| סקירת תוכן התרגילים | [docs/05](docs/05-content-review.md) | נוצר מ־`tools/content_review.py` |
| תוכנית שיפורים ל־MVP | [docs/06](docs/06-mvp-improvement-plan.md) | https://claude.ai/artifact/4UcwGuawzS3DWpxthssYpw |
| סקירת ארכיטקטורה | [docs/07](docs/07-architecture-review.md) | https://claude.ai/artifact/TkPDBGZQqg2zeGUCorDMYM |
| סקירת UI/UX | [docs/08](docs/08-ui-ux-review.md) | https://claude.ai/artifact/PZ3eq37adveBvARymX4C11 |
| תוכנית שיפורי UI | [docs/09](docs/09-ui-improvement-plan.md) | https://claude.ai/artifact/QLZEcREkSchzKZNkKHrJEv |
| תוכנית בדיקות | [docs/10](docs/10-qa-plan.md) | https://claude.ai/artifact/Y8GC9P7aqEXE8rkhLsfLCU |
| דוח הרצת בדיקות | [docs/11](docs/11-qa-report.md) | https://claude.ai/artifact/TCqLU8UpqyDhKB5b9fde6j |
| ארכיטקטורת שלושת המוחות | [docs/12](docs/12-three-brains-architecture.md) | https://claude.ai/artifact/3G2hCm3aTXogH1zR5yyHAS |
| עשרה מורים מנסים את המערכת | [docs/13](docs/13-teacher-study-report.md) | https://claude.ai/artifact/3tVYQdSJFbKVaFwGrxow3z |
| תכנית שיפורים בעקבות מבחן המורים | [docs/14](docs/14-improvement-plan-after-teacher-study.md) | https://claude.ai/artifact/JRp3UWFghokkCMWbRgghSy |
| עיצוב מסכים (קנבס) | [design/](design/) | https://claude.ai/artifact/59igwVYR5Ywhd8Lbnj9iRp |
| מסמכי מקור (Word) ונתונים | [source-docs/](source-docs/), [data/](data/) | — |

## 10. איך מתחילים בצ'אט החדש

הדביקו בצ'אט החדש:

> קרא את HANDOFF.md ואת docs/14-improvement-plan-after-teacher-study.md במאגר physics-lab-mentor. הרץ את הבדיקות כדי לוודא שהכול עובר, ואז התחל לממש את גל 1 של תכנית השיפורים, צעד אחר צעד, עם עדכון בעברית בכל צעד.
