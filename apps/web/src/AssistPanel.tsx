/* Item 3 (docs/15): the assessment assistant on the teacher's screens.
 * Opens on request only: the teacher decides when to read it. Every report says who wrote it
 * (Claude, or the automatic draft from the rubric), and it never changes a grade by itself. */
import { useState } from "react";
import { ApiError, type AssistReport, type GroupAssessment, type StudentReport } from "./api";

function copy(text: string) {
  try { void navigator.clipboard?.writeText(text); } catch { /* clipboard blocked: the text stays on screen */ }
}

function Line({ k, text }: { k: string; text: string }) {
  const [done, setDone] = useState(false);
  return (
    <div className="ap-line">
      <div className="ap-k">{k}</div>
      <p>{text}</p>
      <button type="button" className="secondary auto sm-btn" onClick={() => { copy(text); setDone(true); }}>{done ? "הועתק ✓" : "העתקה"}</button>
    </div>
  );
}

function List({ k, items }: { k: string; items: string[] }) {
  if (!items.length) return null;
  return <div className="ap-line"><div className="ap-k">{k}</div><ul>{items.map((x) => <li key={x}>{x}</li>)}</ul></div>;
}

function Shell<T>({ title, load, children }: { title: string; load: () => Promise<AssistReport<T>>; children: (r: T) => JSX.Element }) {
  const [res, setRes] = useState<AssistReport<T> | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const run = async () => {
    setBusy(true); setErr(null);
    try { setRes(await load()); } catch (e) { setErr(e instanceof ApiError ? e.message : "שגיאת תקשורת"); }
    setBusy(false);
  };
  return (
    <section className="ap box" aria-label={title}>
      <div className="ap-top">
        <b>{title}</b>
        {res && <span className={`s2-src ${res.source}`}>{res.source_label}</span>}
        <button type="button" className="secondary auto sm-btn" disabled={busy} onClick={run}>{busy ? "כותב…" : res ? "כתיבה מחדש" : "הצגת הערכה"}</button>
      </div>
      {!res && !busy && <p className="muted sm">הצעה בלבד: העוזר קורא את העבודה ואת המחוון, ואתם מחליטים על הציון. שמות התלמידים לא נשלחים.</p>}
      {busy && <p className="muted sm" role="status">העוזר כותב…</p>}
      {err && <p className="ap-err sm" role="alert">{err}</p>}
      {res && children(res.report)}
    </section>
  );
}

export function GroupAssist({ load }: { load: () => Promise<AssistReport<GroupAssessment>> }) {
  return (
    <Shell title="עוזר הערכה" load={load}>
      {(r) => (
        <>
          <p>{r.summary}</p>
          <List k="חוזקות" items={r.strengths} />
          <List k="מה חסר" items={r.gaps} />
          {r.aspect_notes.some((n) => !n.agree_with_rubric) && (
            <div className="ap-line"><div className="ap-k">כדאי לבדוק</div>
              <ul>{r.aspect_notes.filter((n) => !n.agree_with_rubric).map((n) => (
                <li key={n.aspect}><b>{n.aspect}</b>: העוזר מציע {n.suggested_score}. {n.note}</li>))}</ul></div>
          )}
          <Line k="הערה לציון" text={r.comment_for_grade} />
          <Line k="להורה או ליועצת" text={r.parent_explanation} />
          <Line k="שאלה לקבוצה" text={r.question_to_ask} />
        </>
      )}
    </Shell>
  );
}

export function StudentAssist({ load }: { load: () => Promise<AssistReport<StudentReport>> }) {
  return (
    <Shell title="עוזר הערכה · לאורך זמן" load={load}>
      {(r) => (
        <>
          <p>{r.summary} {r.trend}</p>
          <List k="חוזקות" items={r.strengths} />
          <List k="במה להתמקד" items={r.focus} />
          <Line k="הצעד הבא" text={r.next_step} />
          <Line k="להורה" text={r.parent_explanation} />
        </>
      )}
    </Shell>
  );
}
