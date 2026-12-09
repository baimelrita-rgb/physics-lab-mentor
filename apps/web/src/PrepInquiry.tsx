// Lesson prep for an inquiry exercise (docs/23, stage 8): what the students get in each phase, what changes
// during the run, and what the teacher sets for the lesson (run speed, scaffolds). Words come from the content.
import type { InquiryPreview, LessonSettings } from "./api";
import { scaffoldName } from "./FlowTeacher";

const SOURCE: Record<string, string> = { sim: "סימולציה של העמדה", recording: "הקלטה מהעמדה", live: "עמדה חיה" };

export function InquiryPreviewView({ p, showKey }: { p: InquiryPreview; showKey: boolean }) {
  return (
    <div className="pv-inq">
      <p className="sm"><b>המשימה לתלמידים:</b> {p.task}</p>
      <p className="muted sm">{p.station} · {SOURCE[p.source] ?? p.source} · סוג ניסוי: {p.subtitle}</p>
      <ol className="pv-phases">{p.phases.map((ph, i) => (
        <li key={i}><b>{ph.title}</b><span className="sm">{ph.prompt}</span></li>))}</ol>
      {p.events.length > 0 && <>
        <div className="t-h sm2">מה משתנה במהלך ההרצה <span className="muted sm">(למורה בלבד)</span></div>
        <ul className="sm">{p.events.map((e, i) => <li key={i}>{e.when}: {e.text}{e.teacher ? " · כפתור במסך המורה" : ""}</li>)}</ul>
      </>}
      {p.ready && <>
        <div className="t-h sm2">בדיקת מוכנות לפני השיעור</div>
        <ul className="pv-ready sm" aria-label="בדיקת מוכנות">{p.ready.map((r, i) => <li key={i} className={r.ok ? "ok" : "bad"}>{r.ok ? "✓" : "✗"} {r.text}</li>)}</ul>
      </>}
      <div className="t-h sm2">רמזים, לפי הסדר</div>
      <ol className="sm">{p.hints.map((h, i) => <li key={i}>{h}</li>)}</ol>
      <div className="t-h sm2">היכולות שנבדקות (0–2 כל אחת)</div>
      <p className="sm">{p.abilities.join(" · ")}</p>
      {showKey && <div className="pv-conclusion"><b>ההסבר הנכון:</b> {p.key.cause}{p.key.control ? ` · הבדיקה המכריעה: ${p.key.control}` : ""}
        {p.key.conclusion && <><br /><b>מסקנה:</b> {p.key.conclusion}</>}</div>}
    </div>
  );
}

export function InquirySettings({ p, s, set }: { p: InquiryPreview; s: LessonSettings; set: (x: Partial<LessonSettings>) => void }) {
  const byLevel = new Set(p.scaffolds_by_level[s.level ?? ""] ?? []);
  const on = (k: string) => (s.scaffolds && k in s.scaffolds ? s.scaffolds[k] : byLevel.has(k));
  return (
    <section className="panel t-section">
      <div className="t-h">הגדרות הניסוי</div>
      {p.source === "sim" && <>
        <div className="t-h sm2">מהירות ההרצה</div>
        <div className="chips">{[1, 2, 4].map((n) => (
          <button key={n} type="button" className={`chip-btn ${(s.run_speed ?? 1) === n ? "sel" : ""}`} aria-pressed={(s.run_speed ?? 1) === n}
                  onClick={() => set({ run_speed: n })}>{n === 1 ? "זמן אמת" : `פי ${n}`}</button>))}</div>
        <p className="muted sm">בזמן אמת התלמידים מחכים להתייצבות כמו בעמדה. הרצה מהירה מקצרת המתנות כשהשיעור קצר.</p>
      </>}
      {p.scaffold_keys.length > 0 && <>
        <div className="t-h sm2">עזרים לתלמידים</div>
        <p className="muted sm">מסומנים לפי הרמה שבחרתם. אפשר לשנות כאן לכל הכיתה, ובמהלך השיעור לכל קבוצה.</p>
        {p.scaffold_keys.map((k) => (
          <label key={k} className="prep-check">
            <input type="checkbox" checked={on(k)} onChange={(e) => set({ scaffolds: { ...(s.scaffolds ?? {}), [k]: e.target.checked } })} />
            {scaffoldName(k)}{byLevel.has(k) ? <span className="muted sm"> (ברירת המחדל ברמה הזו)</span> : null}
          </label>))}
      </>}
    </section>
  );
}
