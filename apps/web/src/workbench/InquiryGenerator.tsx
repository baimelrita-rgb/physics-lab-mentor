// "Create a new exercise" (docs/22, section 5; docs/23, stage 6): archetype × station × control × level.
// The proposal shows what the group will see, the scenario and the key for the teacher, and the report
// of the validators; only a proposal that passed every check enters the library (as a draft).
import { useCallback, useEffect, useState } from "react";

type Options = {
  archetypes: { id: string; title: string; question: string }[];
  stations: { id: string; title: string; role_names: Record<string, string>; controls: { key: string; label: string; labels?: Record<string, string> }[] }[];
  levels: { id: string; label: string }[];
};
type Proposal = {
  id: string;
  exercise: { id: string; title: string; station: string; signals: { required: string[]; suggested: string[] }; texts: { task: string };
              key: { cause: string; control: string; conclusion: string } };
  scenario: { initial: Record<string, unknown>; events: { set?: Record<string, unknown>; log?: string }[] };
  report: { check: string; ok: boolean; detail: string }[];
};

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const r = await fetch(`/api/teacher/generator2${path}`, { method, headers: body ? { "Content-Type": "application/json" } : undefined, body: body ? JSON.stringify(body) : undefined });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof j?.detail === "string" ? j.detail : "שגיאה");
  return j as T;
}

export function InquiryGenerator({ onAdded }: { onAdded?: (id: string) => void }) {
  const [opts, setOpts] = useState<Options | null>(null);
  const [list, setList] = useState<Proposal[]>([]);
  const [arch, setArch] = useState(""); const [station, setStation] = useState(""); const [control, setControl] = useState(""); const [level, setLevel] = useState("");
  const [err, setErr] = useState<string | null>(null); const [busy, setBusy] = useState(false); const [added, setAdded] = useState<string | null>(null);
  const load = useCallback(() => call<Proposal[]>("GET", "/proposals").then(setList), []);
  useEffect(() => {
    call<Options>("GET", "/options").then((o) => { setOpts(o); setArch(o.archetypes[0]?.id ?? ""); setStation(o.stations[0]?.id ?? ""); setControl(o.stations[0]?.controls[0]?.key ?? ""); });
    load();
  }, [load]);
  if (!opts) return <div className="t-wrap"><p className="muted">טוען…</p></div>;
  const st = opts.stations.find((s) => s.id === station);
  const make = async () => {
    setBusy(true); setErr(null);
    try { await call("POST", "", { archetype: arch, station, control, level: level || null }); await load(); } catch (e) { setErr((e as Error).message); }
    finally { setBusy(false); }
  };
  return (
    <div className="t-wrap">
      <section className="panel t-section">
        <div className="t-h">ניסוי חקר חדש</div>
        <p className="muted sm">בוחרים סוג ניסוי, עמדה, מה ישתנה ורמה. המערכת בונה תרחיש, טקסטים לתלמידים ומפתח למורה, ובודקת שקבוצה מדומה מצליחה לפתור אותו ושהוא לא חושף את התשובה.</p>
        <div className="gen2-form">
          <label>סוג ניסוי<select value={arch} onChange={(e) => setArch(e.target.value)}>{opts.archetypes.map((a) => <option key={a.id} value={a.id}>{a.title}</option>)}</select></label>
          <label>עמדה<select value={station} onChange={(e) => { setStation(e.target.value); setControl(opts.stations.find((s) => s.id === e.target.value)?.controls[0]?.key ?? ""); }}>
            {opts.stations.map((s) => <option key={s.id} value={s.id}>{s.title}</option>)}</select></label>
          <label>מה ישתנה בתרחיש<select value={control} onChange={(e) => setControl(e.target.value)}>{st?.controls.map((c) => <option key={c.key} value={c.key}>{c.label}</option>)}</select></label>
          <label>רמה<select value={level} onChange={(e) => setLevel(e.target.value)}><option value="">ללא</option>{opts.levels.map((l) => <option key={l.id} value={l.id}>{l.label}</option>)}</select></label>
          <button type="button" className="primary" disabled={busy || !arch || !station} onClick={make}>{busy ? "בונה ובודק…" : "צרו הצעה"}</button>
        </div>
        {err && <div className="note warn" role="alert">{err}</div>}
        {added && <div className="note ok" role="status">✓ התרגיל {added} נוסף לספרייה כטיוטה. אפשר לבחור אותו בהכנת שיעור.</div>}
      </section>
      {list.map((p) => <ProposalView key={p.id} p={p} names={opts.stations.find((s) => s.id === p.exercise.station)?.role_names ?? {}}
        controls={Object.fromEntries((opts.stations.find((s) => s.id === p.exercise.station)?.controls ?? []).map((c) => [c.key, c]))}
        onDone={async (id) => { setAdded(id); await load(); onAdded?.(id); }} onDrop={load} />)}
    </div>
  );
}

function ProposalView({ p, names, controls, onDone, onDrop }: { p: Proposal; names: Record<string, string>; controls: Record<string, { label: string; labels?: Record<string, string> }>; onDone: (id: string) => void; onDrop: () => void }) {
  const ok = p.report.every((r) => r.ok);
  const [err, setErr] = useState<string | null>(null);
  const n = (r: string) => names[r] ?? r;
  const cv = ([k, v]: [string, unknown]) => `${controls[k]?.label ?? k}: ${controls[k]?.labels?.[String(v)] ?? v}`;
  return (
    <section className="panel t-section gen2-prop">
      <div className="t-head-row"><div className="t-h">{p.exercise.title}</div><span className={`chip ${ok ? "okc" : "draft"}`}>{ok ? "עבר את כל הבדיקות" : "לא עבר"}</span></div>
      <div className="gen2-grid">
        <div>
          <div className="muted sm">מה הקבוצה רואה</div>
          <p>{p.exercise.texts.task}</p>
          <p className="sm"><b>אותות חובה:</b> {p.exercise.signals.required.map(n).join(", ")} · <b>מוצעים:</b> {p.exercise.signals.suggested.map(n).join(", ")}</p>
        </div>
        <div>
          <div className="muted sm">למורה בלבד</div>
          <p className="sm"><b>התרחיש:</b> {Object.entries(p.scenario.initial).map(cv).join(", ")} ← אחרי מדידת הבסיס: {p.scenario.events.map((e) => Object.entries(e.set ?? {}).map(cv).join(", ")).join("; ")}</p>
          <p className="sm"><b>במפתח:</b> {p.exercise.key.conclusion}</p>
        </div>
      </div>
      <ul className="gen2-report">{p.report.map((r) => <li key={r.check} className={r.ok ? "ok" : "bad"}>{r.ok ? "✓" : "✗"} {r.check}{r.detail ? ` · ${r.detail}` : ""}</li>)}</ul>
      {err && <div className="note warn">{err}</div>}
      <div className="s2-pair">
        <button type="button" className="primary" disabled={!ok} onClick={async () => { try { const r = await call<{ exercise_id: string }>("POST", `/${p.id}/accept`); onDone(r.exercise_id); } catch (e) { setErr((e as Error).message); } }}>הוספה לספרייה (כטיוטה)</button>
        <button type="button" className="secondary auto" onClick={async () => { await call("DELETE", `/${p.id}`); onDrop(); }}>מחיקה</button>
      </div>
    </section>
  );
}
