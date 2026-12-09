// The student workbench of the inquiry flow (docs/22; docs/23, stage 5).
// One screen for every exercise: what is on it comes from the view (phases, signals, actions, records);
// the current step only changes the action panel and the mentor's question. No channel, control or
// station is named in this file.
import { withTerms, type GlossaryTerm } from "../terms";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { HomeLink } from "../HomeLink";
import { ReadAloud } from "../ReadAloud";
import { flowApi, FlowRefused, type FlowView, type Hypothesis, type SeriesPoint, type SignalInfo, type TestAction } from "./flowApi";
import { SeriesGraph } from "./SeriesGraph";
import { fmtVal, SyncGraphs } from "./SyncGraphs";

type Act = (action: string, body?: Record<string, unknown>) => Promise<boolean>;

export function Workbench({ id, mirror = false }: { id: string; mirror?: boolean }) {
  const [v, setV] = useState<FlowView | null>(null);
  const [series, setSeries] = useState<Record<string, SeriesPoint[]>>({});
  const [refused, setRefused] = useState<string[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [offline, setOffline] = useState(false);
  const [foreign, setForeign] = useState(false);
  const [frozen, setFrozen] = useState<number | null>(null);
  const [sel, setSel] = useState<{ t0: number; t1: number } | null>(null);
  const lastT = useRef(-1);
  // large letters for this tablet only, as on the recording screen (docs/18)
  const [big, setBig] = useState(() => { try { return localStorage.getItem("lm-big") === "1"; } catch { return false; } });
  const toggleBig = () => setBig((b) => { try { localStorage.setItem("lm-big", b ? "0" : "1"); } catch { /* private mode */ } return !b; });
  const fails = useRef(0);

  const take = useCallback((nv: FlowView, full: boolean) => {
    setV(nv);
    setSeries((old) => {
      if (full) return nv.series;
      const out = { ...old };
      for (const [k, pts] of Object.entries(nv.series)) out[k] = [...(old[k] ?? []).filter((q) => q[0] < (pts[0]?.[0] ?? Infinity)), ...pts];
      return out;
    });
    const ts = Object.values(nv.series).flatMap((p) => p.map((q) => q[0]));
    if (ts.length) lastT.current = Math.max(lastT.current, ...ts);
  }, []);

  useEffect(() => {
    if (!mirror) try { localStorage.setItem("lm-last-station", `/flow/${id}`); } catch { /* private mode */ }
    let alive = true;
    const get = mirror ? flowApi.mirror : flowApi.get;
    const tick = async () => {
      try {
        const nv = await get(id, lastT.current);
        if (alive) { take(nv, false); fails.current = 0; setOffline(false); }
      } catch (e) {
        if ((e as any)?.status === 403) setForeign(true);
        else if (++fails.current >= 3) setOffline(true);
      }
    };
    get(id).then((nv) => { if (alive) take(nv, true); }).catch((e) => { if ((e as any)?.status === 403) setForeign(true); });
    const h = setInterval(tick, 800);
    return () => { alive = false; clearInterval(h); };
  }, [id, take, mirror]);

  const act: Act = useCallback(async (action, body = {}) => {
    if (mirror) return false;                   // the teacher's mirror only looks (REQ-R-02)
    setBusy(true);
    try {
      const nv = await flowApi.act(id, action, body);
      take(nv, true); lastT.current = -1; setRefused(null);
      if (action === "capture") setSel(null);
      return true;
    } catch (e) {
      if (e instanceof FlowRefused) { setRefused(e.reasons); if (e.view) take(e.view, true); }
      else setRefused(["שגיאת תקשורת. נסו שוב."]);
      return false;
    } finally { setBusy(false); }
  }, [id, take, mirror]);

  if (foreign) return <div className="station"><div className="s2-notice big">העמדה הזו פתוחה בטאבלט אחר. בקשו מהמורה להעביר אותה לכאן.</div></div>;
  if (!v) return <div className="loading">טוען…</div>;
  if (v.merged_into) return <div className="station"><div className="s2-notice big">המורה איחד/ה את הקבוצה שלכם עם {v.merged_into}. המשיכו בטאבלט של {v.merged_into}.</div></div>;
  if (v.briefing?.length) return (
    <div className={`station wb ${big || v.simple ? "s2-big-text" : ""}`}>
      <header className="wb-top"><div className="wb-top-row"><HomeLink /><div className="wb-title"><b>{v.station.title}</b><span>{v.exercise.title}</span></div></div></header>
      <main className="wb-brief" aria-label="תדריך בטיחות">
        <h2>לפני שמתחילים: בטיחות בעמדה</h2>
        <ol>{v.briefing.map((r, i) => (
          <li key={i}><span className="wb-brief-i" aria-hidden="true">{r.icon}</span>
            <div><b>{r.text}</b>{r.why && <div className="muted sm">למה? {r.why}</div>}</div></li>))}</ol>
        <button className="primary big" disabled={busy} onClick={() => act("safety_ack")}>קראנו והבנו, אפשר להתחיל</button>
        <p className="muted sm">משהו לא ברור? קראו למורה לפני שמתחילים.</p>
        {refused && <div className="note warn sm" role="alert">{refused.join(" · ")}</div>}
      </main>
    </div>
  );

  if (v.station_setup) return (
    <div className={`station wb ${big || v.simple ? "s2-big-text" : ""}`}>
      <header className="wb-top"><div className="wb-top-row"><HomeLink /><div className="wb-title"><b>{v.station.title}</b><span>{v.exercise.title}</span></div></div></header>
      <StationSetup s={v.station_setup} act={act} busy={busy} refused={refused} />
    </div>
  );

  const chosen = v.signals.available.filter((s) => v.signals.chosen.includes(s.role));
  const upto = frozen ?? v.now;
  const xmax = Math.max(30, Math.ceil((v.now + 8) / 10) * 10);
  const lastRef = v.records.refused.length ? v.records.refused[v.records.refused.length - 1] : null;
  // a refused window stays marked only until a window of the same kind is saved
  const last = lastRef && lastRef.role === v.capture?.role && !v.records.windows.some((w) => w.role === lastRef.role) ? lastRef : null;
  const canPick = v.steps.includes("capture") && !v.ended;
  // a row at one moment (archetypes of a fault): a tap freezes the display there; ◀ ▶ move by one time step
  const snap = canPick && v.capture?.kind === "snapshot";
  const dt = v.exercise.dt || 1;
  const moment = snap ? frozen : null;
  const stepMoment = (k: number) => setFrozen((f) => Math.max(0, Math.min(v.now, Number(((f ?? v.now) + k * dt).toFixed(3)))));
  const rowMarks = v.records.moments.filter((m) => !v.records.windows.some((w) => w.role === m.role && Math.abs(w.t1 - m.t) < 1e-6))
    .map((m) => ({ label: m.label, t0: m.t, t1: m.t }));

  return (
    <div className={`station wb ${(big && v.modules?.large_text !== false) || v.simple ? "s2-big-text" : ""} ${mirror ? "wb-mirror" : ""}`}>
      {mirror && <div className="wb-mirror-tag" role="status">מראה של מסך הקבוצה · צפייה בלבד · מתעדכן כל שנייה</div>}
      <header className="wb-top">
        <div className="wb-top-row">
          <HomeLink />
          <div className="wb-title"><b>{v.station.title}</b><span>{v.exercise.title}</span></div>
          <span className="wb-tag">{v.exercise.source === "sim" ? "סימולציה" : v.exercise.source === "recording" ? "הקלטה" : "עמדה חיה"}</span>
          <span className="wb-run">{v.exercise.run} · שנייה {Math.floor(v.now)}{v.paused ? " · המורה עצר/ה את הניסוי" : v.holding ? " · ההרצה ממתינה" : ""}</span>
          <span className={`net ${offline ? "off" : ""}`} aria-hidden="true" /><span className="net-text sm">{offline ? "אין חיבור" : "מחובר"}</span>
          {v.roles && <Roles r={v.roles} act={act} busy={busy} />}
          {v.modules?.large_text !== false && <button type="button" className="s2-ghost sm" aria-pressed={big} onClick={toggleBig}>{big ? "אותיות רגילות" : "אותיות גדולות"}</button>}
        </div>
        <nav className="wb-steps" aria-label="שלבי הניסוי">
          {v.phases.map((p, i) => (
            <span key={p.key} className={`wb-step ${p.state}`} aria-current={p.state === "current" ? "step" : undefined}>
              {p.state === "done" ? "✓ " : ""}{p.title}{i < v.phases.length - 1 ? <i aria-hidden="true"> ←</i> : null}
            </span>
          ))}
        </nav>
      </header>

      <div className="wb-body">
        <aside className="wb-cards" aria-label="כרטיסי נתונים">
          {chosen.length === 0 && <p className="muted sm">הכרטיסים יופיעו אחרי שתבחרו אותות.</p>}
          {chosen.map((s) => {
            const at = (c: string) => { const pts = series[c] ?? []; return frozen !== null ? [...pts].reverse().find((q) => q[0] <= frozen) : pts[pts.length - 1]; };
            const qs = s.channels.map((c) => at(c.key)?.[2] ?? "ok");
            const q = qs.includes("missing") ? "missing" : qs.includes("stale") ? "stale" : "ok";
            // REQ-E-02: an instruction (what was asked of the device) is not a measurement of what happened
            const command = s.channels.length > 0 && s.channels.every((c) => c.source === "command");
            return (
              <div key={s.role} className={`wb-card q-${q}`}>
                <span className="wb-card-name">{s.name}{command && <i className="wb-cmd" title="מה שהתבקש מהמכשיר, לא מדידה של מה שקרה"> · הוראה</i>}</span>
                {s.channels.length === 1
                  ? <b dir="ltr">{(() => { const val = at(s.channels[0].key)?.[1] ?? null; return typeof val === "string" ? (s.channels[0].labels?.[val] ?? val) : fmtVal(val, s.channels[0].decimals); })()} {s.channels[0].unit}</b>
                  : <span className="wb-card-multi" dir="ltr">{s.channels.map((c) => <span key={c.key}><i>{c.instance}</i> {fmtVal(at(c.key)?.[1] ?? null, c.decimals)} <small>{c.unit}</small></span>)}</span>}
                <span className="wb-fresh">{q === "ok" ? "● טרי" : q === "stale" ? "◐ ישן" : command ? "○ לא נרשמה הוראה" : `○ חסר ${s.name}`}</span>
              </div>
            );
          })}
        </aside>

        <main className="wb-main">
          {v.exercise.task && v.phase === v.phases[0]?.key && <p className="wb-task">{withTerms(v.exercise.task, v.glossary ?? [])}</p>}
          {chosen.length > 0 && (
            <>
              <SyncGraphs signals={chosen} series={series} xmax={xmax} upto={upto} windowS={v.exercise.window_s}
                selection={snap ? (moment !== null ? { t0: moment, t1: moment } : null) : sel}
                onPick={snap ? (t) => setFrozen(t) : canPick ? (t1) => setSel({ t0: t1 - v.exercise.window_s, t1 }) : undefined}
                resolution={snap ? dt : undefined}
                windows={[...v.records.windows, ...rowMarks]} refused={last && sel === null && moment === null ? { label: "", t0: last.t0, t1: last.t1 } : null}
                events={v.events} frozen={frozen !== null} />
              <div className="wb-under">
                {v.stable && !v.holding && !v.ended && (
                  <span className={`wb-live ${v.stable.stable ? "ok" : ""}`} aria-live="polite">{v.stable.stable ? "✓ חלון יציב" : "⏳ ממתין להתייצבות"}</span>
                )}
                {sel && <span className="wb-selinfo">החלון שבחרתם: שניות {sel.t0}–{sel.t1}</span>}
                {sel && canPick && !(v.capture?.role && v.records.windows.some((w) => w.role === v.capture?.role) && v.steps.includes("predict")) && (
                  <button type="button" className="s2-go sm" disabled={busy} onClick={() => act("capture", { t0: sel.t0, t1: sel.t1 })}>שמרו מדידה: {v.capture?.label ?? ""}</button>
                )}
                {snap && (
                  <span className="wb-moment" role="group" aria-label="בחירת רגע">
                    {moment === null ? <span className="muted sm">👆 הקישו על הגרף כדי לבחור רגע. הכרטיסים יראו את הערכים ברגע הזה.</span> : <>
                      {/* time runs left to right, as on the graph's axis */}
                      <span className="wb-moment" dir="ltr">
                        <button type="button" className="s2-ghost sm" onClick={() => stepMoment(-1)} aria-label={`${dt} שנייה אחורה`}>◀ {dt}</button>
                        <b>{moment.toFixed(dt < 1 ? 1 : 0)} s</b>
                        <button type="button" className="s2-ghost sm" onClick={() => stepMoment(1)} aria-label={`${dt} שנייה קדימה`}>{dt} ▶</button>
                      </span>
                      <button type="button" className="s2-go sm" disabled={busy} onClick={async () => { if (await act("capture", { t: moment })) setFrozen(null); }}>
                        שמרו שורה: {v.capture?.label ?? ""}</button>
                    </>}
                  </span>
                )}
                {canPick && !snap && !sel && <span className="muted sm">👆 גררו על הגרף כדי לבחור חלון של {v.exercise.window_s} שניות</span>}
                {canPick && !snap && !sel && v.scaffolds.window_hint && v.stable?.stable && (
                  <button type="button" className="s2-ghost sm" onClick={() => setSel({ t0: Math.floor(v.now) - v.exercise.window_s, t1: Math.floor(v.now) })}>
                    💡 עזרה: חלון יציב עכשיו, שניות {Math.floor(v.now) - v.exercise.window_s}–{Math.floor(v.now)}</button>
                )}
                <button type="button" className="s2-ghost sm" onClick={() => setFrozen(frozen === null ? v.now : null)}>
                  {frozen === null ? "⏸ הקפאת התצוגה" : `▶ חזרה לזמן אמת (מוקפא בשנייה ${Math.floor(frozen)})`}</button>
              </div>
            </>
          )}
          {v.records.table.length > 0 && <Table v={v} onMoment={(t) => setFrozen(t)} />}
          {v.records.reveals.length > 0 && <Reveals v={v} />}
          {v.records.references.length > 0 && <References v={v} />}
          {v.records.series && <SeriesGraph s={v.records.series} />}
        </main>

        <aside className="wb-side" aria-label="המנטור">
          <div className="wb-side-k">המנטור</div>
          {v.chat.length > 0 && <div className="wb-chat">{v.chat.slice(0, -1).map((c, i) => <p key={i} className="s2-chat-old"><b>{c.q}</b><br />{c.a}</p>)}
            <p className="s2-chat-q">{v.chat[v.chat.length - 1].q}</p></div>}
          {v.mentor && <Mentor m={v.mentor} aloud={v.modules?.read_aloud !== false} glossary={v.glossary ?? []} />}
          {!v.ended && <AskBox v={v} act={act} busy={busy} />}
          <HelpButtons v={v} act={act} />
          <details className="wb-log" open={v.events.length > 0}>
            <summary>יומן אירועים ({v.events.length})</summary>
            {v.events.length === 0 ? <p className="muted sm">אין אירועים עד עכשיו.</p> :
              <ul>{v.events.map((e, i) => <li key={i}><button type="button" className="s2-link" onClick={() => setFrozen(e.t)}><b dir="ltr">{e.t.toFixed(dt < 1 ? 1 : 0)} ש׳</b></button> {e.text}</li>)}</ul>}
          </details>
        </aside>
      </div>

      <footer className="wb-panel" aria-label="פעולות">
        {v.records.hypotheses && ["test", "verify"].includes(v.phase) && v.records.verdict?.verdict !== "matches" && (
          <div className="wb-hyp-status muted sm" role="status">השערה נשמרה · דרוש אימות</div>
        )}
        {v.roles?.swap_due && (
          <div className="s2-alert wb-swap" role="status">
            <b>לפני מדידת האימות: מחליפים תפקידים</b>
            <span>{v.roles.recorder_name || "מי שתיעד/ה"} מפעיל/ה עכשיו את המסך, ו{v.roles.operator_name || "מי שהפעיל/ה"} מתעד/ת את התוצאה.</span>
            <button type="button" className="s2-go sm" disabled={busy} onClick={() => act("swap_roles")}>החלפנו תפקידים</button>
          </div>
        )}
        {refused && <div className="s2-alert warn" role="alert"><b>עוד לא</b><ul>{refused.slice(0, 3).map((r, i) => <li key={i}>{r}</li>)}</ul></div>}
        <div className="wb-panel-row">
          <div className="wb-panel-main">
            <StepPanel v={v} act={act} busy={busy} sel={sel} moment={moment} />
          </div>
          {!v.ended && (
            <div className="wb-needs" aria-label="כדי להמשיך">
              <div className="muted sm">כדי להמשיך</div>
              {v.needs.map((n, i) => <div key={i} className={`wb-need ${n.ok ? "ok" : ""}`}>{n.ok ? "✓" : "○"} {n.text}</div>)}
              <EndOpen act={act} />
            </div>
          )}
        </div>
      </footer>
    </div>
  );
}

/** REQ-W-01: who runs the screen and who records, with a swap button for the pair */
function Roles({ r, act, busy }: { r: NonNullable<FlowView["roles"]>; act: Act; busy: boolean }) {
  return (
    <span className="wb-roles" aria-label="תפקידים בקבוצה">
      <span>🖐 מפעיל/ה: <b>{r.operator_name || "תלמיד/ה 1"}</b></span>
      <span>✍ מתעד/ת: <b>{r.recorder_name || "תלמיד/ה 2"}</b></span>
      <button type="button" className="s2-ghost sm" disabled={busy} onClick={() => act("swap_roles")} aria-label="החלפת תפקידים">⇄</button>
    </span>
  );
}

function Mentor({ m, aloud, glossary }: { m: NonNullable<FlowView["mentor"]>; aloud: boolean; glossary: GlossaryTerm[] }) {
  const [open, setOpen] = useState(false);
  return (
    <div className={`wb-mentor ${m.trigger === "teacher" ? "from-teacher" : ""}`}>
      {m.trigger === "teacher" && <div className="wb-from sm">👩‍🏫 {m.label || "הודעה מהמורה"}</div>}
      <p className="s2-bubble">{withTerms(m.text, glossary)}</p>
      {aloud && <ReadAloud text={m.text} />}
      {m.why && <button type="button" className="s2-why-btn" aria-expanded={open} onClick={() => setOpen(!open)}>למה המנטור שואל את זה?</button>}
      {open && <p className="s2-why-text">{m.why}</p>}
    </div>
  );
}

/** A hint (the archetype's, in order: quota and a 45 s gap) and a free question to the mentor. */
function AskBox({ v, act, busy }: { v: FlowView; act: Act; busy: boolean }) {
  const [q, setQ] = useState("");
  return (
    <div className="wb-ask">
      <button type="button" className="s2-ghost" disabled={busy || v.hints.left <= 0 || v.hints.wait > 0} onClick={() => act("hint")}>
        רמז · {v.hints.left <= 0 ? "אין רמזים נוספים" : v.hints.wait > 0 ? `הרמז הבא בעוד ${v.hints.wait} שניות` : `נשארו ${v.hints.left}`}</button>
      {v.modules?.free_question !== false && <form className="s2-pair" onSubmit={async (e) => { e.preventDefault(); if (q.trim() && await act("ask", { text: q })) setQ(""); }}>
        <input className="wb-ask-in" value={q} maxLength={300} onChange={(e) => setQ(e.target.value)} placeholder="שאלה למנטור" aria-label="שאלה למנטור" />
        <button type="submit" className="s2-ghost" disabled={busy || !q.trim()}>שאלו</button>
      </form>}
    </div>
  );
}

/** "We need the teacher" and "a problem at the station", in every phase. */
function HelpButtons({ v, act }: { v: FlowView; act: Act }) {
  const [problem, setProblem] = useState(false);
  const [kind, setKind] = useState<"danger" | "tablet" | "other" | null>(null);
  const [text, setText] = useState("");
  const raised = !!v.hand?.raised;
  return (
    <div className="wb-help">
      {(v.modules?.hand !== false || raised) && <button type="button" className={`hand-btn ${raised ? "on" : ""}`} aria-pressed={raised} onClick={() => act("hand", { raised: !raised })}>
        ✋ {raised ? "המורה בדרך · ביטול" : "צריכים את המורה"}</button>}
      {v.problem?.kind === "danger" && <div className="s2-alert warn" role="alert"><b>העבודה נעצרה</b><p>התרחקו מהעמדה. המורה קיבל/ה הודעה.</p></div>}
      {!problem ? <button type="button" className="problem-btn" onClick={() => setProblem(true)}>⚠ בעיה בעמדה</button> : (
        <div className="wb-problem">
          {([["danger", "סכנה בעמדה (ריח, עשן, רעש)"], ["tablet", "הטאבלט או המסך לא עובדים"], ["other", "משהו אחר"]] as const).map(([k, l]) => (
            <label key={k} className="wb-radio"><input type="radio" name="pk" checked={kind === k} onChange={() => setKind(k)} /> {l}</label>))}
          <textarea rows={2} value={text} onChange={(e) => setText(e.target.value)} placeholder="מה קרה? (לא חובה)" />
          <div className="s2-pair">
            <button type="button" className="s2-go sm" disabled={!kind} onClick={async () => { if (kind && await act("problem", { kind, text })) { setProblem(false); setKind(null); setText(""); } }}>שלחו למורה</button>
            <button type="button" className="s2-ghost sm" onClick={() => setProblem(false)}>ביטול</button>
          </div>
        </div>
      )}
    </div>
  );
}

function Table({ v, onMoment }: { v: FlowView; onMoment: (t: number) => void }) {
  const cols = v.records.table_channels;
  // REQ-M-05: back to a saved moment: the graphs and the cards freeze at the end of the row's window
  const momentOf = (role: string) => v.records.windows.find((w) => w.role === role)?.t1 ?? v.records.moments.find((m) => m.role === role)?.t ?? null;
  return (
    <div className="wb-table-wrap">
      <table className="wb-table">
        <caption>טבלת השוואה</caption>
        <thead><tr><th>מדידה</th><th>שניות</th>{cols.map((c) => <th key={c.key}>{c.name}</th>)}</tr></thead>
        <tbody>
          {v.records.table.map((r, i) => (
            <tr key={i}>
              <th>{r.label}</th>
              <td dir="ltr">{momentOf(r.role) !== null
                ? <button type="button" className="s2-link wb-back" onClick={() => onMoment(momentOf(r.role)!)} aria-label={`חזרה לרגע של ${r.label} בגרף`}>{r.when} ↩</button>
                : r.when}</td>
              {r.cells.map((c) => <td key={c.channel} dir="ltr">{c.text}{c.diff_text && <span className="wb-diff"> ({c.diff_text})</span>}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Independent readings, each beside the station's reading at the same moment (archetypes of a fault). */
function Reveals({ v }: { v: FlowView }) {
  return (
    <div className="wb-table-wrap">
      <table className="wb-table">
        <caption>{v.records.reveals[0]?.record ? `בדיקות ב${v.records.reveals[0].name}` : "קריאות מהמקור העצמאי"}</caption>
        <thead><tr><th>שניות</th><th>בעמדה</th><th>{v.records.reveals[0]?.record ? "ברשומה" : "במקור העצמאי"}</th><th>התחזית שלכם</th></tr></thead>
        <tbody>
          {v.records.reveals.map((r, i) => (
            <tr key={i}>
              <td dir="ltr">{r.t.toFixed(1)}</td>
              <td>{r.station_name}: <span dir="ltr">{r.station_text}</span></td>
              <td><b>{r.record ? r.text : <>{r.name}: <span dir="ltr">{r.text}</span></>}</b></td>
              <td className="sm">{r.prediction}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Measurements against the values of a reference document (nameplate), each as a percentage. */
function References({ v }: { v: FlowView }) {
  return (
    <div className="wb-table-wrap">
      <table className="wb-table">
        <caption>השוואה ל{v.records.references[0].doc}</caption>
        <thead><tr><th>גודל</th><th>המדידה</th><th>הערך הנקוב</th><th>היחס</th><th>התחזית שלכם</th></tr></thead>
        <tbody>
          {v.records.references.map((r, i) => (
            <tr key={i}>
              <th>{r.name}<div className="muted sm">{r.row}</div></th>
              <td dir="ltr">{r.measured}</td>
              <td><span dir="ltr">{r.value}</span><div className="muted sm">{r.entry}</div></td>
              <td><b dir="ltr">{r.percent}%</b><div className="sm">{r.category}</div></td>
              <td className="sm">{r.matches ? "✓" : "◐"} {r.expect}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/* ---------------------------------------------------------------- the action panel, by step */

function StepPanel({ v, act, busy, sel, moment }: { v: FlowView; act: Act; busy: boolean; sel: { t0: number; t1: number } | null; moment: number | null }) {
  if (v.ended) return <Ended v={v} act={act} />;
  const steps = v.steps;
  return (
    <>
      {steps.includes("choose_signals") && <TaskPanel v={v} act={act} busy={busy} />}
      {steps.includes("capture") && <CapturePanel v={v} act={act} busy={busy} sel={sel} moment={moment} />}
      {steps.includes("recheck") && <RecheckPanel v={v} act={act} busy={busy} />}
      {steps.includes("predict") && <PredictPanel v={v} act={act} busy={busy} />}
      {steps.includes("hypothesize") && <HypothesesPanel v={v} act={act} busy={busy} />}
      {steps.includes("plan_test") && <PlanPanel v={v} act={act} busy={busy} />}
      {steps.includes("verify") && <VerdictPanel v={v} act={act} busy={busy} />}
      {steps.includes("conclude") && !v.records.references.length && (v.records.verdict?.verdict === "matches" || ((v.records.series || v.records.plan?.runs) && v.records.verdict?.verdict === "not_yet")) && !v.records.conclusion?.ok && (
        <div className={`s2-alert ${v.records.verdict.verdict === "matches" ? "ok" : "warn"}`}><b>{v.records.verdict.verdict === "matches" ? "✓" : "◐"} {v.records.verdict.text}</b><ul className="wb-card-list">{v.records.verdict.checks.map((c, i) => <li key={i}>{c.ok ? "✓" : "✗"} {c.text}</li>)}</ul></div>
      )}
      {steps.includes("conclude") && <ConcludePanel v={v} act={act} busy={busy} />}
    </>
  );
}

function TaskPanel({ v, act, busy }: { v: FlowView; act: Act; busy: boolean }) {
  const [chosen, setChosen] = useState<string[]>(v.signals.chosen);
  const [reason, setReason] = useState("");
  const [gone, setGone] = useState<string | null>(null);
  const toggle = (r: string) => setChosen((c) => (c.includes(r) ? c.filter((x) => x !== r) : [...c, r]));
  const lost = v.signals.available.filter((s) => s.unrecorded && s.required);
  return (
    <section className="wb-step-panel">
      <h2>באילו אותות תשתמשו?</h2>
      {lost.length > 0 && <div className="s2-alert warn sm" role="alert">{lost.map((s) => <div key={s.role}>חסר בהרצה הזו: {s.unrecorded}</div>)}</div>}
      <div className="s2-chips" role="group" aria-label="אותות">
        {v.signals.available.map((s) => s.unrecorded ? (
          <button key={s.role} type="button" className="s2-cite wb-unrec" aria-describedby={gone === s.role ? "wb-gone" : undefined}
            onClick={() => setGone(gone === s.role ? null : s.role)}>{s.name} · לא בהקלטה</button>
        ) : (
          <button key={s.role} type="button" className={`s2-cite ${chosen.includes(s.role) ? "on" : ""}`} aria-pressed={chosen.includes(s.role)} onClick={() => { setGone(null); toggle(s.role); }}>
            {chosen.includes(s.role) ? "✓ " : ""}{s.name}</button>
        ))}
      </div>
      {gone && <p id="wb-gone" className="note warn sm" role="status">{v.signals.available.find((s) => s.role === gone)?.unrecorded} בחרו אות אחר במקומו.</p>}
      <label className="wb-field">למה בחרתם את האותות האלה?
        <textarea rows={2} value={reason} onChange={(e) => setReason(e.target.value)} placeholder="למשל: אשווה את … כדי לראות אם …" />
      </label>
      <button type="button" className="s2-go" disabled={busy || !chosen.length || !reason.trim()} onClick={() => act("task", { signals: chosen, reason })}>התחילו את הניסוי</button>
    </section>
  );
}

function CapturePanel({ v, act, busy, sel, moment }: { v: FlowView; act: Act; busy: boolean; sel: { t0: number; t1: number } | null; moment: number | null }) {
  const role = v.capture?.role ?? "";
  const saved = v.records.windows.some((w) => w.role === role);
  const label = v.capture?.label ?? "מדידה";
  if (saved && v.steps.includes("predict")) return null;
  if (v.capture?.kind === "snapshot") {
    return (
      <section className="wb-step-panel">
        <h2>שורת מדידה: {label}</h2>
        <p className="muted sm">{moment !== null ? `נבחר רגע: שנייה ${moment.toFixed(1)}. הכרטיסים מראים את הערכים ברגע הזה.`
          : "הקישו על הגרף בנקודה שתרצו לשמור. אפשר לזוז בעשיריות שנייה בחצים שמתחת לגרף."}</p>
        {v.capture.while_running && <p className="sm">💡 בדקו בכרטיסים שהעמדה עדיין פעלה כרגיל ברגע שבחרתם.</p>}
        <button type="button" className="s2-go" disabled={busy || moment === null} onClick={() => moment !== null && act("capture", { t: moment })}>שמרו שורה: {label}</button>
      </section>
    );
  }
  return (
    <section className="wb-step-panel">
      <h2>{v.records.series && !v.records.series.done
        ? <>נקודה {v.records.series.index + 1} מתוך {v.records.series.values.length}: <span dir="ltr">{v.records.series.values[v.records.series.index]} {v.records.series.x.unit}</span></>
        : v.phase === "verify" ? "מדידת אימות" : `שמירת מדידה: ${label}`}</h2>
      {v.records.series && !v.records.series.done && <p className="sm">הערך נקבע. חכו שהתצוגה תסמן ״חלון יציב״, ובחרו חלון שמתחיל אחרי השינוי.</p>}
      <p className="muted sm">{sel ? `נבחר חלון: שניות ${sel.t0}–${sel.t1}` : "בחרו חלון בגרף: גררו עד הרגע שבו החלון מסתיים."}</p>
      <button type="button" className="s2-go" disabled={busy || !sel} onClick={() => sel && act("capture", { t0: sel.t0, t1: sel.t1 })}>שמרו מדידה: {label}</button>
    </section>
  );
}

// small drawings of the shapes a relation may take (the names come from the archetype)
const SHAPE_PATH: Record<string, string> = {
  linear_up: "M3,19 L31,3", curve_up: "M3,19 Q24,18 31,3", down: "M3,3 L31,19", flat: "M3,11 L31,11",
};

function PredictPanel({ v, act, busy }: { v: FlowView; act: Act; busy: boolean }) {
  const [text, setText] = useState("");
  const [shape, setShape] = useState<string | null>(null);
  const saved = v.records.windows.some((w) => w.role === v.capture?.role);
  if (!saved || v.records.predictions.length) return null;
  return (
    <section className="wb-step-panel">
      <h2>{v.shapes ? "איך לדעתכם ייראה הגרף?" : "מה אתם מצפים שיקרה?"}</h2>
      {v.shapes && (
        <div className="wb-shapes" role="group" aria-label="צורת הגרף">
          {Object.entries(v.shapes).map(([k, name]) => (
            <button key={k} type="button" className={`s2-cite wb-shape ${shape === k ? "on" : ""}`} aria-pressed={shape === k} onClick={() => setShape(k)}>
              <svg viewBox="0 0 34 22" aria-hidden="true"><path d={SHAPE_PATH[k] ?? ""} /></svg>{name}</button>))}
        </div>
      )}
      <textarea rows={2} value={text} onChange={(e) => setText(e.target.value)} aria-label="התחזית במילים"
        placeholder={v.shapes ? "למה? כש… גדל, אנחנו מצפים ש… כי…" : "אם … ישתנה, אנחנו מצפים ש…"} />
      <button type="button" className="s2-go" disabled={busy || !text.trim() || (!!v.shapes && !shape)} onClick={() => act("predict", { text, ...(shape ? { shape } : {}) })}>שמרו תחזית</button>
    </section>
  );
}

function HypothesesPanel({ v, act, busy }: { v: FlowView; act: Act; busy: boolean }) {
  const init = v.records.hypotheses?.items?.length ? v.records.hypotheses.items : [{ text: "", expect: "" }, { text: "", expect: "" }];
  const [items, setItems] = useState<Hypothesis[]>(init.map((h) => ({ text: h.text, expect: h.expect })));
  const [leading, setLeading] = useState<number | null>(v.records.hypotheses?.leading ?? null);
  const set = (i: number, k: "text" | "expect", val: string) => setItems((xs) => xs.map((h, j) => (j === i ? { ...h, [k]: val } : h)));
  return (
    <section className="wb-step-panel">
      <h2>הסברים אפשריים</h2>
      {v.scaffolds.data.hypothesis_bank && (
        <div className="wb-bank"><span className="muted sm">💡 בנק רעיונות (אפשר להוסיף, לא חייבים):</span>
          {v.scaffolds.data.hypothesis_bank.map((b) => (
            <button key={b} type="button" className="s2-cite sm" onClick={() => setItems((xs) => {
              const i = xs.findIndex((h) => !h.text.trim()); return i < 0 ? [...xs, { text: b, expect: "" }] : xs.map((h, j) => (j === i ? { ...h, text: b } : h));
            })}>{b}</button>))}
        </div>
      )}
      <div className="wb-hyps">
        {items.map((h, i) => (
          <fieldset key={i} className={`wb-hyp ${leading === i ? "lead" : ""}`}>
            <legend>הסבר {i + 1}</legend>
            <textarea rows={2} aria-label={`הסבר ${i + 1}`} value={h.text} onChange={(e) => set(i, "text", e.target.value)} placeholder="ייתכן ש…" />
            {v.scaffolds.data.starters?.hypothesize && !h.expect && (
              <button type="button" className="s2-link sm" onClick={() => set(i, "expect", v.scaffolds.data.starters!.hypothesize[1])}>💡 פתיח: {v.scaffolds.data.starters.hypothesize[1]}</button>)}
            <label className="sm">אם זה נכון, נצפה למצוא:
              <textarea rows={2} value={h.expect} onChange={(e) => set(i, "expect", e.target.value)} placeholder="בגרף של … נראה ש…" /></label>
            <label className="wb-radio"><input type="radio" name="leading" checked={leading === i} onChange={() => setLeading(i)} /> זה ההסבר המוביל שלנו</label>
          </fieldset>
        ))}
      </div>
      <div className="s2-pair">
        {items.length < 4 && <button type="button" className="s2-ghost" onClick={() => setItems([...items, { text: "", expect: "" }])}>+ הסבר נוסף</button>}
        <button type="button" className="s2-go" disabled={busy} onClick={() => act("hypotheses", { items: items.filter((h) => h.text.trim()), leading })}>שמרו את ההסברים</button>
      </div>
    </section>
  );
}

function ValuePicker({ a, value, onChange }: { a: TestAction; value: string; onChange: (v: string) => void }) {
  if (a.kind === "level" && a.values) {
    return <div className="s2-chips" role="group" aria-label="ערך">{a.values.map((x) => (
      <button key={x} type="button" className={`s2-cite ${value === x ? "on" : ""}`} aria-pressed={value === x} onClick={() => onChange(x)}>{a.labels?.[x] ?? x}</button>))}</div>;
  }
  return <label className="sm">ערך חדש ({a.range?.[0]}–{a.range?.[1]} {a.unit})
    <input type="number" dir="ltr" min={a.range?.[0]} max={a.range?.[1]} step={a.step ?? "any"} value={value} onChange={(e) => onChange(e.target.value)} /></label>;
}

function PlanPanel({ v, act, busy }: { v: FlowView; act: Act; busy: boolean }) {
  const plan = v.records.plan;
  const pending = plan && !plan.confirmed ? plan : null;
  const [edit, setEdit] = useState(!pending);
  const [ref, setRef] = useState<string>(v.actions.tests[0]?.ref ?? "");
  const [value, setValue] = useState("");
  const [hold, setHold] = useState<string[]>([]);
  const numeric = v.signals.available.filter((s) => v.signals.chosen.includes(s.role) && s.channels[0]?.kind === "continuous");
  const [role, setRole] = useState<string>(numeric[0]?.role ?? "");
  const [expect, setExpect] = useState<"baseline" | "change" | "value">("baseline");
  const [target, setTarget] = useState("");
  const prefill = v.scaffolds.data.prefill_range;
  const [half, setHalf] = useState(prefill && numeric[0] ? String(prefill[numeric[0].role] ?? "") : "");
  const [mind, setMind] = useState("");
  const a = v.actions.tests.find((t) => t.ref === ref);
  if (a?.type === "reveal_source" && a.reference && !(pending && !edit)) return <ReferencePlan v={v} a={a} act={act} busy={busy} onSent={() => setEdit(false)} />;
  if (a?.type === "compare_runs" && !(pending && !edit)) return <RunsPlan v={v} a={a} act={act} busy={busy} onSent={() => setEdit(false)} />;
  if (a?.type === "reveal_source" && a.record && !(pending && !edit)) return <RecordPlan v={v} a={a} act={act} busy={busy} onSent={() => setEdit(false)} />;
  if (a?.type === "reveal_source" && !(pending && !edit)) return <RevealPlan v={v} a={a} act={act} busy={busy} onSent={() => setEdit(false)} />;
  if (a?.type === "step_series" && !(pending && !edit)) return <SeriesPlan v={v} a={a} act={act} busy={busy} onSent={() => setEdit(false)} />;
  if (pending && !edit) {
    return (
      <section className="wb-step-panel">
        <h2>כרטיס קבלה</h2>
        <p className="sm">{pending.action.label}. לפני שמאשרים: האם זה מה שתכננתם?</p>
        <ul className="wb-card-list">{pending.card.map((c, i) => <li key={i}>{({ target: "🎯 ", expect: "🎯 ", stable: "⏱ ", pair: "⇄ ", series: "📈 ", measure: "📏 ", reference: "📄 ", station: "📏 ", run: "▶ ", direction: "↕ " } as Record<string, string>)[c.kind] ?? "＝ "}{c.text}</li>)}</ul>
        {typeof pending.prediction?.text === "string" && pending.prediction.text && <p className="sm"><b>התחזית שלכם:</b> {String(pending.prediction.text)}</p>}
        <p className="sm"><b>מה ישנה את דעתכם:</b> {pending.change_mind}</p>
        <div className="s2-pair">
          <button type="button" className="s2-go" disabled={busy} onClick={() => act("confirm")}>{pending.reveal?.record ? "חשפו את הרשומה" : pending.reveal ? "חשפו את הקריאה" : pending.reference ? "חשפו את הערך הנקוב" : pending.runs ? `התחילו את ${pending.runs.label}` : pending.series ? "התחילו את הסדרה" : "אשרו בדיקה"}</button>
          <button type="button" className="s2-ghost" onClick={() => setEdit(true)}>ערכו הצעה</button>
        </div>
      </section>
    );
  }
  const send = async () => {
    const body: Record<string, unknown> = {
      action: ref, hold, change_mind: mind,
      prediction: { role, expect, half_width: half === "" ? null : Number(half), ...(expect === "value" ? { value: Number(target) } : {}) },
    };
    if (a?.type === "set_control") body.value = a.kind === "level" ? value : Number(value);
    if (await act("plan", body)) setEdit(false);
  };
  const unit = numeric.find((s) => s.role === role)?.channels[0]?.unit ?? "";
  return (
    <section className="wb-step-panel">
      <h2>הצעת בדיקה</h2>
      <fieldset className="wb-fs"><legend>1 · איזו פעולה תבדוק את ההסבר? (אחת)</legend>
        {v.actions.tests.map((t) => (
          <label key={t.ref} className="wb-radio"><input type="radio" name="action" checked={ref === t.ref} onChange={() => { setRef(t.ref); setValue(""); }} /> {t.label}</label>
        ))}
        {a?.type === "set_control" && <ValuePicker a={a} value={value} onChange={setValue} />}
      </fieldset>
      <fieldset className="wb-fs"><legend>2 · מה נשאר קבוע?</legend>
        <div className="s2-chips">{v.signals.available.filter((s) => v.signals.chosen.includes(s.role) && s.role !== a?.role).map((s) => (
          <button key={s.role} type="button" className={`s2-cite ${hold.includes(s.role) ? "on" : ""}`} aria-pressed={hold.includes(s.role)}
            onClick={() => setHold((h) => (h.includes(s.role) ? h.filter((x) => x !== s.role) : [...h, s.role]))}>{hold.includes(s.role) ? "✓ " : ""}{s.name}</button>))}</div>
      </fieldset>
      <fieldset className="wb-fs"><legend>3 · מה אתם מצפים לראות?</legend>
        <label className="sm">באות
          <select value={role} onChange={(e) => setRole(e.target.value)}>{numeric.map((s) => <option key={s.role} value={s.role}>{s.name}</option>)}</select></label>
        <div className="s2-chips">
          {([["baseline", "יחזור לערך של הבסיס"], ["change", "יישאר כמו אחרי השינוי"], ["value", "ערך אחר"]] as const).map(([k, l]) => (
            <button key={k} type="button" className={`s2-cite ${expect === k ? "on" : ""}`} aria-pressed={expect === k} onClick={() => setExpect(k)}>{l}</button>))}
        </div>
        {expect === "value" && <label className="sm">הערך שתצפו לו ({unit})<input type="number" dir="ltr" step="any" value={target} onChange={(e) => setTarget(e.target.value)} /></label>}
        <label className="sm">טווח: פלוס־מינוס ({unit}). מה ייחשב ״תואם״?
          <input type="number" dir="ltr" step="any" min="0" value={half} onChange={(e) => setHalf(e.target.value)} /></label>
        <label className="sm">מה ישנה את דעתכם?
          <textarea rows={2} value={mind} onChange={(e) => setMind(e.target.value)} placeholder="אם … יישאר …, נחפש הסבר אחר" /></label>
      </fieldset>
      <button type="button" className="s2-go" disabled={busy || !ref} onClick={send}>הציגו כרטיס קבלה</button>
    </section>
  );
}

/** A test with an independent source: which instance, which saved moment, and a prediction before the reveal. */
function RevealPlan({ v, a, act, busy, onSent }: { v: FlowView; a: TestAction; act: Act; busy: boolean; onSent: () => void }) {
  const moments = v.records.moments.filter((m) => m.role !== "baseline");
  const [inst, setInst] = useState("");
  const [t, setT] = useState<number | null>(moments.length ? moments[moments.length - 1].t : null);
  const [text, setText] = useState("");
  const [expect, setExpect] = useState<"change" | "baseline" | "value">("baseline");
  const [target, setTarget] = useState("");
  const prefill = v.scaffolds.data.prefill_range;
  const [half, setHalf] = useState(prefill && a.role ? String(prefill[a.role] ?? "") : "");
  const [mind, setMind] = useState("");
  const unit = v.signals.available.find((s) => s.role === a.role)?.channels[0]?.unit ?? "";
  const send = async () => {
    if (await act("plan", { action: a.ref, instance: inst, t, change_mind: mind,
      prediction: { text, expect, half_width: half === "" ? null : Number(half), ...(expect === "value" ? { value: Number(target) } : {}) } })) onSent();
  };
  return (
    <section className="wb-step-panel">
      <h2>{a.label}</h2>
      <fieldset className="wb-fs"><legend>1 · איזה ערוץ תבדקו במקור העצמאי?</legend>
        <div className="s2-chips">{(a.instances ?? []).map((i) => (
          <button key={i.instance} type="button" className={`s2-cite ${inst === i.instance ? "on" : ""}`} aria-pressed={inst === i.instance} onClick={() => setInst(i.instance)}>
            {inst === i.instance ? "✓ " : ""}{i.name}</button>))}</div>
      </fieldset>
      <fieldset className="wb-fs"><legend>2 · באיזה רגע? (רגע ששמרתם בטבלה)</legend>
        <div className="s2-chips">{moments.map((m) => (
          <button key={m.t} type="button" className={`s2-cite ${t === m.t ? "on" : ""}`} aria-pressed={t === m.t} onClick={() => setT(m.t)}>
            {t === m.t ? "✓ " : ""}{m.label} · <span dir="ltr">{m.t.toFixed(1)}</span> ש׳</button>))}</div>
      </fieldset>
      <fieldset className="wb-fs"><legend>3 · לפני החשיפה: מה תצפו לראות?</legend>
        <textarea rows={2} value={text} onChange={(e) => setText(e.target.value)} placeholder="אם … נכון, המקור העצמאי יראה … באותו רגע" aria-label="התחזית במילים" />
        <div className="s2-chips">
          {([["change", "כמו הקריאה בעמדה ברגע הזה"], ["baseline", "כמו בבסיס"], ["value", "ערך אחר"]] as const).map(([k, l]) => (
            <button key={k} type="button" className={`s2-cite ${expect === k ? "on" : ""}`} aria-pressed={expect === k} onClick={() => setExpect(k)}>{l}</button>))}
        </div>
        {expect === "value" && <label className="sm">הערך שתצפו לו ({unit})<input type="number" dir="ltr" step="any" value={target} onChange={(e) => setTarget(e.target.value)} /></label>}
        <label className="sm">טווח: פלוס־מינוס ({unit}). מה ייחשב ״תואם״?
          <input type="number" dir="ltr" step="any" min="0" value={half} onChange={(e) => setHalf(e.target.value)} /></label>
        <label className="sm">מה ישנה את דעתכם?
          <textarea rows={2} value={mind} onChange={(e) => setMind(e.target.value)} placeholder="אם המקור העצמאי יראה …, נחזור להסבר אחר" /></label>
      </fieldset>
      <button type="button" className="s2-go" disabled={busy || !inst || t === null} onClick={send}>הציגו כרטיס בדיקה</button>
    </section>
  );
}

/** A test with the data record: a channel of the chosen signals, a saved moment, and the category predicted
 * before the record shows (measured at that moment, missing, measured earlier). */
function RecordPlan({ v, a, act, busy, onSent }: { v: FlowView; a: TestAction; act: Act; busy: boolean; onSent: () => void }) {
  const moments = v.records.moments.filter((m) => m.role !== "baseline");
  const channels = v.signals.available.filter((s) => v.signals.chosen.includes(s.role)).flatMap((s) => s.channels.filter((c) => c.kind === "continuous"));
  const [ch, setCh] = useState("");
  const [t, setT] = useState<number | null>(moments.length ? moments[moments.length - 1].t : null);
  const [expect, setExpect] = useState("");
  const [text, setText] = useState("");
  const [mind, setMind] = useState("");
  const send = async () => {
    if (await act("plan", { action: a.ref, channel: ch, t, change_mind: mind, prediction: { expect, text } })) onSent();
  };
  return (
    <section className="wb-step-panel">
      <h2>{a.label}</h2>
      <fieldset className="wb-fs"><legend>1 · באיזה ערוץ הקריאה נראתה לכם חשודה?</legend>
        <div className="s2-chips">{channels.map((c) => (
          <button key={c.key} type="button" className={`s2-cite ${ch === c.key ? "on" : ""}`} aria-pressed={ch === c.key} onClick={() => setCh(c.key)}>
            {ch === c.key ? "✓ " : ""}{c.name}</button>))}</div>
      </fieldset>
      <fieldset className="wb-fs"><legend>2 · באיזה רגע? (רגע ששמרתם בטבלה)</legend>
        <div className="s2-chips">{moments.map((m) => (
          <button key={m.t} type="button" className={`s2-cite ${t === m.t ? "on" : ""}`} aria-pressed={t === m.t} onClick={() => setT(m.t)}>
            {t === m.t ? "✓ " : ""}{m.label} · <span dir="ltr">{m.t.toFixed(1)}</span> ש׳</button>))}</div>
      </fieldset>
      <fieldset className="wb-fs"><legend>3 · לפני החשיפה: מה תראה הרשומה?</legend>
        <div className="s2-chips">{(a.categories ?? []).map((c) => (
          <button key={c.id} type="button" className={`s2-cite ${expect === c.id ? "on" : ""}`} aria-pressed={expect === c.id} onClick={() => setExpect(c.id)}>
            {expect === c.id ? "✓ " : ""}{c.name}</button>))}</div>
        <label className="sm">למה?
          <textarea rows={2} value={text} onChange={(e) => setText(e.target.value)} placeholder="אם … נכון, הרשומה תראה … ברגע הזה" /></label>
        <label className="sm">מה ישנה את דעתכם?
          <textarea rows={2} value={mind} onChange={(e) => setMind(e.target.value)} placeholder="אם הרשומה תראה …, נחזור להסבר אחר" /></label>
      </fieldset>
      <button type="button" className="s2-go" disabled={busy || !ch || t === null || !expect} onClick={send}>הציגו כרטיס בדיקה</button>
    </section>
  );
}

/** A measurement against a reference document: a saved row, a quantity, the entry that describes the same
 * quantity, and a prediction (below, near, above) before the value shows. */
function ReferencePlan({ v, a, act, busy, onSent }: { v: FlowView; a: TestAction; act: Act; busy: boolean; onSent: () => void }) {
  const rows = v.records.windows.filter((w, i, all) => all.findIndex((x) => x.role === w.role) === i);
  const numeric = v.signals.available.filter((s) => v.signals.chosen.includes(s.role) && s.channels[0]?.kind === "continuous");
  const done = v.records.references.map((r) => r.role);
  const [row, setRow] = useState(rows[rows.length - 1]?.role ?? "");
  const [role, setRole] = useState("");
  const [entry, setEntry] = useState("");
  const [expect, setExpect] = useState("");
  const [text, setText] = useState("");
  const [mind, setMind] = useState("");
  const send = async () => {
    if (await act("plan", { action: a.ref, row, role, entry, change_mind: mind, prediction: { expect, text } })) { setEntry(""); setExpect(""); onSent(); }
  };
  return (
    <section className="wb-step-panel">
      <h2>{a.label}{done.length ? ` · השוואה ${done.length + 1}` : ""}</h2>
      <fieldset className="wb-fs"><legend>1 · איזו שורה מהטבלה?</legend>
        <div className="s2-chips">{rows.map((w) => (
          <button key={w.role} type="button" className={`s2-cite ${row === w.role ? "on" : ""}`} aria-pressed={row === w.role} onClick={() => setRow(w.role)}>
            {row === w.role ? "✓ " : ""}{w.label}</button>))}</div>
      </fieldset>
      <fieldset className="wb-fs"><legend>2 · איזה גודל מהשורה?</legend>
        <div className="s2-chips">{numeric.map((s) => (
          <button key={s.role} type="button" className={`s2-cite ${role === s.role ? "on" : ""}`} aria-pressed={role === s.role} onClick={() => setRole(s.role)}>
            {role === s.role ? "✓ " : ""}{s.name} <small dir="ltr">{s.channels[0]?.unit}</small>{done.includes(s.role) ? " · הושווה" : ""}</button>))}</div>
      </fieldset>
      <fieldset className="wb-fs"><legend>3 · איזו שורה מהלוחית מתארת את אותו גודל?</legend>
        <div className="s2-chips">{(a.entries ?? []).map((e) => (
          <button key={e.id} type="button" className={`s2-cite ${entry === e.id ? "on" : ""}`} aria-pressed={entry === e.id} onClick={() => setEntry(e.id)}>
            {entry === e.id ? "✓ " : ""}{e.name} <small dir="ltr">{e.unit}</small></button>))}</div>
      </fieldset>
      <fieldset className="wb-fs"><legend>4 · לפני שהערך נחשף: מה תצפו?</legend>
        <div className="s2-chips">{Object.entries(v.reference_names ?? {}).map(([k, l]) => (
          <button key={k} type="button" className={`s2-cite ${expect === k ? "on" : ""}`} aria-pressed={expect === k} onClick={() => setExpect(k)}>{expect === k ? "✓ " : ""}{l}</button>))}</div>
        <label className="sm">למה?
          <textarea rows={2} value={text} onChange={(e) => setText(e.target.value)} placeholder="כי במדידה … ועל הלוחית …" /></label>
        <label className="sm">מה ישנה את דעתכם?
          <textarea rows={2} value={mind} onChange={(e) => setMind(e.target.value)} placeholder="אם היחס יהיה …" /></label>
      </fieldset>
      <button type="button" className="s2-go" disabled={busy || !row || !role || !entry || !expect} onClick={send}>הציגו כרטיס השוואה</button>
    </section>
  );
}

/** The next run of the exercise: a direction (up, down, same) predicted for each chosen quantity first. */
function RunsPlan({ v, a, act, busy, onSent }: { v: FlowView; a: TestAction; act: Act; busy: boolean; onSent: () => void }) {
  const numeric = v.signals.available.filter((s) => v.signals.chosen.includes(s.role) && s.channels[0]?.kind === "continuous");
  const [dirs, setDirs] = useState<Record<string, string>>({});
  const [text, setText] = useState("");
  const [mind, setMind] = useState("");
  const names = v.directions ?? {};
  const send = async () => {
    if (await act("plan", { action: a.ref, change_mind: mind, prediction: { directions: dirs, text } })) onSent();
  };
  return (
    <section className="wb-step-panel">
      <h2>{a.label}</h2>
      {a.text && <p className="sm">▶ {a.text}</p>}
      <fieldset className="wb-fs"><legend>1 · לכל גודל: מה תצפו לראות לעומת הרצה א׳? (לפחות שניים)</legend>
        {numeric.map((s) => (
          <div key={s.role} className="wb-dir-row">
            <span className="wb-dir-name">{s.name}</span>
            <span className="s2-chips">{Object.entries(names).map(([k, l]) => (
              <button key={k} type="button" className={`s2-cite ${dirs[s.role] === k ? "on" : ""}`} aria-pressed={dirs[s.role] === k}
                onClick={() => setDirs((d) => { const n = { ...d }; if (n[s.role] === k) delete n[s.role]; else n[s.role] = k; return n; })}>
                {dirs[s.role] === k ? "✓ " : ""}{l}</button>))}</span>
          </div>
        ))}
      </fieldset>
      <fieldset className="wb-fs"><legend>2 · למה, ומה ישנה את דעתכם?</legend>
        <label className="sm">למה?
          <textarea rows={2} value={text} onChange={(e) => setText(e.target.value)} placeholder="אם בהרצה ב׳ … , אז …" /></label>
        <label className="sm">מה ישנה את דעתכם?
          <textarea rows={2} value={mind} onChange={(e) => setMind(e.target.value)} placeholder="אם … ישתנה בכיוון אחר …" /></label>
      </fieldset>
      <button type="button" className="s2-go" disabled={busy || Object.keys(dirs).length < 2} onClick={send}>הציגו כרטיס קבלה</button>
    </section>
  );
}

/** A series of one control: its values (at least three), what stays constant, and the quantity measured at
 * each point. The shape was predicted already; here the group says what would change its mind. */
function SeriesPlan({ v, a, act, busy, onSent }: { v: FlowView; a: TestAction; act: Act; busy: boolean; onSent: () => void }) {
  const [vals, setVals] = useState<string[]>(["", "", ""]);
  const [hold, setHold] = useState<string[]>([]);
  const numeric = v.signals.available.filter((s) => v.signals.chosen.includes(s.role) && s.role !== a.role && s.channels[0]?.kind === "continuous");
  const [role, setRole] = useState<string>(numeric[0]?.role ?? "");
  const [mind, setMind] = useState("");
  const [text, setText] = useState("");
  const send = async () => {
    if (await act("plan", { action: a.ref, values: vals.filter((x) => x.trim() !== "").map(Number), hold, change_mind: mind, prediction: { role, text } })) onSent();
  };
  return (
    <section className="wb-step-panel">
      <h2>{a.label}</h2>
      <fieldset className="wb-fs"><legend>1 · אילו ערכים? (לפחות שלושה, {a.range?.[0]}–{a.range?.[1]} {a.unit})</legend>
        <div className="wb-values">
          {vals.map((x, i) => (
            <input key={i} type="number" dir="ltr" aria-label={`ערך ${i + 1}`} min={a.range?.[0]} max={a.range?.[1]} step={a.step ?? "any"} value={x}
              onChange={(e) => setVals((xs) => xs.map((y, j) => (j === i ? e.target.value : y)))} />))}
          {vals.length < 8 && <button type="button" className="s2-ghost sm" onClick={() => setVals([...vals, ""])}>+ ערך</button>}
        </div>
      </fieldset>
      <fieldset className="wb-fs"><legend>2 · מה נשאר קבוע בכל הנקודות?</legend>
        <div className="s2-chips">{v.signals.available.filter((s) => v.signals.chosen.includes(s.role) && s.role !== a.role && s.role !== role).map((s) => (
          <button key={s.role} type="button" className={`s2-cite ${hold.includes(s.role) ? "on" : ""}`} aria-pressed={hold.includes(s.role)}
            onClick={() => setHold((h) => (h.includes(s.role) ? h.filter((x) => x !== s.role) : [...h, s.role]))}>{hold.includes(s.role) ? "✓ " : ""}{s.name}</button>))}</div>
      </fieldset>
      <fieldset className="wb-fs"><legend>3 · מה תמדדו בכל נקודה?</legend>
        <div className="s2-chips">{numeric.map((s) => (
          <button key={s.role} type="button" className={`s2-cite ${role === s.role ? "on" : ""}`} aria-pressed={role === s.role} onClick={() => { setRole(s.role); setHold((h) => h.filter((x) => x !== s.role)); }}>
            {role === s.role ? "✓ " : ""}{s.name}</button>))}</div>
        <label className="sm">מה תבדקו בגרף?
          <textarea rows={2} value={text} onChange={(e) => setText(e.target.value)} placeholder="נבדוק אם הנקודות מסתדרות ב…" /></label>
        <label className="sm">מה ישנה את דעתכם על הצורה שחזיתם?
          <textarea rows={2} value={mind} onChange={(e) => setMind(e.target.value)} placeholder="אם הנקודות …" /></label>
      </fieldset>
      <button type="button" className="s2-go" disabled={busy || !role} onClick={send}>הציגו כרטיס קבלה</button>
    </section>
  );
}

/** The same independent source at another saved moment, with a prediction first (archetype of a measurement fault). */
function RecheckPanel({ v, act, busy }: { v: FlowView; act: Act; busy: boolean }) {
  const checked = v.records.reveals.map((r) => r.t);
  const moments = v.records.moments.filter((m) => m.role !== "baseline" && !checked.some((c) => Math.abs(c - m.t) < 1));
  const [t, setT] = useState<number | null>(null);
  const [text, setText] = useState("");
  const [expect, setExpect] = useState("");
  if (!v.records.reveals.length) return null;
  const cats = v.records.reveals[0].categories;
  const record = !!v.records.reveals[0].record && !!cats;
  return (
    <section className="wb-step-panel">
      <h2>{record ? `בדיקה חוזרת ב${v.records.reveals[0].name}` : "בדיקה חוזרת במקור העצמאי"}</h2>
      {!moments.length ? <p className="muted sm">שמרו קודם שורה ברגע אחר (הקישו על הגרף ושמרו).</p> : (
        <div className="s2-chips">{moments.map((m) => (
          <button key={m.t} type="button" className={`s2-cite ${t === m.t ? "on" : ""}`} aria-pressed={t === m.t} onClick={() => setT(m.t)}>
            {t === m.t ? "✓ " : ""}{m.label} · <span dir="ltr">{m.t.toFixed(1)}</span> ש׳</button>))}</div>
      )}
      <label className="sm">מה תצפו לראות ברגע הזה?
        <textarea rows={2} value={text} onChange={(e) => setText(e.target.value)} placeholder="אם הפער נמשך, …" /></label>
      {record && <div className="s2-chips" aria-label="מה תראה הרשומה">{cats!.map((c) => (
        <button key={c.id} type="button" className={`s2-cite ${expect === c.id ? "on" : ""}`} aria-pressed={expect === c.id} onClick={() => setExpect(c.id)}>
          {expect === c.id ? "✓ " : ""}{c.name}</button>))}</div>}
      <button type="button" className="s2-go" disabled={busy || t === null || !text.trim() || (record && !expect)}
        onClick={async () => { if (await act("recheck", { t, text, ...(record ? { expect } : {}) })) { setT(null); setText(""); setExpect(""); } }}>{record ? "חשפו את הרשומה" : "חשפו את הקריאה"}</button>
    </section>
  );
}

function VerdictPanel({ v, act, busy }: { v: FlowView; act: Act; busy: boolean }) {
  const vd = v.records.verdict;
  if (!vd) return null;
  const icon = vd.verdict === "matches" ? "✓" : vd.verdict === "not_yet" ? "◐" : "✗";
  return (
    <section className={`wb-step-panel wb-verdict ${vd.verdict}`}>
      <h2>{icon} {vd.text}</h2>
      <ul className="wb-card-list">{vd.checks.map((c, i) => <li key={i}>{c.ok ? "✓" : "✗"} {c.text}</li>)}</ul>
      {vd.verdict !== "matches" && (
        <div className="s2-pair">
          <span className="sm muted">מה עכשיו?</span>
          {v.actions.loops.includes("verify") && <span className="sm">בחרו חלון חדש בגרף ושמרו שוב, או:</span>}
          {v.actions.loops.includes("test") && <button type="button" className="s2-ghost" disabled={busy} onClick={() => act("loop", { to: "test" })}>בדיקה נוספת</button>}
          {v.actions.loops.includes("hypothesize") && <button type="button" className="s2-ghost" disabled={busy} onClick={() => act("loop", { to: "hypothesize" })}>עדכון ההשערה</button>}
        </div>
      )}
    </section>
  );
}

function ConcludePanel({ v, act, busy }: { v: FlowView; act: Act; busy: boolean }) {
  const [text, setText] = useState(v.records.conclusion?.text ?? "");
  const [rows, setRows] = useState<string[]>(v.records.conclusion?.rows ?? []);
  const [tr, setTr] = useState("");
  const done = !!v.records.conclusion?.ok;
  const units = useMemo(() => (text.match(/\d[\d.,]*\s*(\S+)/g) ?? []).length, [text]);
  if (done) {
    return (
      <section className="wb-step-panel">
        <h2>שאלת העברה</h2>
        <p>{v.actions.transfer_question}</p>
        <textarea rows={3} value={tr} onChange={(e) => setTr(e.target.value)} />
        <button type="button" className="s2-go" disabled={busy || !tr.trim()} onClick={() => act("transfer", { text: tr })}>שלחו תשובה</button>
      </section>
    );
  }
  return (
    <section className="wb-step-panel">
      <h2>מסקנה</h2>
      {v.scaffolds.data.starters?.conclude && (
        <div className="wb-bank"><span className="muted sm">💡 פתיחי משפט:</span>{v.scaffolds.data.starters.conclude.map((st) => (
          <button key={st} type="button" className="s2-cite sm" onClick={() => setText((t) => `${t}${t ? " " : ""}${st}`)}>{st}</button>))}</div>
      )}
      <textarea rows={3} value={text} onChange={(e) => setText(e.target.value)} placeholder="ב… הערך עלה מ… ל… כש… . כשהחזרנו … הוא חזר ל… . לכן …" />
      <div className="sm">על אילו שורות בטבלה המסקנה נשענת?</div>
      <div className="s2-chips">{[...v.records.table, ...(v.records.reveals.length ? [{ role: "reveal", label: v.records.reveals[0].record ? v.records.reveals[0].name : "מקור עצמאי" }] : []),
        ...(v.records.references.length ? [{ role: "reference", label: `השוואה ל${v.records.references[0].doc}` }] : [])]
        .map((r) => (r.role === "series" ? { role: r.role, label: "נקודות הסדרה" } : r))
        .filter((r, i, all) => all.findIndex((x) => x.role === r.role) === i).map((r) => (
        <button key={r.role} type="button" className={`s2-cite ${rows.includes(r.role) ? "on" : ""}`} aria-pressed={rows.includes(r.role)}
          onClick={() => setRows((x) => (x.includes(r.role) ? x.filter((y) => y !== r.role) : [...x, r.role]))}>{rows.includes(r.role) ? "✓ " : ""}{r.label}</button>))}</div>
      <div className="muted sm">מספרים במסקנה: {units} · שורות: {rows.length}</div>
      <button type="button" className="s2-go" disabled={busy || !text.trim()} onClick={() => act("conclude", { text, rows })}>שמרו מסקנה</button>
    </section>
  );
}

function EndOpen({ act }: { act: Act }) {
  const [open, setOpen] = useState(false);
  const [missing, setMissing] = useState("");
  if (!open) return <button type="button" className="s2-link sm" onClick={() => setOpen(true)}>לסיים עם מידע חסר</button>;
  return (
    <div className="wb-endopen">
      <label className="sm">מה חסר כדי להכריע? איזו מדידה או קריאה?
        <textarea rows={2} value={missing} onChange={(e) => setMissing(e.target.value)} /></label>
      <button type="button" className="s2-ghost sm" disabled={!missing.trim()} onClick={() => act("end_open", { missing })}>העבירו למורה</button>
    </div>
  );
}

function Ended({ v, act }: { v: FlowView; act: Act }) {
  return (
    <section className="wb-step-panel wb-ended">
      <h2>{v.ended === "done" ? "✓ התרגיל הושלם" : "הממצא הועבר למורה"}</h2>
      {v.records.predictions.length > 0 && <p className="sm"><b>התחזית שכתבתם:</b> {v.records.predictions[v.records.predictions.length - 1].text}</p>}
      {v.records.plan && <p className="sm"><b>הבדיקה שבחרתם:</b> {v.records.plan.action.label}</p>}
      {v.records.verdict && <p className="sm"><b>התוצאה:</b> {v.records.verdict.text}</p>}
      {v.records.conclusion && <p className="sm"><b>המסקנה:</b> {v.records.conclusion.text}</p>}
      {v.records.transfer && <p className="sm"><b>שאלת ההעברה:</b> {v.records.transfer.text}</p>}
      {v.summary && (
        <div className="s2-panel s2-reflect wb-summary" aria-label="הסיכום האישי שלכם">
          <div className="muted">הסיכום האישי שלכם</div>
          {v.summary.new.length > 0 && <div className="wb-new">{v.summary.new.map((t) => <span key={t} className="wb-new-chip">✦ חדש: {t}</span>)}</div>}
          <p><b>מה עשיתם טוב:</b> {v.summary.did_well}</p>
          <p><b>לפעם הבאה:</b> {v.summary.improve}</p>
          <p><b>שאלה למחשבה:</b> {v.summary.reflect_question}</p>
        </div>
      )}
      <Extension v={v} act={act} />
    </section>
  );
}

/** Plan L10: an optional number to work out after the exercise. The right answer is never shown. */
function Extension({ v, act }: { v: FlowView; act: Act }) {
  const e = v.extension;
  const [val, setVal] = useState("");
  if (!e) return null;
  const a = e.answered;
  const num = Number(val.replace(",", "."));
  const tries = (n: number) => (n === 1 ? "נשאר ניסיון אחד" : `נשארו ${n} ניסיונות`);
  return (
    <div className="s2-panel wb-ext" aria-label="שאלת הרחבה">
      <div className="muted">שאלת הרחבה (לא חובה)</div>
      <b>{e.question}</b>
      {a && (
        <p className={`note ${a.correct ? "ok" : "warn"}`} role="status">
          {a.correct ? "נכון! חישבתם נכון."
            : a.left ? `יצא לכם ${a.value}${e.unit}. בדקו את החישוב ונסו שוב (${tries(a.left)}).`
            : `יצא לכם ${a.value}${e.unit}. נגמרו הניסיונות: שאלו את המורה איך מחשבים.`}
        </p>
      )}
      {!a?.correct && (a?.left ?? 1) > 0 && (
        <div className="wb-ext-row">
          <label htmlFor="wb-ext">התשובה שלכם{e.unit ? ` (${e.unit})` : ""}:</label>
          <input id="wb-ext" inputMode="decimal" dir="ltr" value={val} placeholder="0.0"
                 onChange={(ev) => setVal(ev.target.value.replace(/[^\d.,-]/g, ""))} />
          <button type="button" className="secondary auto" disabled={!val.trim() || Number.isNaN(num)}
                  onClick={async () => { if (await act("extension", { value: num })) setVal(""); }}>בדקו</button>
        </div>
      )}
    </div>
  );
}

export type { SignalInfo };

/** Before the run: the group sets the station to the starting point and writes what each display shows;
 * the teacher checks it at the station and approves (decision of Dec 2026). */
function StationSetup({ s, act, busy, refused }: { s: NonNullable<FlowView["station_setup"]>; act: Act; busy: boolean; refused: string[] | null }) {
  const [val, setVal] = useState<Record<string, string>>(() => Object.fromEntries(s.items.map((i) => [i.id, i.value == null ? "" : String(i.value)])));
  if (s.sent) return (
    <main className="wb-brief wb-setup" aria-label="הכנת העמדה">
      <h2>העמדה נשלחה לאישור המורה</h2>
      <p>המורה יגיע/תגיע לעמדה, יבדוק/תבדוק את ההגדרה ויאשר/תאשר. בינתיים אל תשנו דבר בעמדה.</p>
      <ol>{s.items.map((i) => <li key={i.id}><div><b>{i.display}</b> · {i.name}: <span dir="ltr">{i.value} {i.unit}</span> {i.match ? "✓" : "· לא תואם"}</div></li>)}</ol>
    </main>
  );
  return (
    <main className="wb-brief wb-setup" aria-label="הכנת העמדה">
      <h2>לפני שמתחילים: מכינים את העמדה</h2>
      <p className="muted">כוונו את העמדה לערכים שבכל שורה, ואז כתבו מה מראה הצג. כשהכול מוכן, שלחו למורה לאישור.</p>
      {s.returned && <div className="note warn sm" role="alert">המורה ביקש/ה לבדוק שוב: {s.returned}</div>}
      <ol>{s.items.map((i) => {
        const n = parseFloat((val[i.id] ?? "").replace(",", "."));
        const ok = !isNaN(n) && Math.abs(n - i.expected) <= i.tolerance + 1e-9;
        return (
          <li key={i.id}><div className="wb-setup-row">
            <div><b>{i.display}</b> · {i.name}{i.what ? ` (${i.what})` : ""}
              <div className="muted sm">צריך להראות: <span dir="ltr">{i.approx ? "≈ " : ""}{i.expected} {i.unit}</span></div>
              {i.info && <div className="muted sm">{i.info}</div>}</div>
            <label className="wb-setup-in"><span className="sm">מה מראה הצג?</span>
              <input inputMode="decimal" dir="ltr" value={val[i.id] ?? ""} onChange={(e) => setVal({ ...val, [i.id]: e.target.value })} aria-label={`מה מראה ${i.display}`} />
              {val[i.id] && <span className={`sm ${ok ? "" : "warn"}`}>{ok ? "✓ תואם" : "לא תואם, בדקו את ההגדרה"}</span>}</label>
          </div></li>);
      })}</ol>
      <button className="primary big" disabled={busy || s.items.some((i) => !(val[i.id] ?? "").trim())} onClick={() => act("station_ready", { readings: val })}>העמדה מוכנה, שולחים למורה</button>
      <p className="muted sm">משהו לא מסתדר? אפשר לשלוח גם כשלא הכול תואם, והמורה יעזור/תעזור.</p>
      {refused && <div className="note warn sm" role="alert">{refused.join(" · ")}</div>}
    </main>
  );
}
