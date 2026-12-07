import { useEffect, useRef, useState } from "react";
import { countF, countM } from "./texts";
import { InquiryPreviewView, InquirySettings } from "./PrepInquiry";
import { ApiError, teacherApi, type InquiryPreview, type LessonSettings, type Preview, type PrepStation, type TeacherExercise, type Level, type LessonModule } from "./api";
import { TeacherHeader } from "./Teacher";
import { EnvelopeCheck, ExerciseFlow, Scenario, StationSetup } from "./PrepVisual";

const STEPS = ["כיתה ועמדות", "תרגיל", "תצוגה מקדימה", "הגדרה ובטיחות", "מה פעיל בשיעור", "עזרה וציון"];
const today = () => new Date().toISOString().slice(0, 10);

export function LessonPrep() {
  const [step, setStep] = useState(0);
  const [stations, setStations] = useState<PrepStation[]>([]);
  const [exercises, setExercises] = useState<TeacherExercise[]>([]);
  const [preview, setPreview] = useState<Preview | InquiryPreview | null>(null);
  const [showKey, setShowKey] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [classes, setClasses] = useState<string[]>([]);
  const [levels, setLevels] = useState<Level[]>([]);
  // docs/20, B3: a class's level is its last lesson's; prep preselects it until the teacher picks one
  const [classLevel, setClassLevel] = useState<Record<string, string>>({});
  const levelPicked = useRef(false);
  const [mods, setMods] = useState<LessonModule[]>([]);
  const [s, setS] = useState<LessonSettings>({
    exercise_id: "", class_name: "", date: today(), stations: 4,
    hint_quota: 3, allow_ask: true, deduction: "none", planned: false, setup_ack: false, safety_briefing: true,
    station_check: false, simple_view: false,       // round 3: lessons run on recordings; the check is for a running station
  });
  const set = (p: Partial<LessonSettings>) => setS((x) => ({ ...x, ...p }));

  useEffect(() => {
    teacherApi.prepStations().then(setStations);
    teacherApi.exercises().then(setExercises);
    // docs/19: the class level picks the card versions, the mentor's wording and the simple display default.
    teacherApi.levels().then((r) => { setLevels(r.levels); setS((x) => (x.level ? x : { ...x, level: r.default })); }).catch(() => {});
    // Classes with a roster or a past lesson, plus classes that so far have only planned lessons.
    Promise.all([teacherApi.classes().catch(() => []), teacherApi.lessons().catch(() => [])]).then(([c, ls]) => {
      setClasses([...new Set([...c.map((x) => x.name), ...ls.map((l) => l.class_name).filter(Boolean)])]);
      setClassLevel(Object.fromEntries(c.filter((x) => x.level).map((x) => [x.name, x.level!])));
      // Round 2, 4.2: the class of the last lesson is chosen in advance (and shown with ✓).
      const last = [...ls].reverse().find((l) => l.class_name)?.class_name;
      if (last) setS((x) => (x.class_name ? x : { ...x, class_name: last }));
    });
  }, []);
  useEffect(() => {
    if (s.exercise_id) teacherApi.preview(s.exercise_id).then(setPreview);
  }, [s.exercise_id]);
  useEffect(() => {
    const lv = levels.find((l) => l.id === classLevel[s.class_name.trim()]);
    if (lv && !levelPicked.current) set({ level: lv.id, simple_view: !!lv.simple_default });
  }, [s.class_name, classLevel, levels]);
  // docs/21 section 15: the modules, with their defaults for this exercise (its source) and the class level
  useEffect(() => {
    if (s.exercise_id) teacherApi.modules(s.exercise_id, s.level ?? "").then((r) => setMods(r.modules)).catch(() => {});
  }, [s.exercise_id, s.level]);
  const modOn = (m: LessonModule) => m.locked || (s.modules?.[m.id] ?? m.default);
  const allMods = () => Object.fromEntries(mods.map((m) => [m.id, modOn(m)]));
  const askOn = mods.length ? modOn(mods.find((m) => m.id === "free_question") ?? { default: true } as LessonModule) : s.allow_ask;

  const inq = preview?.kind === "inquiry" ? preview : null;       // docs/23, stage 8: an inquiry exercise
  const canNext = [
    s.stations >= 1,
    !!s.exercise_id,
    !!preview,
    s.setup_ack,
    mods.length > 0,
    true,
  ][step];

  const finish = async (planned: boolean) => {
    try {
      const l = await teacherApi.createLesson({ ...s, planned, modules: allMods() });
      location.href = planned ? "/teacher" : `/teacher/${l.lesson.id}`;
    } catch (e) { setErr(e instanceof ApiError ? e.message : "שגיאה"); }
  };

  return (
    <div className="t-page">
      <TeacherHeader tab="prep" />
      <nav className="stepper" aria-label="שלבי ההכנה">
        {STEPS.map((t, i) => (
          <button key={t} className={`step ${i === step ? "cur" : i < step ? "done" : ""}`}
            disabled={i > step} onClick={() => setStep(i)}>
            <span className="step-n">{i < step ? "✓" : i + 1}</span>{t}
          </button>
        ))}
      </nav>
      <div className="t-wrap prep">
        {step === 0 && (
          <section className="panel t-section">
            <div className="t-h">כיתה ועמדות</div>
            <div className="prep-row">
              <div className="field-label">כיתה
                {classes.length > 0 && (
                  <div className="chips">
                    {classes.map((c) => (
                      <button key={c} type="button" className={`chip-btn sm ${s.class_name === c ? "sel" : ""}`} aria-pressed={s.class_name === c} onClick={() => set({ class_name: c })}>{s.class_name === c ? "✓ " : ""}{c}</button>
                    ))}
                  </div>
                )}
                <input className="join-input" value={s.class_name} placeholder={classes.length ? "או כיתה חדשה" : "למשל י׳2"} list="prep-classes"
                  onChange={(e) => set({ class_name: e.target.value })} />
                <datalist id="prep-classes">{classes.map((c) => <option key={c} value={c} />)}</datalist>
                {s.class_name.trim() && !classes.includes(s.class_name.trim()) && classes.some((c) => c.replace(/\s/g, "") === s.class_name.replace(/\s/g, "")) && (
                  <span className="note warn sm">כיתה בשם דומה כבר קיימת: {classes.find((c) => c.replace(/\s/g, "") === s.class_name.replace(/\s/g, ""))}</span>
                )}
              </div>
              <label className="field-label">מועד<input className="join-input" type="date" dir="ltr" value={s.date}
                onChange={(e) => set({ date: e.target.value })} /></label>
              <label className="field-label">מספר קבוצות<input className="join-input" type="number" min={1} max={40} dir="ltr"
                value={s.stations} onChange={(e) => set({ stations: Math.max(1, Math.min(40, Number(e.target.value) || 1)) })} /></label>
            </div>
            <div className="t-h sm2">עמדה</div>
            <div className="picker-list">
              {stations.map((st) => (
                <div key={st.id} className={`picker-item ${st.usable ? "" : "off"}`}>
                  <div>
                    <b>{st.name}</b>
                    {st.components.length > 0 && <div className="muted sm">{st.components.join(" · ")}</div>}
                    {st.reason && <div className="muted sm">{st.reason}</div>}
                  </div>
                  <span className={`chip ${st.usable ? "okc" : "draft"}`}>{st.status}</span>
                </div>
              ))}
            </div>
            <p className="muted sm">כל הקבוצות עובדות על אותה הקלטה, כל אחת במסך משלה. הקבוצות מצטרפות עם קוד השיעור.</p>
          </section>
        )}

        {step === 1 && (
          <section className="panel t-section">
            <div className="t-h">רמת הכיתה</div>
            <div className="chips" role="group" aria-label="רמת הכיתה">
              {levels.map((l) => (
                <button key={l.id} type="button" className={`chip-btn ${s.level === l.id ? "sel" : ""}`} aria-pressed={s.level === l.id}
                  onClick={() => { levelPicked.current = true; set({ level: l.id, simple_view: !!l.simple_default }); }}>{l.label}</button>
              ))}
            </div>
            {classLevel[s.class_name.trim()] && <p className="sm">בשיעור הקודם של {s.class_name.trim()} הרמה הייתה{" "}
              <b>{levels.find((l) => l.id === classLevel[s.class_name.trim()])?.label}</b>{classLevel[s.class_name.trim()] === s.level ? ", והיא נבחרה מראש." : "."}</p>}
            <p className="muted sm">הרמה קובעת איזה נוסח של כרטיסי הרקע הקבוצות רואות, איך המנטור מנסח, והאם הנוסחאות מוצגות בכרטיס או מאחורי i.
              {levels.find((l) => l.id === s.level)?.simple_default ? " ברמה הזו התצוגה הפשוטה מופעלת מראש (אפשר לכבות בשלב ההגדרה)." : ""}</p>
            <div className="t-h">תרגיל</div>
            <div className="picker-list">
              {exercises.map((e) => (
                <button key={e.id} className={`picker-item ${s.exercise_id === e.id ? "sel" : ""}`} disabled={!e.available}
                  onClick={() => set({ exercise_id: e.id })} aria-pressed={s.exercise_id === e.id}>
                  <span className="ex-main"><b>{e.number} · {e.title}</b><span>{e.subtitle}</span>
                    {e.meta_minutes ? <span className="muted sm">כ־{e.meta_minutes} דקות · {e.meta_grades}{e.meta_prior ? ` · ידע קודם: ${e.meta_prior}` : ""}</span> : null}
                    {e.kind === "inquiry" && <span className="muted sm">ניסוי חקר · {e.station_title} · {e.source === "sim" ? "סימולציה" : e.source === "recording" ? "הקלטה" : "עמדה חיה"}{e.generated ? " · נוצר במחולל" : ""}</span>}
                    {e.goal && <span className="muted sm">מטרה: {e.goal}</span>}
                    {s.level && e.levels_ok && !e.levels_ok.includes(s.level) && <span className="note warn sm">חלק מהרקע של התרגיל הזה לא נלמד עדיין ברמה שבחרתם. הכרטיסים יוצגו, אבל כדאי להקדיש להם זמן.</span>}</span>
                  <span className={`chip ${e.status === "approved" ? "okc" : "draft"}`}>
                    {!e.available ? "אין הקלטה" : e.status === "approved" ? "תוכן מאושר" : "תוכן טיוטה"}</span>
                </button>
              ))}
            </div>
          </section>
        )}

        {step === 2 && inq && (
          <section className="panel t-section">
            <div className="pv-head">
              <div><div className="t-h">{inq.title}</div><div className="muted">{inq.subtitle}</div></div>
              <span className={`chip ${inq.status === "approved" ? "okc" : "draft"}`}>{inq.status === "approved" ? "תוכן מאושר" : "תוכן טיוטה"}</span>
              <label className="pv-keytoggle"><input type="checkbox" checked={showKey} onChange={(e) => setShowKey(e.target.checked)} /> הצגת המפתח (למורה בלבד)</label>
            </div>
            <InquiryPreviewView p={inq} showKey={showKey} />
            <a className="secondary auto link-btn" href={`/api/teacher/prep/${inq.id}/sheet${s.level ? `?level=${s.level}` : ""}`} target="_blank" rel="noopener">דף הכנה למורה (להדפסה)</a>
          </section>
        )}
        {step === 3 && inq && (
          <>
            <InquirySettings p={inq} s={s} set={set} />
            <section className="panel t-section">
              <label className="prep-check">
                <input type="checkbox" checked={s.setup_ack} onChange={(e) => set({ setup_ack: e.target.checked })} />
                עברתי על ההגדרה והבטיחות
              </label>
              <p className="muted sm">תדריך הבטיחות, בדיקת העמדה והתצוגה הפשוטה נמצאים בשלב הבא, ״מה פעיל בשיעור״.</p>
            </section>
          </>
        )}
        {step === 2 && preview && preview.kind !== "inquiry" && (
          <section className="panel t-section">
            <div className="pv-head">
              <div>
                <div className="t-h">{preview.number} · {preview.title}</div>
                <div className="muted">{preview.student.goal}</div>
              </div>
              <span className={`chip ${preview.status === "approved" ? "okc" : "draft"}`}>{preview.status === "approved" ? "תוכן מאושר" : "תוכן טיוטה"}</span>
              <label className="pv-keytoggle"><input type="checkbox" checked={showKey} onChange={(e) => setShowKey(e.target.checked)} /> הצגת המפתח (למורה בלבד)</label>
            </div>
            <p className="muted sm">אצל התלמיד הכותרת היא רק „{preview.number}“, בלי שם, כדי לא לחשוף את התשובה. לחצו על שלב כדי לראות מה התלמיד מקבל בו.</p>
            <ExerciseFlow p={preview} showKey={showKey} />
            {showKey && <div className="pv-conclusion"><b>מסקנה:</b> {preview.key.conclusion}</div>}
          </section>
        )}

        {step === 3 && preview && preview.kind !== "inquiry" && (
          <>
            <section className="panel t-section print-sheet">
              <div className="print-only print-head">דף הגדרה לעמדה · תרגיל {preview.number} · {s.date}{s.class_name ? ` · כיתה ${s.class_name}` : ""} · {s.stations} עמדות</div>
              <div className="t-head-row">
                <div className="t-h">הגדרת העמדה הפיזית</div>
                <button className="secondary auto no-print" onClick={() => window.print()}>הדפסה ללבורנט</button>
              </div>
              <p className="muted sm">{preview.setup.note} ערך עם סימן ? הוא הצעה שצריך לאמת בעמדה.</p>
              <a className="secondary auto link-btn" href={`/api/teacher/prep/${preview.id}/sheet${s.level ? `?level=${s.level}` : ""}`} target="_blank" rel="noopener">דף הכנה למורה (להדפסה)</a>
              <StationSetup p={preview} />
              <div className="print-only print-sign">הוכן בידי: ____________ · נבדק בעמדה: ____________ · שעה: ________</div>
            </section>
            <section className="panel t-section">
              <div className="t-h">מה משתנה במהלך ההרצה <span className="muted sm">(למורה בלבד)</span></div>
              <Scenario p={preview} />
            </section>
            <section className="panel t-section">
              <div className="t-h">בדיקת מעטפת הבטיחות על ההקלטה</div>
              <EnvelopeCheck p={preview} />
              <label className="prep-check">
                <input type="checkbox" checked={s.setup_ack} onChange={(e) => set({ setup_ack: e.target.checked })} />
                עברתי על ההגדרה והבטיחות
              </label>
              <p className="muted sm">תדריך הבטיחות, בדיקת העמדה והתצוגה הפשוטה נמצאים בשלב הבא, ״מה פעיל בשיעור״.</p>
            </section>
          </>
        )}

        {step === 4 && (
          <section className="panel t-section">
            <div className="t-h">מה פעיל בשיעור</div>
            <p className="muted sm">ברירות המחדל נקבעות לפי התרגיל ({inq ? (inq.source === "sim" ? "סימולציה" : inq.source === "recording" ? "הקלטה" : "עמדה חיה") : "הקלטה"}) ולפי רמת הכיתה. אפשר לשנות לשיעור הזה בלבד.</p>
            {[...new Set(mods.map((m) => m.group))].map((g) => (
              <fieldset key={g} className="prep-mods">
                <legend>{mods.find((m) => m.group === g)?.group_title}</legend>
                {mods.filter((m) => m.group === g).map((m) => (
                  <label key={m.id} className={`prep-check prep-mod ${m.locked ? "locked" : ""}`}>
                    <input type="checkbox" checked={modOn(m)} disabled={m.locked}
                      onChange={(e) => set({ modules: { ...(s.modules ?? {}), [m.id]: e.target.checked } })} />
                    <span><span className="prep-mod-head"><b>{m.title}</b>{m.locked ? <span className="chip okc">תמיד פעיל</span> : modOn(m) !== m.default ? <span className="chip draft">שונה מברירת המחדל</span> : null}</span>
                      <span className="muted sm">{m.what}</span></span>
                  </label>
                ))}
              </fieldset>
            ))}
          </section>
        )}

        {step === 5 && (
          <section className="panel t-section">
            <div className="t-h">עזרה וציון</div>
            <div className="t-h sm2">מכסת רמזים</div>
            <div className="chips">
              {[0, 1, 2, 3].map((n) => (
                <button key={n} className={`chip-btn ${s.hint_quota === n ? "sel" : ""}`} onClick={() => set({ hint_quota: n })}>
                  {n === 0 ? "בלי רמזים" : n}{n === 3 ? " (ברירת מחדל)" : ""}</button>
              ))}
            </div>
            <p className="muted sm">אפשר לשלוח רמז ממסך המורה גם אחרי שהמכסה של הקבוצה נגמרה.</p>
            <div className="t-h sm2">ניכוי</div>
            <div className="chips">
              <button className={`chip-btn ${s.deduction === "none" ? "sel" : ""}`} onClick={() => set({ deduction: "none" })}>ללא ניכוי</button>
              <button className={`chip-btn ${s.deduction === "per_hint" ? "sel" : ""}`} onClick={() => set({ deduction: "per_hint" })}>נקודה לכל רמז שהתלמיד ביקש</button>
            </div>
            <div className="prep-summary">
              <b>סיכום:</b> {s.class_name || "כיתה לא צוינה"} · {levels.find((l) => l.id === s.level)?.label ?? "רמה לא נקבעה"} · {s.date} · {countF(s.stations, "קבוצה", "קבוצות")} ·{" "}
              {exercises.find((e) => e.id === s.exercise_id)?.number} · {countM(s.hint_quota, "רמז", "רמזים")} ·{" "}
              {askOn ? "עם שאלה פתוחה" : "רמז בלבד"} · {s.deduction === "none" ? "ללא ניכוי" : "ניכוי לכל רמז"}
            </div>
            <div className="prep-finish">
              <button className="primary" onClick={() => finish(false)}>פתיחת השיעור עכשיו</button>
              <button className="secondary auto" onClick={() => finish(true)}>שמירה לשיעור מתוכנן</button>
            </div>
            {err && <div className="note warn">{err}</div>}
          </section>
        )}

        {step < 5 && (
          <div className="prep-nav">
            {step > 0 && <button className="secondary auto" onClick={() => setStep(step - 1)}>הקודם</button>}
            <button className="primary" disabled={!canNext} onClick={() => setStep(step + 1)}>הבא</button>
            {!canNext && <span className="muted sm" role="status">{["בחרו כמה קבוצות", "בחרו תרגיל כדי להמשיך", "טוען את התצוגה המקדימה…", "סמנו ״עברתי על ההגדרה והבטיחות״ כדי להמשיך", "טוען…", ""][step]}</span>}
          </div>
        )}
      </div>
    </div>
  );
}
