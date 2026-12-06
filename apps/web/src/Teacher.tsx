import { useCallback, useEffect, useState } from "react";
import { ApiError, api, authApi, teacherApi, type Me, type Card, type Detail, type Live, type TeacherExercise, type LessonItem, type Level } from "./api";
import { fmt } from "./Chart";
import qrcode from "qrcode-generator";
import { HomeLink } from "./HomeLink";
import { GroupAssist } from "./AssistPanel";
import { exerciseName, mentorHelp, mentorLabel, countF } from "./texts";
import { FlowAbilitiesTable, FlowCard, FlowDrawer } from "./FlowTeacher";
import type { FlowCard as FlowCardT } from "./api";

const FLAG_STYLE: Record<string, [string, string]> = {
  "סכנה בעמדה": ["#A12B2B", "#fff"], "פנייה רגישה": ["#A12B2B", "#fff"],
  "בטיחות": ["#A12B2B", "#FFFFFF"], "יד מורמת": ["#1E4FA8", "#FFFFFF"], "תקוע": ["#FDECEC", "#A12B2B"], "רמז 3": ["#FFF1E0", "#9A4A06"], "הושלם": ["#E7F4E8", "#2E6B31"],
};
// Urgency is never shown by colour alone (UI plan, item 12): every flag has a symbol and a word.
const FLAG_ICON: Record<string, string> = { "סכנה בעמדה": "⚠", "פנייה רגישה": "!", "בטיחות": "⚠", "יד מורמת": "✋", "תקוע": "⏳", "רמז 3": "!", "הושלם": "✓" };
const ALERT_STYLE: Record<string, [string, string]> = {
  hand: ["#E4ECFA", "#1E4FA8"],
  stuck: ["#FDECEC", "#A12B2B"], hint3: ["#FFF1E0", "#9A4A06"], misconception: ["#F3F5F8", "#3A4450"],
  offtopic: ["#F3F5F8", "#3A4450"], safety: ["#FDECEC", "#A12B2B"], safety_warn: ["#FFF1E0", "#9A4A06"],
  trigger: ["#E4ECFA", "#1E4FA8"], hazard: ["#FDECEC", "#A12B2B"], distress: ["#FDECEC", "#A12B2B"], offensive: ["#FFF1E0", "#9A4A06"], struggling: ["#FFF1E0", "#9A4A06"], moved: ["#E4ECFA", "#1E4FA8"], duplicate_member: ["#FFF1E0", "#9A4A06"],
};
const shade = (v: number | null): [string, string] =>
  v === 2 ? ["#DCEFDD", "#2E6B31"] : v === 1 ? ["#FFF1D6", "#8A5A00"] : v === 0 ? ["#F3F5F8", "#5A6573"] : ["#fff", "#5F6B78"];
const mmss = (s: number) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;

export function TeacherHome() {
  const [items, setItems] = useState<TeacherExercise[]>([]);
  const [lessons, setLessons] = useState<LessonItem[]>([]);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { teacherApi.exercises().then(setItems); teacherApi.lessons().then(setLessons); }, []);
  const [quick, setQuick] = useState<TeacherExercise | null>(null);
  const [quickClass, setQuickClass] = useState("");
  const [noClass, setNoClass] = useState(false);
  // Round 2, 4.2: the class of the teacher's last lesson is chosen in advance, so a lesson is not saved "without a class" by mistake.
  const lastClass = [...lessons].reverse().find((l) => l.class_name)?.class_name ?? "";
  const [classNames, setClassNames] = useState<string[]>([]);
  useEffect(() => { teacherApi.classes().then((x) => setClassNames(x.map((c: { name: string }) => c.name))).catch(() => {}); }, []);
  const start = async () => {
    if (!quick) return;
    try { const l = await teacherApi.createLesson({ exercise_id: quick.id, class_name: quickClass, setup_ack: true }); location.href = `/teacher/${l.lesson.id}`; }
    catch (e) { setError(e instanceof ApiError ? e.message : "שגיאה"); }
  };
  const open = async (lid: string) => { await teacherApi.openLesson(lid); location.href = `/teacher/${lid}`; };
  const [all, setAll] = useState(false);
  const [show, setShowRaw] = useState<"planned" | "live" | "ended">((new URLSearchParams(location.search).get("show") as "planned" | "live" | "ended") || "planned");
  const setShow = (x: "planned" | "live" | "ended") => { setShowRaw(x); setQuery("show", x); };
  const t0 = new Date().toISOString().slice(0, 10);
  const live = lessons.filter((l) => !l.closed && !l.planned).reverse();
  const planned = lessons.filter((l) => l.planned).sort((a, b) => (a.date || "9999").localeCompare(b.date || "9999"));
  const ended = lessons.filter((l) => l.closed).reverse();
  const next = planned.find((l) => (l.date || t0) >= t0) ?? planned[0];
  const now = live[0];
  const list = { planned, live, ended }[show];
  const meta = (l: LessonItem) => [l.class_name, l.level ? l.level_label : "", l.date === t0 ? "היום" : l.date].filter(Boolean).join(" · ") || "ללא כיתה";
  return (
    <div className="t-page">
      <TeacherHeader />
      <div className="t-wrap">
        <div className="today">
          {now ? (
            <section className={`panel today-card live ${now.safety ? "safety" : ""}`} aria-label="שיעור חי עכשיו">
              <div className="muted sm">שיעור חי עכשיו</div>
              <div className="today-title">{now.number} · {now.title}</div>
              <div className="sm">{meta(now)} · קוד <b dir="ltr">{now.code}</b> · הצטרפו {now.joined}</div>
              {(now.safety || now.attention) ? <div className={`note ${now.safety ? "warn" : ""} sm`}>{now.safety ? "⚠ התראת בטיחות" : `${countF(now.attention ?? 0, "קבוצה", "קבוצות")} ${now.attention === 1 ? "מחכה" : "מחכות"} למורה`}</div> : null}
              <a className="primary link-btn" href={`/teacher/${now.id}`}>לשיעור החי</a>
            </section>
          ) : (
            <section className="panel today-card" aria-label="אין שיעור חי">
              <div className="muted sm">אין שיעור חי כרגע</div>
              <div className="today-title">מה מלמדים היום?</div>
              <a className="primary link-btn" href="/teacher/prep">הכנת שיעור חדש</a>
            </section>
          )}
          <section className="panel today-card" aria-label="השיעור הבא">
            <div className="muted sm">{next && next.date === t0 ? "השיעור שהוכן להיום" : "השיעור הבא"}</div>
            {next ? <>
              <div className="today-title">{next.number} · {next.title}</div>
              <div className="sm">{meta(next)} · {next.stations} עמדות</div>
              <button className="primary" onClick={() => open(next.id)}>פתיחת השיעור</button>
            </> : <>
              <div className="today-title muted">אין שיעור מתוכנן</div>
              <a className="secondary auto link-btn" href="/teacher/prep">תכנון שיעור</a>
            </>}
          </section>
        </div>

        <section className="panel t-section">
          <div className="t-head-row">
            <div className="chips" role="tablist" aria-label="סינון שיעורים">
              {([["planned", "מתוכננים", planned.length], ["live", "חיים", live.length], ["ended", "הסתיימו", ended.length]] as const).map(([k, label, n]) => (
                <button key={k} role="tab" aria-selected={show === k} className={`chip-btn sm ${show === k ? "sel" : ""}`} onClick={() => setShow(k)}>{label} ({n})</button>
              ))}
            </div>
            <a className="primary link-btn" href="/teacher/prep">הכנת שיעור חדש</a>
          </div>
          {!list.length && <p className="muted">אין שיעורים כאן.</p>}
          <div className="picker-list">
            {(all ? list : list.slice(0, 8)).map((l) => (
              <div key={l.id} className="picker-item">
                <div><b>{l.number} · {l.title}</b>
                  <div className="muted sm">{meta(l)} · קוד <span dir="ltr">{l.code}</span> · הצטרפו {l.joined}{l.class_name ? ` מתוך ${l.stations}` : ""}{l.has_note ? " · 📝 יש פתק" : ""}</div></div>
                {l.planned
                  ? <button className="primary lesson-go" onClick={() => open(l.id)}>פתיחת השיעור</button>
                  : <a className="secondary auto lesson-go link-btn" href={`/teacher/${l.id}`}>{l.closed ? "לסיכום" : "לשיעור החי"}</a>}
              </div>
            ))}
          </div>
          {list.length > 8 && <button className="more-btn" onClick={() => setAll(!all)}>{all ? "הצגת פחות" : `הצגת כל ${list.length}`}</button>}
        </section>
        <section className="panel t-section">
          <div className="t-h">פתיחה מהירה</div>
          <p className="muted">פתיחת שיעור עם ברירות המחדל: 3 רמזים, שאלה פתוחה, ללא ניכוי. המערכת תיצור קוד שיעור, והעמדות יצטרפו איתו.</p>
          <div className="picker-list">
            {items.map((e) => (
              <button key={e.id} className="picker-item" disabled={!e.available} onClick={() => { setQuick(e); setQuickClass(lastClass || (classNames.length === 1 ? classNames[0] : "")); setNoClass(false); }}>
                <b>{e.number} · {e.title}</b><span>{e.subtitle}</span>
                <span className={`chip ${e.status === "approved" ? "okc" : "draft"}`}>{e.status === "approved" ? "תוכן מאושר" : "תוכן טיוטה"}</span>
              </button>
            ))}
          </div>
          {error && <div className="note warn">{error}</div>}
        </section>
        <p className="muted sm"><a href="/teacher/privacy">פרטיות ושמירת מידע</a></p>
      </div>
      {quick && (
        <div className="t-drawer-bg" onClick={() => setQuick(null)}>
          <section className="panel quick-open" role="dialog" aria-label="פתיחת שיעור" onClick={(e) => e.stopPropagation()}>
            <div className="t-card-top"><div className="t-h">{quick.number} · {quick.title}</div><button className="x big" onClick={() => setQuick(null)} aria-label="סגור">×</button></div>
            <p>{quick.goal}</p>
            <div className="muted sm">{quick.meta_minutes ? `כ־${quick.meta_minutes} דקות · ` : ""}{quick.meta_grades}{quick.meta_prior ? ` · ידע קודם: ${quick.meta_prior}` : ""}</div>
            {quick.status === "draft" && <div className="note warn">התוכן של התרגיל הזה עדיין טיוטה וממתין לאישור. אפשר להשתמש בו, אבל כדאי לקרוא אותו קודם.</div>}
            <div className="sm"><a href={`/teacher/prep`}>צריכים להגדיר רמזים וציון? האשף המלא</a> · <a href={`/api/teacher/prep/${quick.id}/sheet`} target="_blank" rel="noopener">דף הכנה להדפסה</a></div>
            {classNames.length > 0 && (
              <div className="stack">
                <b className="sm">איזו כיתה?</b>
                <div className="chips" role="group" aria-label="כיתה">
                  {classNames.map((c) => <button key={c} type="button" className={`chip-btn sm ${quickClass === c ? "sel" : ""}`} aria-pressed={quickClass === c}
                    onClick={() => { setQuickClass(c); setNoClass(false); }}>{quickClass === c ? "✓ " : ""}{c}</button>)}
                  <button type="button" className={`chip-btn sm ${noClass ? "sel" : ""}`} aria-pressed={noClass} onClick={() => { setQuickClass(""); setNoClass(true); }}>{noClass ? "✓ " : ""}בלי כיתה</button>
                </div>
              </div>
            )}
            {live.length > 0 && <div className="note warn sm">יש כבר שיעור חי (קוד <span dir="ltr">{live[0].code}</span>). השיעור החדש ייפתח בנוסף אליו.</div>}
            <div className="muted sm">3 רמזים, שאלה פתוחה, ללא ניכוי ותדריך בטיחות. השיעור על הקלטה, בלי בדיקת עמדה.</div>
            <button className="primary big" disabled={classNames.length > 0 && !quickClass && !noClass} onClick={start}>
              {classNames.length > 0 && !quickClass && !noClass ? "בחרו כיתה כדי לפתוח" : "פתיחת שיעור"}</button>
          </section>
        </div>
      )}
    </div>
  );
}

export function TeacherHeader({ tab = "live" }: { tab?: "live" | "prep" | "class" | "students" | "content" | "stations" | "users" }) {
  const [llm, setLlm] = useState<boolean | null>(null);
  const [me, setMe] = useState<Me | null>(null);
  const [liveLesson, setLiveLesson] = useState<LessonItem | null>(null);
  const [ai, setAi] = useState<{ name: string; label: string } | null>(null);
  useEffect(() => { api.status().then((x) => { setLlm(x.llm); setAi({ name: x.ai_provider, label: x.ai_label }); }).catch(() => setLlm(null)); }, []);
  // The open lesson is one tap away from every teacher screen (UI plan, item 10).
  useEffect(() => {
    let alive = true;
    const f = () => teacherApi.lessons().then((ls) => {
      const open = ls.filter((l) => !l.closed && !l.planned);
      if (alive) setLiveLesson(open.sort((a, b) => (b.safety ?? 0) - (a.safety ?? 0) || (b.attention ?? 0) - (a.attention ?? 0))[0] ?? null);
    }).catch(() => {});
    f(); const h = setInterval(f, 5000); return () => { alive = false; clearInterval(h); };
  }, []);
  const onThatLesson = liveLesson && location.pathname === `/teacher/${liveLesson.id}`;
  useEffect(() => {
    authApi.me().then(setMe).catch(() => { location.href = `/teacher/login?next=${encodeURIComponent(location.pathname)}`; });
  }, []);
  return (
    <header className="t-header">
      <div className="t-header-in">
        <HomeLink />
        <div className="t-brand">מנטור מעבדה · מורה</div>
        <nav className="t-tabs" aria-label="לשוניות">
          <a href="/teacher" className={tab === "live" ? "cur" : ""}>היום</a>
          <a href="/teacher/prep" className={tab === "prep" ? "cur" : ""}>הכנת שיעור</a>
          <a href="/teacher/class" className={tab === "class" || tab === "students" ? "cur" : ""}>כיתות</a>
          <a href="/teacher/stations" className={tab === "stations" ? "cur" : ""}>עמדות</a>
          <a href="/teacher/content" className={tab === "content" ? "cur" : ""}>תוכן</a>
          {(me?.role === "content_admin" || me?.demo) && <a href="/teacher/users" className={tab === "users" ? "cur" : ""}>משתמשים</a>}
        </nav>
        {liveLesson && !onThatLesson && (
          <a className={`t-livebadge ${liveLesson.safety ? "safety" : liveLesson.attention ? "attn" : ""}`} href={`/teacher/${liveLesson.id}`}>
            <span className="t-livedot" aria-hidden="true" />שיעור חי{liveLesson.class_name ? ` · ${liveLesson.class_name}` : ""}
            {!!liveLesson.safety && <b> · ⚠ בטיחות</b>}
            {!liveLesson.safety && !!liveLesson.attention && <b> · {liveLesson.attention} מחכים</b>}
          </a>
        )}
        {me && !me.demo && (
          <span className="t-user">{me.name}{me.role && me.role !== "teacher" ? ` · ${me.role_label ?? ""}` : ""} <a className="t-priv" href="/teacher/privacy">פרטיות</a>
            <button className="t-logout" onClick={async () => { await authApi.logout(); location.href = "/teacher/login"; }}>יציאה</button>
          </span>
        )}
        {llm !== null && (
          <span className={`t-llm ${llm ? "on" : ""}`} title={mentorHelp(ai?.name)}>{mentorLabel(ai?.name, llm)}</span>
        )}
      </div>
      {me?.demo && (
        <div className="t-demo">מצב הדגמה: אין חשבונות מורים, ולכן כל מי שמגיע לכתובת רואה את מסך המורה. להגדרת כניסה: <code dir="ltr">python3 tools/add_teacher.py</code></div>
      )}
    </header>
  );
}

export function TeacherLogin() {
  const [u, setU] = useState("");
  const [p, setP] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const next = new URLSearchParams(location.search).get("next") || "/teacher";
  const [noAccounts, setNoAccounts] = useState(false);
  useEffect(() => { api.status().then((x) => setNoAccounts(!x.teacher_accounts && !x.demo)).catch(() => {}); }, []);
  const go = async () => {
    try { await authApi.login(u, p); location.href = next.startsWith("/") ? next : "/teacher"; }
    catch (e) {
      const m = e instanceof ApiError ? e.message : "";
      setErr(m === "locked" ? "יותר מדי ניסיונות. נסו שוב בעוד כמה דקות." : "שם משתמש או סיסמה שגויים.");
    }
  };
  return (
    <div className="t-page">
      <header className="t-header"><div className="t-header-in"><HomeLink /><div className="t-brand">מנטור מעבדה · מורה</div></div></header>
      <div className="join">
        <form className="panel join-box" onSubmit={(e) => { e.preventDefault(); go(); }}>
          <div className="lead">כניסת מורים</div>
          <label className="field-label" htmlFor="u">שם משתמש</label>
          <input id="u" className="join-input" dir="ltr" autoComplete="username" value={u} onChange={(e) => setU(e.target.value)} />
          <label className="field-label" htmlFor="p">סיסמה</label>
          <input id="p" className="join-input" dir="ltr" type="password" autoComplete="current-password" value={p} onChange={(e) => setP(e.target.value)} />
          <button className="primary big" type="submit" disabled={!u || !p}>כניסה</button>
          {err && <div className="note warn">{err}</div>}
          {noAccounts && <div className="note">עדיין לא הוגדר אף חשבון מורה. מנהל המערכת מוסיף חשבון בשרת: <code dir="ltr">python3 tools/add_teacher.py</code></div>}
        </form>
      </div>
    </div>
  );
}

export function TeacherLive({ lessonId }: { lessonId: string }) {
  const [live, setLive] = useState<Live | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [projector, setProjector] = useState(false);
  const [review, setReview] = useState<Live["confirm_result"] | null>(null);
  const [me, setMe] = useState<Me | null>(null);
  const [noteOpen, setNoteOpen] = useState(false);
  const [ending, setEnding] = useState(false);
  const [levels, setLevels] = useState<Level[]>([]);
  useEffect(() => { authApi.me().then(setMe).catch(() => {}); teacherApi.levels().then((r) => setLevels(r.levels)).catch(() => {}); }, []);
  const sub = me?.role === "substitute";              // round 2, 4.1: a substitute runs the lesson, not the grades
  const refresh = useCallback(async () => { try { setLive(await teacherApi.live(lessonId)); } catch { /* keep */ } }, [lessonId]);
  useEffect(() => { refresh(); const h = setInterval(refresh, 1000); return () => clearInterval(h); }, [refresh]);
  if (!live) return <div className="loading">טוען…</div>;
  const L = live.lesson;
  const inquiry = L.kind === "inquiry";             // docs/23, stage 8: an inquiry lesson's groups are flows
  const isFlow = (id: string) => live.cards.find((c) => c.id === id)?.kind === "flow";
  const joinUrl = `${location.origin}/join?code=${L.code}`;
  const hands = live.cards.filter((c) => c.hand_since !== null).sort((a, b) => (b.hand_since ?? 0) - (a.hand_since ?? 0));
  if (projector) return <Projector live={live} joinUrl={joinUrl} onClose={() => setProjector(false)}
    onRemove={async (id) => setLive(await teacherApi.removeSnapshot(lessonId, id))} />;

  return (
    <div className="t-page">
      <TeacherHeader />
      <div className="t-wrap">
        {live.closes_in_s != null && live.closes_in_s <= 1800 && (
          <div className="note warn t-closing" role="status">
            <b>השיעור ייסגר אוטומטית בעוד {Math.max(1, Math.ceil(live.closes_in_s / 60))} דקות.</b>{" "}
            {live.working ? `${countF(live.working, "קבוצה", "קבוצות")} עדיין ${live.working === 1 ? "עובדת" : "עובדות"}.` : ""}
            <button className="secondary auto sm-btn" onClick={async () => setLive(await teacherApi.extend(lessonId))}>הוסיפו שעה</button>
          </div>
        )}
        {live.alerts.filter((a) => a.kind === "hazard").map((a) => (
          <div key={`hz-${a.session}`} className="t-safety t-distress" role="alert">
            <b>סכנה בעמדה · {a.station}:</b> {a.text} <span className="sm">{a.suggest}</span>
            <button className="primary" onClick={async () => { await teacherApi.action(a.session!, "hold_release"); refresh(); }}>בדקתי, אפשר להמשיך</button>
          </div>
        ))}
        {live.alerts.filter((a) => a.kind === "distress").map((a) => (
          <div key={a.session} className="t-safety t-distress" role="alert">
            <b>פנייה רגישה · {a.station}:</b> {a.text} <span className="sm">{a.suggest}</span>
            <button className="primary" onClick={async () => { await teacherApi.action(a.session!, "concern_done"); refresh(); }}>טיפלתי</button>
          </div>
        ))}
        {live.alerts.some((a) => a.kind === "safety") && (
          <div className="t-safety" role="alert">
            <b>בטיחות:</b> {live.alerts.filter((a) => a.kind === "safety").map((a) => a.text).join(" · ")}
          </div>
        )}
        {L.status === "draft" && <div className="note warn">תוכן התרגיל הזה עדיין טיוטה וממתין לאישור.</div>}

        <section className="panel t-lesson" aria-label="תרגיל פעיל">
          <div>
            <div className="muted sm">{L.closed ? "תרגיל" : "תרגיל פעיל"}</div>
            <div className="t-ex">{exerciseName(L.exercise_id)} · {L.title}: {L.subtitle}</div>
          </div>
          {!L.closed ? <>
            <div className="t-code">
              <div className="muted sm">קוד שיעור</div>
              <div className="t-code-n" dir="ltr">{L.code}</div>
            </div>
            <div className="muted sm">{inquiry ? "ניסוי חקר" : `עצירה בשנייה ${L.stop_s}`} · {mmss(L.elapsed)} מתחילת השיעור · הצטרפות: <span dir="ltr">{joinUrl}</span></div>
          </> : <div className="muted sm">השיעור הסתיים אחרי {mmss(L.elapsed)}. הקוד כבר לא פעיל.</div>}
          <div className="t-actions">
            {/* docs/20, B1: the class level; the teacher can change it mid-lesson (a substitute only sees it) */}
            {L.closed || sub || !levels.length
              ? <span className="t-level-tag" title="הרמה שבה השיעור רץ">רמה: {L.level_label ?? "לא נקבעה"}</span>
              : <label className="t-pace" title="כרטיסים, מילון וניסוח המנטור עוברים לרמה החדשה מהמשפט הבא של כל קבוצה">
                  <span className="muted sm">רמת הכיתה</span>
                  <select className="t-level-sel" value={L.level ?? ""} onChange={async (e) => {
                    const lv = levels.find((x) => x.id === e.target.value);
                    if (lv && confirm(`להעביר את כל הקבוצות לרמה ${lv.label}?`)) setLive(await teacherApi.lessonLevel(lessonId, lv.id));
                  }}>
                    {!L.level && <option value="">לא נקבעה</option>}
                    {levels.map((x) => <option key={x.id} value={x.id}>{x.label}</option>)}
                  </select>
                </label>}
            {!L.closed && !inquiry && (
              <label className="t-pace">
                <span className="muted sm">עצירה לדיון</span>
                <select value={live.pace_limit} onChange={async (e) => setLive(await teacherApi.pace(lessonId, Number(e.target.value)))}>
                  <option value={-1}>בלי עצירה</option>
                  {live.steps.slice(0, 5).map((st, i) => <option key={st} value={i}>אחרי שלב {st}</option>)}
                </select>
              </label>
            )}
            {!L.closed && <button className="secondary auto" onClick={() => setProjector(true)}
              title="מסך להקרנה לכיתה: קוד הצטרפות והתקדמות בלי שמות ובלי תשובות">מצב מקרן</button>}
            {!L.closed && <>
              <button className="secondary auto" onClick={async () => setLive(await teacherApi.lessonAction(lessonId, "pause"))}>השהה את כולם</button>
              {live.cards.some((c) => c.paused) && <button className="primary" onClick={async () => setLive(await teacherApi.lessonAction(lessonId, "resume"))}>המשך לכולם</button>}
              <button className="secondary auto" disabled={!!L.warned} title="הודעה לכל הטאבלטים: נשארו 5 דקות"
                onClick={async () => setLive(await teacherApi.lessonAction(lessonId, "warn5"))}>{L.warned ? "נשלח: עוד 5 דקות ✓" : "עוד 5 דקות"}</button>
            </>}
            {!sub && (
              <label className="t-pace" title="מה התלמידים רואים במסך הסיכום אחרי שאישרתם את הציון">
                <span className="muted sm">התלמידים רואים</span>
                <select value={L.share ?? "note"} onChange={async (e) => setLive(await teacherApi.share(lessonId, e.target.value as "note" | "grade" | "none"))}>
                  <option value="note">את ההערה שלי</option>
                  <option value="grade">את הציון וההערה</option>
                  <option value="none">שום דבר</option>
                </select>
              </label>
            )}
            <button className="secondary auto" aria-expanded={noteOpen} onClick={() => setNoteOpen(!noteOpen)}>{L.note ? "פתק למורה ✓" : "פתק למורה"}</button>
            {!sub && <details className="t-exp">
              <summary className="secondary auto">ייצוא ציונים</summary>
              <div className="t-exp-pop">
                <a className="t-export" href={`/api/teacher/lessons/${lessonId}/export.csv?by=student`}>לפי תלמיד<span className="muted sm"> · שורה לכל תלמיד, מוכן ליומן ציונים</span></a>
                <a className="t-export" href={`/api/teacher/lessons/${lessonId}/export.csv?by=group`}>לפי קבוצה<span className="muted sm"> · כל ההיבטים וההערות</span></a>
              </div>
            </details>}
            {!L.closed && <button className="secondary auto t-end" onClick={() => setEnding(true)}>סיום שיעור</button>}
          </div>
          {noteOpen && !L.closed && <HandoffNote live={live} />}
        </section>
        {ending && !L.closed && (
          <div className="s2-modal-bg" role="dialog" aria-modal="true" aria-labelledby="end-h" onClick={() => setEnding(false)}>
            <div className="s2-modal" onClick={(e) => e.stopPropagation()}>
              <h2 id="end-h">לסיים את השיעור?</h2>
              <p>קבוצות חדשות לא יוכלו להצטרף. {live.working ? `${live.working === 1 ? "קבוצה אחת עדיין עובדת" : `${live.working} קבוצות עדיין עובדות`}.` : "כל הקבוצות סיימו."}</p>
              <div className="s2-modal-actions">
                <button className="secondary auto" onClick={() => setEnding(false)}>ביטול</button>
                {!!live.working && <button className="secondary auto" onClick={async () => { setLive(await teacherApi.lessonAction(lessonId, "close")); setEnding(false); }}>לסיים, והקבוצות יסיימו את התרגיל</button>}
                <button className="primary" onClick={async () => { setLive(await teacherApi.lessonAction(lessonId, live.working ? "close_all" : "close")); setEnding(false); }}>
                  {live.working ? "לסיים ולעצור את כל הקבוצות" : "לסיים"}</button>
              </div>
            </div>
          </div>
        )}
        {L.closed && <LessonSummary live={live} />}

        {live.pace_limit >= 0 && !L.closed && (
          <div className="note t-pace-note">הכיתה עוצרת אחרי שלב <b>{live.steps[live.pace_limit]}</b> לדיון.
            {" "}{live.cards.filter((c) => c.step >= live.pace_limit).length} מתוך {live.cards.length} קבוצות כבר שם.
            <button className="secondary auto" onClick={async () => setLive(await teacherApi.pace(lessonId, -1))}>שחררו את כולם</button></div>
        )}
        {hands.length > 0 && (
          <section className="panel t-hands" aria-label="מבקשים את המורה" aria-live="polite">
            <div className="t-h">✋ מבקשים את המורה · {hands.length}</div>
            {hands.map((c) => (
              <div key={c.id} className="t-hand">
                <b>{c.label}</b>
                {!!c.member_names?.length && <span className="muted sm">{c.member_names.join(" · ")}</span>}
                <span className="sm">{c.stage} · מחכים {mmss(c.hand_since ?? 0)}</span>
                <button className="primary" onClick={async () => { await teacherApi.action(c.id, "hand_done"); refresh(); }}>טיפלתי</button>
              </div>
            ))}
          </section>
        )}

        <div className="t-row">
          <section className="t-cards-wrap" aria-label="עמדות ותלמידים">
            <div className="t-h">עמדות ותלמידים</div>
            {!live.cards.length && <div className="panel t-empty">עדיין אין עמדות. בעמדה פותחים את מסך ההצטרפות ומקלידים את הקוד <b dir="ltr">{L.code}</b>.</div>}
            {!!live.attention?.length && (
              <div className="t-attention" aria-label="קבוצות שדורשות תשומת לב">
                <span className="sm muted">דורשות תשומת לב:</span>
                {live.attention.map((id) => {
                  const c = live.cards.find((x) => x.id === id);
                  return c ? <button key={id} className="t-att-chip" onClick={() => setOpen(id)}>
                    <b>{c.label}</b>{c.flag && <span className="sm"> · {FLAG_ICON[c.flag] ?? ""} {c.flag}</span>}
                  </button> : null;
                })}
              </div>
            )}
            <div className="t-cards">
              {live.cards.map((c) => c.kind === "flow"
                ? <FlowCard key={c.id} c={c as unknown as FlowCardT} closed={L.closed} onOpen={() => setOpen(c.id)} refresh={refresh} />
                : <StationCard key={c.id} c={c} closed={L.closed} onOpen={() => setOpen(c.id)} refresh={refresh} />)}
            </div>
          </section>
          <aside className="panel t-alerts" aria-label="התראות">
            <div className="t-h">התראות</div>
            {!live.alerts.length && <div className="muted">אין התראות.</div>}
            {live.alerts.map((a, i) => (
              <div key={i} className="t-alert" style={{ background: ALERT_STYLE[a.kind]?.[0] }}>
                <div className="t-alert-k" style={{ color: ALERT_STYLE[a.kind]?.[1] }}>{a.title}</div>
                <div>{a.text}</div>
                <div className="t-suggest">הצעה: {a.suggest}</div>
                {["distress", "offensive", "struggling", "offtopic", "hand"].includes(a.kind) && a.session && (
                  <button className="sm" onClick={async () => { await teacherApi.action(a.session!, a.kind === "offtopic" ? "offtopic_done" : a.kind === "hand" ? "hand_done" : "concern_done"); refresh(); }}>טיפלתי</button>
                )}
                {a.kind === "trigger" && a.session && a.event && (
                  <button className="sm" onClick={async () => { await teacherApi.flowTrigger(a.session!, a.event!); refresh(); }}>הפעלת האירוע</button>
                )}
              </div>
            ))}
          </aside>
        </div>

        <div className="t-row">
          <section className="panel t-section grow" aria-label="מחוון כיתתי">
            <div className="t-card-top">
              <div className="t-h">{inquiry ? "יכולות" : "מחוון כיתתי"} · {exerciseName(L.exercise_id)} <span className="muted sm">(ציון מוצע, לאישור המורה)</span></div>
              {inquiry && !sub && live.cards.some((c) => !c.confirmed && c.finished) && (
                <button className="secondary auto" onClick={async () => {
                  for (const c of live.cards) if (!c.confirmed && c.finished) await teacherApi.flowAct(c.id, "confirm_suggested").catch(() => {});
                  refresh();
                }}>אשרו את ההצעות של הקבוצות שסיימו</button>
              )}
              {!inquiry && live.cards.some((c) => !c.confirmed) && (
                <button className="secondary auto" onClick={async () => { const r = await teacherApi.confirmAll(lessonId); setLive(r); setReview(r.confirm_result ?? null); }}>
                  אשרו את כל ההצעות המלאות
                </button>
              )}
            </div>
            {review && (
              <div className={`note ${review.review.length ? "warn" : "ok"} sm`}>
                אושרו {countF(review.confirmed.length, "קבוצה", "קבוצות")}.
                {review.review.length > 0 && <> לבדיקה ידנית: {review.review.map((x) => `${x.label} (${x.reason})`).join(" · ")}</>}
              </div>
            )}
            {inquiry ? <FlowAbilitiesTable live={live} onOpen={setOpen} /> : <>
              <RubricTable live={live} />
              <details className="sm"><summary className="muted">מה קובע 0, 1 ו־2 בכל היבט</summary>
                <ul className="t-help">{live.rubric_aspects.map((a) => <li key={a}><b>{a}:</b> {live.rubric_help?.[a]}</li>)}</ul>
              </details>
            </>}
          </section>
          <section className="panel t-section side" aria-label="תפיסות שגויות">
            <div className="t-h">תפיסות שגויות בשיעור</div>
            {!live.misconceptions.length && <div className="muted">עדיין לא זוהו.</div>}
            {live.misconceptions.map((m) => {
              const max = Math.max(...live.misconceptions.map((x) => x.count));
              return (
                <div key={m.id} className="t-mis">
                  <div className="t-mis-row"><span>{m.label}</span><b>{m.count}</b></div>
                  <div className="t-bar"><div style={{ width: `${(m.count / max) * 100}%` }} /></div>
                </div>
              );
            })}
          </section>
        </div>
      </div>
      {open && isFlow(open) && <FlowDrawer fid={open} onClose={() => setOpen(null)} refresh={refresh} sub={sub}
        onSnapshot={L.closed ? undefined : async (text) => setLive(await teacherApi.addSnapshot(lessonId, open, text))} />}
      {open && !isFlow(open) && <DetailDrawer sid={open} onClose={() => setOpen(null)} refresh={refresh}
        onSnapshot={L.closed ? undefined : async (text, attempt) => setLive(await teacherApi.addSnapshot(lessonId, open, text, attempt))} />}
    </div>
  );
}

function HandoffNote({ live }: { live: Live }) {
  const [text, setText] = useState(live.lesson.note ?? "");
  const [saved, setSaved] = useState(false);
  return (
    <div className="stack">
      <label className="field-label" htmlFor="hn">הערה למורה הקבועה</label>
      <textarea id="hn" rows={2} maxLength={600} value={text} placeholder="למשל: קבוצה 3 צריכה חיזוק בקריאת גרף. נשאר לחזור על מושג ההחלקה." onChange={(e) => { setText(e.target.value); setSaved(false); }} />
      <div><button className="secondary auto" onClick={async () => { await teacherApi.lessonNote(live.lesson.id, text); setSaved(true); }}>שמירת ההערה</button>
        {saved && <span className="muted sm"> נשמר. ההערה מופיעה בסיכום השיעור.</span>}</div>
    </div>
  );
}

function LessonSummary({ live }: { live: Live }) {
  const done = live.cards.filter((c) => c.state === "CLOSED").length;
  const working = live.cards.filter((c) => c.state !== "CLOSED").length;
  const confirmed = live.cards.filter((c) => c.confirmed).length;
  // Round 2, 6.1: the average counts only the groups that finished (an unfinished group is not a 0).
  const fin = live.cards.filter((c) => c.state === "CLOSED");
  const score = (c: Card) => (c.kind === "flow" ? (c as unknown as FlowCardT).abilities_total ?? 0 : c.total);
  const avg = fin.length ? fin.reduce((a, c) => a + score(c), 0) / fin.length : 0;
  const top = [...live.misconceptions].sort((a, b) => b.count - a.count).filter((m) => m.count > 0).slice(0, 3);
  return (
    <section className="panel t-section t-summary" aria-label="סיכום שיעור">
      <div className="t-h">השיעור הסתיים · סיכום</div>
      <div className="t-sum-grid">
        <div><b>{done}</b><span>קבוצות סיימו</span></div>
        <div><b>{working}</b><span>עדיין עובדות (יכולות לסיים)</span></div>
        <div><b>{fin.length ? `${avg.toFixed(1)}/8` : "—"}</b><span>ממוצע מחוון ({fin.length} מתוך {live.cards.length} סיימו)</span></div>
        <div><b>{confirmed}/{live.cards.length}</b><span>ציונים אושרו</span></div>
      </div>
      {top.length > 0 && <div className="sm">תפיסות שגויות בשיעור: {top.map((m) => `${m.label} (${m.count})`).join(" · ")}</div>}
      {working > 0 && <div className="note warn sm">{working === 1 ? "קבוצה אחת עדיין עובדת" : `${working} קבוצות עדיין עובדות`}: הן יכולות לסיים את התרגיל, והציונים שלהן יתעדכנו.</div>}
      <HandoffNote live={live} />
      <div className="t-actions">
        {live.lesson.class_name && <a className="secondary auto link-btn" href={`/teacher/class`}>לסיכום הכיתה</a>}
        <a className="secondary auto link-btn" href="/teacher">למסך הבית</a>
      </div>
    </section>
  );
}

function StationCard({ c, closed, onOpen, refresh }: { c: Card; closed?: boolean; onOpen: () => void; refresh: () => void }) {
  const [err, setErr] = useState<string | null>(null);
  const [mode, setMode] = useState<"hint" | "message" | null>(null);
  const hintOpen = mode !== null;
  const setHintOpen = (on: boolean) => setMode(on ? "hint" : null);
  const [own, setOwn] = useState("");
  const run = async (p: Promise<unknown>) => { try { await p; setErr(null); refresh(); } catch (e) { setErr(e instanceof ApiError ? e.message : "שגיאה"); } };
  const border = c.urgency <= -2 ? "#A12B2B" : c.urgency === -1 ? "#1E4FA8" : c.urgency === 0 ? "#D46A6A" : c.urgency === 1 ? "#E39A4E" : "#D8DEE5";
  return (
    <article className="t-card" style={{ borderColor: border, borderWidth: c.urgency < 2 ? (c.urgency < 0 ? 3 : 2) : 1 }}>
      <div className="t-card-top"><b>{c.label}</b><span className="muted sm">{c.paused ? "מושהה" : `שלב ${(c.phase ?? 0) + 1} מתוך 5 · ${c.phase_label ?? c.stage}`}</span></div>
      {!!c.member_names?.length && <div className="t-members sm">{c.member_names.join(" · ")}</div>}
      {c.simple && <span className="t-info-tag sm">תצוגה פשוטה</span>}
      <div className="t-card-stage"><span className="t-stage">{c.stage}</span>{!closed && !c.finished && <span className="muted sm">{mmss(c.seconds_in_state)} בשלב</span>}</div>
      <div className="sm">השערה אחרונה: <b>{c.hypothesis_label ?? "—"}</b></div>
      <div className="t-card-top sm muted">
        <span>רמזים: {c.hints_used} מתוך {c.quota}{!!(c.questions?.definition || c.questions?.confusion) && <> · <span className="t-info-tag" title="שאלות הבנה: ביקשו הגדרה של מונח או כתבו שלא הבינו">שאלות הבנה {(c.questions?.definition ?? 0) + (c.questions?.confusion ?? 0)}</span></>}</span>
        {c.flag && <span className="t-flag" style={{ background: (FLAG_STYLE[c.flag] ?? FLAG_STYLE["בטיחות"])[0], color: (FLAG_STYLE[c.flag] ?? FLAG_STYLE["בטיחות"])[1] }}><span aria-hidden="true">{FLAG_ICON[c.flag]} </span>{c.flag}</span>}
      </div>
      <div className="t-card-actions">
        <button onClick={onOpen}>פתח יומן</button>
        {!closed && c.can_hint && <button onClick={() => setMode(mode === "hint" ? null : "hint")} aria-expanded={mode === "hint"}>שליחת רמז</button>}
        {!closed && <button onClick={() => setMode(mode === "message" ? null : "message")} aria-expanded={mode === "message"}>הודעה</button>}
        {!closed && <button onClick={() => run(teacherApi.action(c.id, c.paused ? "resume" : "pause", undefined, c.label))}>{c.paused ? "המשך" : "השהה"}</button>}
      </div>
      {hintOpen && (
        <div className="t-hint-panel">
          {mode === "hint" && c.can_hint && (c.next_hint
            ? <div className="sm"><span className="muted">רמז {c.hints_used + 1} מתוך {c.hints_total}:</span> {c.next_hint}</div>
            : <div className="sm muted">הקבוצה קיבלה את כל רמזי הסולם. אפשר לכתוב רמז משלכם.</div>)}
          <textarea rows={2} maxLength={200} value={own} onChange={(e) => setOwn(e.target.value)}
                    placeholder={mode === "hint" ? "או כתבו רמז במילים שלכם (לא חובה)" : "הודעה לקבוצה. היא מופיעה בטאבלט ולא נספרת כרמז."} />
          <div className="t-hint-actions">
            <button className="primary" disabled={!own.trim() && !(mode === "hint" && c.next_hint)}
                    onClick={async () => { await run(teacherApi.action(c.id, mode === "hint" ? "hint" : "message", own.trim(), c.label)); setOwn(""); setHintOpen(false); }}>
              שליחה: {c.label}
            </button>
            <button onClick={() => { setHintOpen(false); setOwn(""); }}>ביטול</button>
          </div>
        </div>
      )}
      {err && <div className="note warn sm">{err}</div>}
    </article>
  );
}

const INTENT: Record<string, string> = {
  hypothesis: "השערה", question: "שאלה", answer_request: "בקשת תשובה", off_topic: "מחוץ לתחום", other: "אחר", unclear: "לא ברור",
};

const EVENT_LABEL: Record<string, string> = {
  "session.opened": "הצטרפות", "state.changed": "מעבר שלב", "theory.answered": "שאלת הבנה",
  "prediction.submitted": "תחזית", "hypothesis.chosen": "השערה", "channel.opened": "פתיחת ערוץ",
  "channel.closed": "סגירת ערוץ", "contradiction.seen": "סתירה בין ציפייה למדידה", "contradiction.kept": "השאירו את ההשערה", "reading.saved": "קריאה נשמרה", "hint.given": "רמז",
  "reason.evaluated": "נימוק", "exit.answered": "שאלת יציאה", "teacher.paused": "השהיה",
  "teacher.resumed": "המשך", "teacher.message": "הודעת מורה", "student.asked": "שאלה למנטור", "teacher.scored": "ציון אושר",
  "student.safety_ack": "אישרו את כללי הבטיחות", "student.station_check": "בדיקת עמדה", "student.theory_missed": "עברו את שאלת ההבנה אחרי שתי טעויות",
  "student.hand_raised": "ביקשו את המורה", "student.hand_lowered": "ביטלו את הבקשה למורה", "student.hazard": "סכנה בעמדה",
  "student.concern": "פנייה שהמורה צריך/ה לראות", "student.resumed": "המשיכו מטאבלט", "teacher.hand_done": "המורה טיפל/ה בבקשה",
  "teacher.hold_released": "המורה שחרר/ה את העצירה", "teacher.concern_done": "המורה טיפל/ה בפנייה", "teacher.grade_locked": "הציון ננעל",
  "teacher.members": "עודכנו תלמידי הקבוצה", "teacher.merged": "אוחדה עם קבוצה אחרת", "teacher.merged_from": "קבוצה אחרת אוחדה לכאן",
  "teacher.pace": "עצירה לדיון", "teacher.released_device": "העבודה הועברה לטאבלט אחר", "teacher.simple": "תצוגה פשוטה",
  "exit.asked_to_explain": "התבקשו להסביר את תשובת היציאה", "extension.answered": "שאלת הרחבה", "reflection.written": "נכתב הסיכום האישי",
};
const DIR_WORD: Record<string, string> = { up: "עלייה", down: "ירידה", same: "ללא שינוי", unsure: "לא בטוחים" };

function RenameGroup({ d, onSaved }: { d: Detail; onSaved: (d: Detail) => void }) {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState(d.label);
  const [err, setErr] = useState("");
  if (!open) return <button className="link-like sm" onClick={() => { setName(d.label); setOpen(true); }}>שינוי שם הקבוצה</button>;
  return (
    <div className="t-msg">
      <input value={name} maxLength={30} onChange={(e) => setName(e.target.value)} aria-label="שם חדש לקבוצה" />
      <button className="primary" disabled={!name.trim()} onClick={async () => {
        try { onSaved(await teacherApi.rename(d.id, name)); setOpen(false); setErr(""); } catch { setErr("השם לא מתאים. נסו שם אחר."); }
      }}>שמירה</button>
      <button className="secondary auto" onClick={() => setOpen(false)}>ביטול</button>
      {err && <span className="note warn sm">{err}</span>}
    </div>
  );
}

function MembersEditor({ d, onSaved }: { d: Detail; onSaved: () => void }) {
  const [sel, setSel] = useState<string[]>(d.members);
  const [saved, setSaved] = useState(true);
  useEffect(() => { setSel(d.members); setSaved(true); }, [d.id]);
  const toggle = (id: string) => { setSel((m) => (m.includes(id) ? m.filter((x) => x !== id) : [...m, id])); setSaved(false); };
  return (
    <div className="box">
      <div className="t-card-top"><span className="muted sm">תלמידי הקבוצה</span>
        {!saved && <button className="secondary auto sm-btn" onClick={async () => { await teacherApi.setMembers(d.id, sel); setSaved(true); onSaved(); }}>שמירה</button>}</div>
      <div className="chips">
        {d.roster.filter((r) => sel.includes(r.id)).map((r) => (
          <button key={r.id} className="chip-btn sm sel" onClick={() => toggle(r.id)} aria-label={`הסרת ${r.name} מהקבוצה`}>{r.name} ×</button>
        ))}
        {!sel.length && <span className="muted sm">עוד לא נבחרו תלמידים.</span>}
      </div>
      <details className="t-add-members"><summary className="muted sm">+ הוספת תלמיד לקבוצה</summary>
        <div className="chips">
          {d.roster.filter((r) => !sel.includes(r.id)).map((r) => (
            <button key={r.id} className="chip-btn sm" onClick={() => toggle(r.id)}>{r.name}</button>
          ))}
        </div>
      </details>
    </div>
  );
}

function DetailDrawer({ sid, onClose, refresh, onSnapshot }: { sid: string; onClose: () => void; refresh: () => void; onSnapshot?: (text: string, attempt?: number) => void }) {
  const [snapped, setSnapped] = useState<string[]>([]);
  const [d, setD] = useState<Detail | null>(null);
  const [released, setReleased] = useState(false);
  const [msg, setMsg] = useState("");
  useEffect(() => { let a = true; const f = () => teacherApi.detail(sid).then((x) => a && setD(x)); f(); const h = setInterval(f, 1500); return () => { a = false; clearInterval(h); }; }, [sid]);
  if (!d) return null;
  return (
    <div className="t-drawer-bg" onClick={onClose}>
      <aside className="t-drawer" onClick={(e) => e.stopPropagation()} aria-label="פירוט עמדה">
        <div className="t-card-top"><div className="t-h">{d.label} · {d.stage}</div><button className="x big" onClick={onClose} aria-label="סגור">×</button></div>
        <RenameGroup d={d} onSaved={(nd) => { setD(nd); refresh(); }} />
        {/* Hidden until clicked: teachers project this screen (UI plan, item 3). */}
        {d.expected && <details className="box t-key"><summary className="muted sm">מסקנה מצופה (למורה בלבד) · לחצו להצגה</summary><div>{d.expected.cause_label}. {d.expected.conclusion}</div></details>}

        {d.roster.length > 0 && <MembersEditor d={d} onSaved={refresh} />}

        {d.substitute ? <div className="note sm">ציונים והערכה נשארים למורה הקבועה. אפשר להשאיר לה פתק מהמסך הראשי.</div> : <>
          <ScoreEditor d={d} onSaved={(nd) => { setD(nd); refresh(); }} />
          <GroupAssist key={d.id} load={() => teacherApi.assist(d.id)} />
        </>}

        <div className="t-h sm2">עבודת התלמידים</div>
        <div className="sm">תחזית: {d.prediction ? Object.entries(d.prediction.directions).map(([k, v]) => `${k} ${v === "up" ? "↑" : v === "down" ? "↓" : "="}`).join(" · ") + (d.prediction.text ? ` · ״${d.prediction.text}״` : "") : "—"}</div>
        <div className="sm">השערה: {d.hypothesis_label ?? "—"}</div>
        <div className="sm">קריאות: {d.readings.length ? d.readings.map((r) => `${r.name} ${r.value === null ? "חסר" : fmt(r.value)} (שנייה ${r.t})`).join(" · ") : "—"}</div>
        {d.attempts.map((a, i) => (
          <div key={i} className={`note ${a.passed ? "ok" : "warn"} sm t-attempt`}>
            <span>נימוק {i + 1}: ״{a.text || "—"}״ · {a.outcome_label ?? a.outcome}{a.misconception_label ? ` (${a.misconception_label})` : ""}
              {a.hypothesis_label ? ` · השערה: ${a.hypothesis_label}` : ""}{a.missing.length ? ` · חסר: ${a.missing.join(", ")}` : ""}</span>
            {onSnapshot && a.text && (
              <button className="secondary auto sm-btn" disabled={snapped.includes(String(i))}
                      onClick={() => { onSnapshot(a.text, i); setSnapped([...snapped, String(i)]); }}>
                {snapped.includes(String(i)) ? "נוסף לדיון ✓" : "לדיון בכיתה"}
              </button>
            )}
          </div>
        ))}
        {d.exit_answer && (
          <div className={`note sm ${d.exit_check && !d.exit_check.ok ? "warn" : ""}`}>
            שאלת יציאה: ״{d.exit_answer}״
            {d.exit_check && (d.exit_check.wrong.length > 0
              ? <div><b>לבדיקה:</b> התשובה כוללת רעיון שגוי ({d.exit_check.wrong.join(", ")}).</div>
              : !d.exit_check.ok ? <div><b>לבדיקה:</b> התשובה לא משתמשת במושג מהתרגיל.</div>
              : <div className="muted">משתמשת במושג: {d.exit_check.concepts.join(", ")}</div>)}
          </div>
        )}
        {d.hints.length > 0 && <div className="sm">רמזים: {d.hints.map((h) => `${h.level}${h.by === "teacher" ? " (מהמורה)" : ""}: ״${h.text}״`).join(" · ")}</div>}
        {d.asks.length > 0 && (
          <>
            <div className="t-h sm2">שאלות למנטור</div>
            {d.asks.map((q, i) => (
              <div key={i} className="box sm">
                <div><b>ש:</b> {q.q} <span className="muted">({INTENT[q.intent] ?? q.intent})</span></div>
                <div><b>ת:</b> {q.a} <span className="muted">{q.source === "llm" ? "· נוסח ע״י Claude" : "· טקסט מאושר"}</span></div>
              </div>
            ))}
          </>
        )}

        <div className="t-card-top">
          <span className="muted sm">הקבוצה עברה לטאבלט אחר?</span>
          <button className="secondary auto sm-btn" onClick={async () => {
            if (confirm("לשחרר את העמדה? הטאבלט הבא שיפתח את כתובת העמדה ימשיך את העבודה של הקבוצה.")) { setD(await teacherApi.action(d.id, "release")); setReleased(true); }
          }}>העבר לטאבלט אחר</button>
        </div>
        {released && (
          <div className="note ok sm" role="status">
            ✓ העמדה שוחררה. בטאבלט החדש: מצטרפים עם קוד השיעור ובוחרים ״כן, להמשיך״, או פותחים את הכתובת{" "}
            <bdi dir="ltr">{location.origin}/station/{d.id}</bdi>. העבודה של הקבוצה נשמרה.
          </div>
        )}

        <div className="t-card-top">
          <span className="muted sm">תצוגה פשוטה לקבוצה: אותיות גדולות, ניסוח קצר, פחות ערוצים.</span>
          <button className="secondary auto sm-btn" aria-pressed={!!d.simple} onClick={async () => setD(await teacherApi.action(d.id, "simple"))}>{d.simple ? "כיבוי" : "הפעלה"}</button>
        </div>
        {!!d.other_groups?.length && (
          <div className="t-card-top">
            <span className="muted sm">שתי קבוצות שהן בעצם אחת?</span>
            <select aria-label="איחוד עם קבוצה" value="" onChange={async (e) => {
              const into = e.target.value; const name = d.other_groups!.find((g) => g.id === into)?.label;
              if (into && confirm(`לאחד את ${d.label} לתוך ${name}? התלמידים עוברים ל${name}, והכרטיס של ${d.label} נעלם מהרשימה.`)) {
                await teacherApi.merge(d.id, into); onClose(); refresh();
              }
            }}>
              <option value="">איחוד עם…</option>
              {d.other_groups.map((g) => <option key={g.id} value={g.id}>{g.label}</option>)}
            </select>
          </div>
        )}

        <div className="t-h sm2">הודעה לעמדה</div>
        <div className="t-msg t-send">
          <input value={msg} maxLength={200} onChange={(e) => setMsg(e.target.value)} placeholder="למשל: בדקו את תדר היציאה" />
          <button className="primary" disabled={!msg.trim()} onClick={async () => { setD(await teacherApi.action(sid, "message", msg)); setMsg(""); refresh(); }}>שלח</button>
        </div>

        <div className="t-h sm2">ציר זמן</div>
        <ol className="t-timeline">
          {d.timeline.map((e, i) => (
            <li key={i}><span className="muted" dir="ltr">{mmss(Number(e.at_s ?? 0))}</span> {EVENT_LABEL[e.type] ?? "פעולה"}{describe(e)}</li>
          ))}
        </ol>
      </aside>
    </div>
  );
}

// Each cell is a button: on a tablet there is no hover, so a tap shows why the system suggested it.
function RubricTable({ live }: { live: Live }) {
  const [open, setOpen] = useState<{ id: string; i: number } | null>(null);
  const card = open ? live.cards.find((c) => c.id === open.id) : null;
  return (
    <>
      <table className="t-rubric">
        <thead><tr><th>עמדה</th>{live.rubric_aspects.map((a) => <th key={a} title={live.rubric_help?.[a]}>{a}</th>)}<th>סה״כ</th></tr></thead>
        <tbody>
          {live.cards.map((c) => (
            <tr key={c.id}>
              <td className="b">{c.label}</td>
              {c.rubric.map((v, i) => (
                <td key={i} style={{ background: shade(v)[0], color: shade(v)[1] }}>
                  <button className={`t-cell ${open?.id === c.id && open.i === i ? "sel" : ""}`} aria-label={`${c.label} · ${live.rubric_aspects[i]}: ${v ?? "—"}. למה?`}
                          onClick={() => setOpen(open?.id === c.id && open.i === i ? null : { id: c.id, i })}>{v ?? "—"}</button>
                </td>
              ))}
              <td className="b">
                <button className={`t-cell ${open?.id === c.id && open.i === -1 ? "sel" : ""}`} aria-label={`${c.label} · סה״כ ${c.total} מתוך 8`}
                        onClick={() => setOpen(open?.id === c.id && open.i === -1 ? null : { id: c.id, i: -1 })}>{c.rubric.every((x) => x == null) && !c.confirmed ? "— עוד עובדים" : `${c.total}/8`}{c.confirmed ? " ✓" : ""}{c.locked ? " 🔒" : ""}{c.finished === false ? " · לא סיימו" : ""}</button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {card && open && (
        <div className="t-why sm" role="status">
          <b>{card.label} · {open.i === -1 ? "סה״כ" : live.rubric_aspects[open.i]}:</b>{" "}
          {open.i === -1
            ? `${card.total_formula}${card.deduction ? " (ניכוי של נקודה לכל רמז שהקבוצה ביקשה)" : ""}${card.confirmed ? " · אושר בידי המורה" : " · הצעה, לאישורך"}`
            : card.rubric_why?.[open.i] ?? ""}
        </div>
      )}
      <div className="muted sm">0 = לא הודגם · 1 = חלקי או עם רמז · 2 = מלא ועצמאי · — = עוד לא ניתן לשפוט · ✓ = אושר בידי המורה · הקישו על ציון כדי לראות למה</div>
    </>
  );
}

function ScoreEditor({ d, onSaved }: { d: Detail; onSaved: (d: Detail) => void }) {
  const [scores, setScores] = useState<number[]>(d.confirmed_scores ?? d.rubric.map((x) => x ?? 0));
  const [note, setNote] = useState(d.teacher_note);
  const [saved, setSaved] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const changed = scores.some((v, i) => v !== d.rubric[i]);         // differs from the system's suggestion (or not judged yet)
  const locked = !!d.locked;
  // Round 2, 3.4: a change on screen that was not confirmed yet blocks locking, so screen and file agree.
  const base = d.confirmed_scores ?? d.rubric.map((x) => x ?? 0);
  const dirty = scores.some((v, i) => v !== base[i]) || note !== d.teacher_note;
  const sum = scores.reduce((a, b) => a + b, 0);
  const off = d.total?.deduction ?? 0;
  const guard = async (fn: () => Promise<Detail>) => {
    try { setErr(null); onSaved(await fn()); return true; }
    catch (e) {
      setErr(e instanceof ApiError && e.message === "grade is locked" ? "הציון נעול. פתחו נעילה כדי לשנות."
        : e instanceof ApiError && e.message === "confirm first" ? "יש היבטים שעוד לא נשפטו. בחרו ציון לכל היבט ואשרו, ואז נעלו."
        : "לא נשמר. בדקו את ההערה ונסו שוב.");
      return false;
    }
  };
  return (
    <>
      <div className="t-h sm2">ציון {locked ? "(נעול)" : d.confirmed_scores ? "(אושר)" : "(מוצע, לאישור)"}{!d.finished && <span className="t-info-tag"> לא סיימו</span>}</div>
      <table className="t-rubric"><tbody>
        {d.rubric_aspects.map((a, i) => (
          <tr key={a}>
            <td>{a}<div className="muted sm">הצעת המערכת: {d.rubric[i] ?? "—"}{d.rubric_why?.[i] ? ` · ${d.rubric_why[i]}` : ""}</div></td>
            <td>
              <div className="t-score-row" role="group" aria-label={`ציון ל${a}`}>
                {[0, 1, 2].map((v) => (
                  <button key={v} disabled={locked} aria-label={`${a}: ${v}`} aria-pressed={scores[i] === v} className={`chip-btn sm ${scores[i] === v ? "sel" : ""}`}
                          onClick={() => { const n = [...scores]; n[i] = v; setScores(n); setSaved(false); }}>{v}</button>
                ))}
              </div>
            </td>
          </tr>
        ))}
      </tbody></table>
      <div className="t-total" aria-live="polite">סה״כ: <b>{off ? `${sum} − ${off === 1 ? "רמז אחד" : `${off} רמזים`} = ${Math.max(0, sum - off)}` : sum}</b> מתוך 8
        {off > 0 && <span className="muted sm"> (בשיעור הזה יורדת נקודה לכל רמז שהקבוצה ביקשה)</span>}</div>
      <div className="t-msg">
        <input value={note} maxLength={300} disabled={locked} placeholder={changed ? "למה שיניתם? (חובה כשהציון שונה מההצעה)" : "הערה (לא חובה)"}
               onChange={(e) => { setNote(e.target.value); setSaved(false); }} />
        <button className="primary" disabled={locked || (changed && !note.trim())}
                onClick={async () => { if (await guard(() => teacherApi.scores(d.id, scores, note))) setSaved(true); }}>אשר ציון</button>
        {/* Round 3 (docs/18): a note to the group without confirming or changing the grade. */}
        {!locked && note !== d.teacher_note && (
          <button className="secondary auto" onClick={async () => { if (await guard(() => teacherApi.note(d.id, note))) setSaved(true); }}>שמירת הערה בלבד</button>
        )}
      </div>
      {changed && !note.trim() && !locked && <div className="muted sm">הציון שונה מההצעה, ולכן צריך להסביר בכמה מילים. ההערה נכנסת לקובץ הציונים.</div>}
      <div className="t-msg">
        <button className="secondary auto" disabled={!locked && dirty} onClick={() => guard(() => teacherApi.lock(d.id, !locked))}>{locked ? "פתחו נעילה" : "נעלו ציון"}</button>
        <span className="muted sm">{locked ? "הציון לא ישתנה בטעות." : dirty ? "אשרו קודם את השינוי, ואז נעלו." : d.finished ? "נעילה מונעת שינוי בטעות." : "אפשר לנעול גם קבוצה שעוד לא סיימה, אחרי אישור ציון."}</span>
      </div>
      {err && <div className="note warn sm">{err}</div>}
      {saved && <div className="note ok sm">הציון נשמר: {Math.max(0, sum - off)}/8</div>}
    </>
  );
}

function describe(e: Record<string, unknown>): string {
  if (e.type === "state.changed") return ` → ${e.to}`;
  if (e.type === "channel.opened") return `: ${e.channel}${e.expectation ? ` (ציפו: ${DIR_WORD[String(e.expectation)] ?? "—"})` : ""}`;
  if (e.type === "reading.saved") return `: ${e.name} ${e.value ?? "חסר"} (שנייה ${e.t} בהקלטה)`;
  if (e.type === "hint.given") return ` ${e.level}${e.by === "teacher" ? " (מהמורה)" : ""}`;
  if (e.type === "hypothesis.chosen") return `: ${e.code_label ?? ""}${e.after_contradiction ? " (אחרי סתירה)" : ""}`;
  if (e.type === "contradiction.seen") return `: ${e.name} · ציפו: ${DIR_WORD[String(e.expected)] ?? e.expected}, נמדד: ${DIR_WORD[String(e.actual)] ?? e.actual}`;
  if (e.type === "reason.evaluated") return `: ${e.outcome_label ?? ""}`;
  if (e.type === "teacher.message") return `: ״${e.text}״`;
  if (e.type === "student.station_check") return `: ${e.result === "bad" ? "לא תואם" : e.result === "ok" ? "תואם" : "בוטל"}`;
  if (e.type === "student.asked") return `: ״${e.q}״`;
  if (e.type === "student.hand_raised" && e.reason) return `: ${e.reason}`;
  return "";
}

/* Projector mode (UI plan, item 3): what the class may see. No names, no hypotheses, no answers. */
function Projector({ live, joinUrl, onClose, onRemove }: { live: Live; joinUrl: string; onClose: () => void; onRemove: (id: string) => void }) {
  const L = live.lesson;
  const [view, setView] = useState<"join" | "discuss">(live.snapshots.length ? "discuss" : "join");
  const [picked, setPicked] = useState<string[] | null>(null);
  const shown = (picked ?? live.snapshots.slice(0, 3).map((x) => x.id)).filter((id) => live.snapshots.some((x) => x.id === id));
  const shownSnaps = live.snapshots.filter((x) => shown.includes(x.id));
  const qr = qrcode(0, "M");
  qr.addData(joinUrl);
  qr.make();
  const svg = qr.createSvgTag({ cellSize: 8, margin: 2, scalable: true });
  const byStep = live.steps.map((label, i) => ({ label, n: live.cards.filter((c) => c.step === i).length }));
  const max = Math.max(1, ...byStep.map((x) => x.n));
  useEffect(() => {
    const k = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    addEventListener("keydown", k); return () => removeEventListener("keydown", k);
  }, [onClose]);
  return (
    <div className="proj" role="dialog" aria-label="מצב מקרן">
      <div className="proj-top">
        <button className="secondary auto" onClick={onClose}>יציאה ממצב מקרן</button>
        <button className={`secondary auto ${view === "join" ? "on" : ""}`} onClick={() => setView("join")}>הצטרפות והתקדמות</button>
        <button className={`secondary auto ${view === "discuss" ? "on" : ""}`} onClick={() => setView("discuss")}>דיון ({live.snapshots.length})</button>
      </div>
      {view === "discuss" ? (
        <div className="proj-discuss">
          <div className="proj-k">נימוקים מהכיתה · עם מי אתם מסכימים, ולמה?</div>
          {!live.snapshots.length && <div className="proj-k">עדיין לא נבחרו נימוקים. בוחרים ביומן הקבוצה: ״לדיון בכיתה״.</div>}
          <div className="proj-pick" role="group" aria-label="מי מוצג">
            {live.snapshots.map((x, i) => (
              <button key={x.id} className={`chip-btn sm ${shown.includes(x.id) ? "sel" : ""}`} aria-pressed={shown.includes(x.id)}
                      onClick={() => setPicked(shown.includes(x.id) ? shown.filter((y) => y !== x.id) : [...shown, x.id].slice(-3))}>{"אבגדהוזחטיכל"[i]}</button>
            ))}
            <span className="muted sm">עד שלושה, זה לצד זה</span>
          </div>
          <div className={`proj-snaps n${shownSnaps.length}`}>
            {shownSnaps.map((x) => (
              <div key={x.id} className="proj-snap"><b>{"אבגדהוזחטיכל"[live.snapshots.indexOf(x)]}</b>
                {x.hypothesis && <div className="proj-hyp">ההשערה: {x.hypothesis}</div>}
                {!!x.readings?.length && <ul className="proj-reads">{x.readings.map((r, k) => <li key={k}>{r.name} · שנייה {r.t} · <bdi dir="ltr">{r.value === null ? "חסר" : `${fmt(r.value)} ${r.unit}`}</bdi></li>)}</ul>}
                <p>״{x.text}״</p>
                <button className="x" aria-label="הסרה מהדיון" onClick={() => onRemove(x.id)}>×</button></div>
            ))}
          </div>
        </div>
      ) : <>
      <div className="proj-join">
        <div className="proj-qr" aria-label="קוד QR להצטרפות" dangerouslySetInnerHTML={{ __html: svg }} />
        <div>
          <div className="proj-k">קוד השיעור</div>
          <div className="proj-code" dir="ltr">{L.code}</div>
          <div className="proj-url" dir="ltr">{joinUrl.replace(/^https?:\/\//, "")}</div>
          <div className="proj-k">תרגיל {L.exercise_id.split("-").pop()?.replace(/^0/, "")} · {countF(live.cards.length, "קבוצה", "קבוצות")} {live.cards.length === 1 ? "הצטרפה" : "הצטרפו"}</div>
        </div>
      </div>
      <div className="proj-steps" aria-label="כמה קבוצות בכל שלב">
        {byStep.map((x) => (
          <div key={x.label} className="proj-step">
            <div className="proj-bar"><div style={{ height: `${(x.n / max) * 100}%` }} /></div>
            <b>{x.n}</b><span>{x.label}</span>
          </div>
        ))}
      </div>
      </>}
      {live.pace_limit >= 0 && <div className="proj-paused">עוצרים אחרי שלב {live.steps[live.pace_limit]} לדיון</div>}
      {live.cards.length > 0 && live.cards.every((c) => c.paused || c.finished) && live.cards.some((c) => c.paused) && <div className="proj-paused">העבודה מושהית. המתינו להוראות.</div>}
    </div>
  );
}

/** Class page: one place for a class, with breadcrumbs and inner tabs (UI plan, item 20).
 *  The chosen class and period live in the address, so a link brings the teacher back to the same view. */
export function ClassNav({ name, view }: { name: string | null; view: "summary" | "students" }) {
  const q = name ? `?class=${encodeURIComponent(name)}` : "";
  return (
    <nav className="cn" aria-label="ניווט כיתה">
      <div className="cn-crumbs muted sm"><a href="/teacher/class">כיתות</a>{name && <> › <b>{name}</b></>} › {view === "summary" ? "סיכום כיתה" : "תלמידים"}</div>
      <div className="cn-tabs">
        <a className={view === "summary" ? "cur" : ""} href={`/teacher/class${q}`}>סיכום כיתה</a>
        <a className={view === "students" ? "cur" : ""} href={`/teacher/students${q}`}>תלמידים</a>
      </div>
    </nav>
  );
}

export function setQuery(key: string, value: string | null) {
  const u = new URL(location.href);
  if (value === null || value === "") u.searchParams.delete(key); else u.searchParams.set(key, value);
  history.replaceState(null, "", u.toString());
}
