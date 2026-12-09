// The teacher and an inquiry group (docs/22, teacher screens; docs/23, stage 8): the live card, the drawer with
// the timeline (three streams, early marks and corrections), the teacher's actions, and abilities as a rubric.
// Everything comes from the flow's teacher view; nothing here names a station, a channel or an exercise.
import { useEffect, useState } from "react";
import { GroupAssist } from "./AssistPanel";
import { ApiError, teacherApi, type FlowCard as FlowCardT, type FlowDetail, type Live, type RosterStudent } from "./api";

const mmss = (s: number) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
const VERDICT: Record<string, string> = { matches: "התחזית אומתה", not_yet: "התחזית טרם אומתה", invalid: "בדיקה לא תקפה" };
const SCAFFOLD: Record<string, string> = {
  window_hint: "הצעת חלון יציב", hypothesis_bank: "בנק רעיונות להסברים", starters: "פתיחי משפט", prefill_range: "טווח קבלה ממולא",
};
export const scaffoldName = (k: string) => SCAFFOLD[k] ?? k;
const MARK: Record<string, string> = { early: "ניסיון מוקדם", correction: "תיקון" };

function useAct(onDone: () => void) {
  const [err, setErr] = useState<string | null>(null);
  const run = async (p: Promise<unknown>) => {
    try { await p; setErr(null); onDone(); return true; } catch (e) { setErr(e instanceof ApiError ? e.message : "שגיאה"); return false; }
  };
  return { err, run };
}

/** One inquiry group on the live screen. The buttons stay in place; what waits for the teacher is written out. */
export function FlowCard({ c, closed, onOpen, refresh }: { c: FlowCardT; closed?: boolean; onOpen: () => void; refresh: () => void }) {
  const [mode, setMode] = useState<"hint" | "message" | null>(null);
  const [own, setOwn] = useState("");
  const { err, run } = useAct(refresh);
  const border = c.urgency <= -2 ? "#A12B2B" : c.urgency === -1 || c.urgency === 0 ? "#1E4FA8" : c.urgency === 1 ? "#E39A4E" : "#D8DEE5";
  const live = !closed && !c.finished;
  return (
    <article className="t-card" style={{ borderColor: border, borderWidth: c.urgency < 2 ? 2 : 1 }} aria-label={`קבוצה ${c.label}`}>
      <div className="t-card-top"><b>{c.label}</b>
        <span className="muted sm">{c.paused ? "עצורה בידי המורה" : c.ended === "done" ? "הושלם" : c.ended === "open" ? "הסתיים עם מידע חסר" : `שלב ${c.phase_n} מתוך ${c.phases_total} · ${c.phase_label}`}</span></div>
      {!!c.member_names?.length && <div className="t-members sm">{c.member_names.join(" · ")}</div>}
      <div className="t-flow-dots" aria-hidden="true">{Array.from({ length: c.phases_total }, (_, i) => (
        <i key={i} className={i < c.phase_n - 1 || c.finished ? "done" : i === c.phase_n - 1 ? "now" : ""} />))}</div>
      <div className="t-card-stage"><span className="t-stage">{c.phase_label}</span>{live && <span className="muted sm">{mmss(c.seconds_in_state)} בשלב</span>}</div>
      <div className="sm">הסבר מוביל: <b>{c.hypothesis_label ?? "—"}</b>{c.verdict && <> · {VERDICT[c.verdict]}</>}</div>
      {(c.misconceptions?.length ?? 0) > 0 && <div className="st-mis">{c.misconceptions!.map((m) => <span key={m.id} className="st-mchip" title="תפיסה שגויה (למורה בלבד)">{m.label}</span>)}</div>}
      <div className="t-card-top sm muted">
        <span>רמזים: {c.hints_used} מתוך {c.quota}{c.early_marks > 0 && <> · <span className="t-info-tag" title="מדידות או הצעות בדיקה שנדחו ותוקנו אחר כך">ניסיונות מוקדמים {c.early_marks}</span></>}</span>
        {c.flag && <span className="t-flag t-flag-flow">{c.flag}</span>}
      </div>
      {c.unmapped.length > 0 && <div className="sm t-unmapped" title="הסברים שהמערכת לא זיהתה. הם לא נספרים בציון, ושווה לקרוא אותם">
        🔎 הסבר שלא זוהה: ״{c.unmapped[0]}״{c.unmapped.length > 1 ? ` ועוד ${c.unmapped.length - 1}` : ""}</div>}
      {c.gates.length > 0 && live && (
        <div className="t-gate">{c.gates.map((g) => (
          <button key={g} className="primary" onClick={() => run(teacherApi.flowAct(c.id, "approve", { gate: g }))}>אישור: {g}</button>))}</div>
      )}
      <div className="t-card-actions">
        <button onClick={onOpen}>פתח יומן</button>
        {live && c.can_hint && <button onClick={() => setMode(mode === "hint" ? null : "hint")} aria-expanded={mode === "hint"}>שליחת רמז</button>}
        {live && <button onClick={() => setMode(mode === "message" ? null : "message")} aria-expanded={mode === "message"}>הודעה</button>}
        {live && (c.paused
          ? <button className="primary" onClick={() => run(teacherApi.flowAct(c.id, "resume"))}>המשך</button>
          : <button onClick={() => run(teacherApi.flowAct(c.id, "pause"))} title="הריצה נעצרת והטאבלט מבקש מהקבוצה להסביר למורה">עצרו והסבירו</button>)}
      </div>
      {mode && (
        <div className="t-hint-panel">
          {mode === "hint" && (c.next_hint
            ? <div className="sm"><span className="muted">רמז {c.hints_used + 1} מתוך {c.hints_total}:</span> {c.next_hint}</div>
            : <div className="sm muted">הקבוצה קיבלה את כל הרמזים. אפשר לכתוב רמז משלכם.</div>)}
          <textarea rows={2} maxLength={300} value={own} onChange={(e) => setOwn(e.target.value)}
                    placeholder={mode === "hint" ? "או כתבו רמז במילים שלכם (לא חובה)" : "הודעה לקבוצה. היא מופיעה בטאבלט ולא נספרת כרמז."} />
          <div className="t-hint-actions">
            <button className="primary" disabled={!own.trim() && !(mode === "hint" && c.next_hint)}
                    onClick={async () => { if (await run(teacherApi.flowAct(c.id, mode, { text: own.trim() }))) { setOwn(""); setMode(null); } }}>
              שליחה: {c.label}</button>
            <button onClick={() => { setMode(null); setOwn(""); }}>ביטול</button>
          </div>
        </div>
      )}
      {err && <div className="note warn sm">{err}</div>}
    </article>
  );
}

/** The class rubric of an inquiry lesson: the archetype's abilities, 0–2 each, suggested from the records. */
export function FlowAbilitiesTable({ live, onOpen }: { live: Live; onOpen: (id: string) => void }) {
  const flows = live.cards.filter((c) => c.kind === "flow") as unknown as FlowCardT[];
  if (!flows.length) return <div className="muted">עדיין אין קבוצות.</div>;
  return (
    <table className="t-rubric">
      <thead><tr><th>קבוצה</th><th>שלב</th><th>ציון יכולות</th><th /></tr></thead>
      <tbody>{flows.map((c) => (
        <tr key={c.id}>
          <td className="b">{c.label}</td>
          <td>{c.ended === "done" ? "הושלם" : c.ended === "open" ? "מידע חסר" : c.phase_label}</td>
          <td className="b">{c.abilities_total == null ? "—" : `${c.abilities_total}/${c.abilities_out_of}`}{c.confirmed ? " ✓" : " · הצעה"}{c.locked ? " 🔒" : ""}</td>
          <td><button className="t-cell" onClick={() => onOpen(c.id)}>פירוט ואישור</button></td>
        </tr>))}
      </tbody>
    </table>
  );
}

/** The drawer: what waits, the actions, the abilities as a rubric, and the timeline in three streams. */
export function FlowDrawer({ fid, onClose, refresh, sub, onSnapshot, className, groups = [] }: { fid: string; onClose: () => void; refresh: () => void; sub?: boolean;
  onSnapshot?: (text: string) => void; className?: string; groups?: { id: string; label: string }[] }) {
  const [snapped, setSnapped] = useState<string[]>([]);
  const [d, setD] = useState<FlowDetail | null>(null);
  const [stream, setStream] = useState<string>("all");
  const [missing, setMissing] = useState("");
  const [scores, setScores] = useState<Record<string, number> | null>(null);
  const [note, setNote] = useState("");
  const [mirror, setMirror] = useState(false);
  const load = () => teacherApi.flow(fid).then(setD).catch(() => {});
  useEffect(() => { load(); const h = setInterval(load, 1500); return () => clearInterval(h); }, [fid]);   // eslint-disable-line react-hooks/exhaustive-deps
  const { err, run } = useAct(() => { load(); refresh(); });
  if (!d) return null;
  const r = d.rubric;
  const cur = scores ?? Object.fromEntries(r.items.map((a) => [a.id, a.confirmed ?? a.score ?? 0]));
  const live = !d.finished;
  const tl = d.timeline.filter((x) => stream === "all" || x.stream === stream || (stream === "marks" && x.mark));
  return (
    <div className="t-drawer-bg" onClick={onClose}>
      <aside className="t-drawer" onClick={(e) => e.stopPropagation()} aria-label={`יומן ${d.label}`}>
        <div className="t-card-top"><div className="t-h">{d.label} · {d.phase_label}</div><button className="x big" onClick={onClose} aria-label="סגור">×</button></div>
        <div className="muted sm">{d.title} · שנייה {Math.floor(d.now)} בהרצה{d.paused ? " · עצורה בידי המורה" : ""}</div>
        <button className="secondary auto sm-btn t-mirror-btn" onClick={() => setMirror(true)}>👁 מה הקבוצה רואה עכשיו</button>
        {mirror && (
          <div className="t-mirror-bg" onClick={(e) => { e.stopPropagation(); setMirror(false); }}>
            <div className="t-mirror" role="dialog" aria-label={`המסך של ${d.label}`} onClick={(e) => e.stopPropagation()}>
              <div className="t-card-top"><div className="t-h">המסך של {d.label} · צפייה בלבד</div>
                <button className="x big" onClick={() => setMirror(false)} aria-label="סגירת המראה">×</button></div>
              <iframe title={`המסך של ${d.label}`} src={`/teacher/mirror/${fid}`} />
            </div>
          </div>
        )}
        <details className="box t-key"><summary className="muted sm">התשובה המצופה (למורה בלבד) · לחצו להצגה</summary>
          <div>{d.key_label}{d.key.conclusion && d.key.conclusion !== "-" ? `. ${d.key.conclusion}` : ""}</div></details>

        {onSnapshot && (d.discussion?.length ?? 0) > 0 && (
          <div className="t-disc">
            <div className="t-h sm2">לדיון בכיתה</div>
            <p className="muted sm">מוצג במצב מקרן בלי שם הקבוצה, עם המדידות האחרונות שלה.</p>
            {d.discussion!.map((x) => (
              <div key={x.kind} className="t-disc-row">
                <div className="sm"><b>{x.title}:</b> {x.text}</div>
                <button className="secondary auto sm-btn" disabled={snapped.includes(x.text)}
                  onClick={() => { onSnapshot(x.text); setSnapped([...snapped, x.text]); }}>{snapped.includes(x.text) ? "נשלח למקרן ✓" : "לדיון בכיתה"}</button>
              </div>))}
          </div>
        )}

        {live && <>
          {d.station && d.station.state !== "approved" && !sub && <StationBox fid={fid} st={d.station} run={run} />}
          <div className="t-h sm2">פעולות</div>
          <div className="t-card-actions">
            {d.paused ? <button className="primary" onClick={() => run(teacherApi.flowAct(fid, "resume"))}>המשך את הניסוי</button>
              : <button onClick={() => run(teacherApi.flowAct(fid, "pause"))}>עצרו והסבירו</button>}
            {d.gates.map((g) => <button key={g} className="primary" onClick={() => run(teacherApi.flowAct(fid, "approve", { gate: g }))}>אישור: {g}</button>)}
            {d.teacher_events.map((e) => <button key={e.id} onClick={() => run(teacherApi.flowTrigger(fid, e.id))} title="אירוע שהמורה מפעיל/ה בעמדה">הפעלה: {e.log || e.id}</button>)}
          </div>
          {d.scaffold_keys.length > 0 && (
            <fieldset className="t-scaf"><legend className="sm">עזרים לקבוצה (לפי הרמה, ואפשר לשנות)</legend>
              {d.scaffold_keys.map((k) => (
                <label key={k} className="sm"><input type="checkbox" checked={!!d.scaffolds[k]}
                  onChange={(e) => run(teacherApi.flowAct(fid, "scaffolds", { scaffolds: { ...d.scaffolds, [k]: e.target.checked } }))} /> {scaffoldName(k)}</label>))}
            </fieldset>
          )}
          {d.scenarios.length > 0 && (
            <details className="sm t-scen" open={d.verdict === "not_yet" || d.verdict === "invalid"}>
              <summary>תרחיש בדיקה נוסף{d.verdict === "not_yet" || d.verdict === "invalid" ? " · הבדיקה האחרונה לא אישרה את התחזית" : ""}</summary>
              <p className="muted sm">הקבוצה חוזרת לתכנן בדיקה בתנאים החדשים. מה שמדדה עד עכשיו נשמר.</p>
              {d.scenarios.map((s) => (
                <div key={s.id} className="t-scen-row">
                  <button className="t-scen-go" disabled={!s.can} title={s.why || undefined} onClick={() => run(teacherApi.flowAct(fid, "scenario", { scenario: s.id }))}>פתיחה: {s.title}</button>
                  {s.note && <div className="muted sm">{s.note}</div>}
                  {s.why && <div className="muted sm">{s.why}</div>}
                </div>))}
            </details>
          )}
          <details className="sm"><summary>לסיים את התרגיל עם מידע חסר</summary>
            <div className="s2-pair">
              <input className="wb-ask-in" value={missing} maxLength={300} onChange={(e) => setMissing(e.target.value)} placeholder="מה חסר כדי להכריע?" aria-label="מה חסר" />
              <button disabled={!missing.trim()} onClick={() => run(teacherApi.flowAct(fid, "end_open", { text: missing }))}>סיום</button>
            </div>
          </details>
        </>}
        <GroupSection d={d} run={run} className={className} groups={groups} sub={sub} />
        {d.open_missing && <div className="note sm">הסתיים עם מידע חסר: {d.open_missing}</div>}
        {d.unmapped.length > 0 && <div className="note sm">🔎 הסברים שלא זוהו (לא נספרים בציון): {d.unmapped.map((u) => `״${u}״`).join(" · ")}</div>}

        <div className="t-h sm2">יכולות · {r.total == null ? "—" : `${Object.values(cur).reduce((a, b) => a + b, 0)}/${r.out_of}`}{r.confirmed ? " · אושר ✓" : " · הצעה לאישורך"}{r.locked ? " 🔒" : ""}</div>
        <table className="t-abil">
          <tbody>{r.items.map((a) => (
            <tr key={a.id}>
              <th scope="row">{a.title}<div className="muted sm">{a.why}</div></th>
              <td>{[0, 1, 2].map((v) => (
                <button key={v} className={`t-sc ${cur[a.id] === v ? "sel" : ""}`} disabled={sub || r.locked} title={a.levels[v] || ""}
                        aria-pressed={cur[a.id] === v} aria-label={`${a.title}: ${v}. ${a.levels[v] || ""}`}
                        onClick={() => setScores({ ...cur, [a.id]: v })}>{v}</button>))}
                {a.score != null && a.score !== cur[a.id] && <div className="muted sm">הוצע: {a.score}</div>}</td>
            </tr>))}
          </tbody>
        </table>
        {!sub && !r.locked && <>
          <textarea className="t-note" rows={2} maxLength={300} value={note || r.note} onChange={(e) => setNote(e.target.value)} placeholder="הערה לקבוצה (לא חובה)" aria-label="הערת מורה" />
          <div className="t-hint-actions">
            <button className="primary" onClick={async () => { if (await run(teacherApi.flowAct(fid, "abilities", { scores: cur, text: note || r.note }))) setScores(null); }}>אישור הציון</button>
            {r.confirmed && <button className="secondary auto" onClick={() => run(teacherApi.flowAct(fid, "lock", { locked: true }))}>נעילת הציון</button>}
          </div>
        </>}
        {!sub && r.locked && <button className="secondary auto" onClick={() => run(teacherApi.flowAct(fid, "lock", { locked: false }))}>ביטול הנעילה</button>}
        {sub && <div className="note sm">ציונים והערכה נשארים למורה הקבוע/ה.</div>}
        {!sub && <GroupAssist key={fid} load={() => teacherApi.flowAssist(fid)} />}
        {err && <div className="note warn sm" role="alert">{err}</div>}

        <div className="t-h sm2">ציר זמן</div>
        <div className="t-streams" role="group" aria-label="סינון ציר הזמן">
          {[["all", "הכול"], ["student", "התלמידים"], ["mentor", "המנטור"], ["teacher", "המורה"], ["run", "העמדה"], ["marks", "ניסיונות ותיקונים"]].map(([k, l]) => (
            <button key={k} className={`t-sc ${stream === k ? "sel" : ""}`} aria-pressed={stream === k} onClick={() => setStream(k)}>{l}</button>))}
        </div>
        <ol className="t-tl">{tl.map((x, i) => (
          <li key={i} className={`s-${x.stream} ${x.mark ? `m-${x.mark}` : ""}`}>
            <span className="t-tl-t" dir="ltr">{mmss(x.at_s)}</span>
            <span className="t-tl-who">{x.stream_label}</span>
            <span>{x.mark && <b className="t-tl-mark">{MARK[x.mark]} · </b>}{x.text}</span>
          </li>))}
        </ol>
      </aside>
    </div>
  );
}

/** The group itself: its name, who is in it, merging a card that is the same group, the simple display, and a
 * note that is not a grade. Mistakes at the join (a typo, the same group twice, a missing name) are fixed here. */
function GroupSection({ d, run, className, groups, sub }: { d: FlowDetail; run: (p: Promise<unknown>) => Promise<boolean>;
  className?: string; groups: { id: string; label: string }[]; sub?: boolean }) {
  const [label, setLabel] = useState(d.label);
  const [roster, setRoster] = useState<RosterStudent[] | null>(null);
  const [members, setMembers] = useState<string[] | null>(null);
  const [into, setInto] = useState("");
  const [note, setNote] = useState<string | null>(null);
  useEffect(() => { if (className) teacherApi.roster(className).then(setRoster).catch(() => setRoster([])); }, [className]);
  useEffect(() => { setLabel(d.label); }, [d.id, d.label]);
  const cur = members ?? d.members;
  const other = groups.find((g) => g.id === into);
  return (
    <details className="sm t-group">
      <summary>הקבוצה: שם, חברים, איחוד, תצוגה ופתק</summary>
      <div className="s2-pair">
        <input className="wb-ask-in" value={label} maxLength={40} onChange={(e) => setLabel(e.target.value)} aria-label="שם הקבוצה" />
        <button disabled={!label.trim() || label.trim() === d.label} onClick={() => run(teacherApi.flowRename(d.id, label.trim()))}>שינוי שם</button>
      </div>
      {className && roster && roster.length > 0 && (
        <fieldset className="t-scaf"><legend className="sm">חברי הקבוצה</legend>
          <div className="chips">{roster.filter((s) => s.active || d.members.includes(s.id)).map((s) => (
            <button key={s.id} type="button" className={`chip-btn sm ${cur.includes(s.id) ? "sel" : ""}`} aria-pressed={cur.includes(s.id)}
              onClick={() => setMembers(cur.includes(s.id) ? cur.filter((m) => m !== s.id) : [...cur, s.id])}>{cur.includes(s.id) ? "✓ " : ""}{s.name}</button>))}</div>
          {members && <div className="t-hint-actions">
            <button className="primary" onClick={async () => { if (await run(teacherApi.flowMembers(d.id, members))) setMembers(null); }}>שמירת החברים</button>
            <button onClick={() => setMembers(null)}>ביטול</button></div>}
        </fieldset>
      )}
      {groups.length > 0 && (
        <div className="s2-pair">
          <select value={into} onChange={(e) => setInto(e.target.value)} aria-label="קבוצה לאיחוד">
            <option value="">איחוד עם קבוצה אחרת…</option>
            {groups.map((g) => <option key={g.id} value={g.id}>{g.label}</option>)}
          </select>
          <button disabled={!other} onClick={async () => {
            if (other && window.confirm(`לאחד את ${other.label} לתוך ${d.label}? החברים עוברים לכאן, והכרטיס של ${other.label} יורד מהשיעור. העבודה שלו לא מועתקת.`)
              && await run(teacherApi.flowMerge(d.id, other.id))) setInto("");
          }}>איחוד לכאן</button>
        </div>
      )}
      <label className="sm"><input type="checkbox" checked={d.simple} onChange={(e) => run(teacherApi.flowAct(d.id, "simple", { on: e.target.checked }))} /> תצוגה פשוטה בטאבלט (אותיות גדולות)</label>
      {d.station && <div className="muted sm">הכנת העמדה: {d.station.state === "approved" ? "אושרה ✓" : d.station.state === "sent" ? "מחכה לאישורך" : "הקבוצה עוד מכינה"}</div>}
      {d.briefing && <div className="muted sm">תדריך בטיחות: {d.briefing === "done" ? "אושר ✓" : "עוד לא אושר"}</div>}
      {d.roles && <div className="muted sm">תפקידים בזוג: {d.roles.swapped ? "הוחלפו לפני האימות ✓" : "עוד לא הוחלפו לפני האימות"}</div>}
      {!sub && <>
        <textarea className="t-note" rows={2} maxLength={300} value={note ?? d.note} onChange={(e) => setNote(e.target.value)}
                  placeholder="פתק על הקבוצה (לא ציון). מופיע בדוח התלמידים." aria-label="פתק על הקבוצה" />
        {note !== null && note !== d.note && <div className="t-hint-actions">
          <button onClick={async () => { if (await run(teacherApi.flowAct(d.id, "note", { text: note }))) setNote(null); }}>שמירת הפתק</button></div>}
      </>}
    </details>
  );
}

/** The group's station setup: what each display showed against the starting point; approve or send back. */
function StationBox({ fid, st, run }: { fid: string; st: NonNullable<FlowDetail["station"]>; run: (p: Promise<unknown>) => Promise<boolean> }) {
  const [why, setWhy] = useState("");
  return (
    <div className="t-station" aria-label="הכנת העמדה">
      <div className="t-h sm2">הכנת העמדה · {st.state === "sent" ? "מחכה לאישורך" : "הקבוצה עוד מכינה"}</div>
      {st.state === "sent" ? <>
        <table className="sm"><tbody>{st.readings.map((r) => (
          <tr key={r.id} className={r.match ? "" : "warn"}><td>{r.display}</td><td dir="ltr">{r.value} {r.unit}</td>
            <td className="muted" dir="ltr">צריך {r.expected}</td><td>{r.match ? "✓" : "לא תואם"}</td></tr>))}</tbody></table>
        <div className="s2-pair">
          <button className="primary" onClick={() => run(teacherApi.flowAct(fid, "station_approve"))}>בדקתי בעמדה, אישור</button>
          <input className="wb-ask-in" value={why} maxLength={300} onChange={(e) => setWhy(e.target.value)} placeholder="מה לתקן?" aria-label="מה לתקן בעמדה" />
          <button onClick={async () => { if (await run(teacherApi.flowAct(fid, "station_return", { text: why }))) setWhy(""); }}>להחזיר לקבוצה</button>
        </div>
      </> : <p className="muted sm">{st.returned ? `הוחזר לקבוצה: ${st.returned}` : "הקבוצה מכוונת את העמדה וקוראת את הצגים. ההרצה מחכה לאישור שלך."}</p>}
    </div>
  );
}
