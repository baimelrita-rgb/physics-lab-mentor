import { InquiryGenerator } from "./workbench/InquiryGenerator";
import { useCallback, useEffect, useMemo, useState } from "react";
import { ApiError, authApi, teacherApi, type ContentDoc, type ContentField, type ContentItem, type GeneratorHome, type Me, type Proposal } from "./api";
import { TeacherHeader } from "./Teacher";

type Values = Record<string, unknown>;
const STATUS: Record<string, [string, string]> = { approved: ["תוכן מאושר", "okc"], draft: ["טיוטה", "draft"] };

/** Round 2, 6.3: two-step approval, switched on by the coordinator. */
function ReviewSetting() {
  const [r, setR] = useState<{ review: boolean; can_set?: boolean } | null>(null);
  useEffect(() => { teacherApi.review().then(setR).catch(() => {}); }, []);
  if (!r) return null;
  return (
    <div className="note sm">
      {r.review ? "אישור בשני שלבים פעיל: שינוי של מורה ממתין לאישור הרכז/ת, ורק אז מגיע לתלמידים."
        : "שינוי שנשמר פעיל מיד לתלמידים, ומסומן כטיוטה עד אישור."}
      {r.can_set && <div><label><input type="checkbox" checked={r.review} onChange={async (e) => setR({ ...r, ...(await teacherApi.setReview(e.target.checked)) })} /> אישור רכז/ת לפני שינוי מגיע לתלמידים</label></div>}
    </div>
  );
}

export function ContentTab() {
  const [list, setList] = useState<ContentItem[]>([]);
  const [cur, setCur] = useState<string | null>(new URLSearchParams(location.search).get("ex"));
  const initialView = new URLSearchParams(location.search).get("view");
  const [view, setView] = useState<"edit" | "generate" | "inquiry">(initialView === "generate" ? "generate" : initialView === "inquiry" ? "inquiry" : "edit");
  const loadList = useCallback(() => teacherApi.contentList().then((l) => { setList(l); setCur((c) => c ?? l[0]?.id ?? null); }), []);
  useEffect(() => { loadList(); }, [loadList]);
  return (
    <div className="t-page">
      <TeacherHeader tab="content" />
      <div className="t-wrap ct-modes">
        <div className="cn-tabs" role="tablist">
          <a role="tab" className={view === "edit" ? "cur" : ""} href="?view=edit" onClick={(e) => { e.preventDefault(); setView("edit"); }}>עריכת תרגילים</a>
          <a role="tab" className={view === "generate" ? "cur" : ""} href="?view=generate" onClick={(e) => { e.preventDefault(); setView("generate"); }}>מחולל תרגילים מהקלטות</a>
          <a role="tab" className={view === "inquiry" ? "cur" : ""} href="?view=inquiry" onClick={(e) => { e.preventDefault(); setView("inquiry"); }}>מחולל ניסויי חקר</a>
        </div>
      </div>
      {view === "inquiry" ? <InquiryGenerator /> : view === "generate" ? <Generator onAdded={(eid) => { loadList(); setCur(eid); setView("edit"); }} /> :
      <div className="t-wrap ct-layout">
        <nav className="panel t-section ct-list" aria-label="תרגילים">
          <div className="t-h">תרגילים</div>
          {list.map((e) => (
            <button key={e.id} className={`ct-item ${cur === e.id ? "cur" : ""}`} onClick={() => setCur(e.id)} aria-current={cur === e.id}>
              <b>{e.number} · {e.title}</b>
              <span className="ct-tags">
                <span className={`chip ${STATUS[e.status][1]} sm-chip`}>{STATUS[e.status][0]}</span>
                {e.errors > 0 && <span className="ct-err-n">{e.errors} לתיקון</span>}
                {e.edited && <span className="muted sm">נערך כאן</span>}
              </span>
            </button>
          ))}
          <a className="secondary auto link-btn ct-export" href="/api/teacher/content/export.yaml">ייצוא קובץ שינויים (למנהל המערכת)</a>
          <ReviewSetting />
          <p className="muted sm">מנהל המערכת יכול לייצא את השינויים לקובץ שמעדכן את המאגר.</p>
        </nav>
        {cur && <Editor key={cur} id={cur} onChanged={loadList} />}
      </div>}
    </div>
  );
}

/* Exercise generator (architecture doc): label -> structure in code -> texts via the AI gateway ->
   validators -> proposal. The teacher adds a proposal that passed every check to the library. */
function Generator({ onAdded }: { onAdded: (eid: string) => void }) {
  const [home, setHome] = useState<GeneratorHome | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [sel, setSel] = useState<string | null>(null);
  const load = useCallback(() => teacherApi.generator().then((h) => { setHome(h); return h; }), []);
  useEffect(() => { load(); }, [load]);
  if (!home) return <div className="loading">טוען…</div>;
  const newest = (ps: Proposal[], label?: string) =>
    [...ps].filter((p) => !label || p.label === label).sort((a, b) => b.created.localeCompare(a.created))[0]?.id ?? null;
  const run = async (rid: string) => {
    setBusy(rid); setErr(null);
    try { await teacherApi.generate(rid); const h = await load(); setSel(newest(h.proposals, rid)); }
    catch (e) { setErr(e instanceof ApiError ? e.message : "שגיאה"); }
    setBusy(null);
  };
  const shown = home.proposals.find((p) => p.id === sel) ?? home.proposals.find((p) => p.id === newest(home.proposals)) ?? null;
  return (
    <div className="t-wrap">
      {/* Owner's test: the generator read as one long column. Now the steps are named, the recordings
          sit on one side and the proposal on the other, side by side. */}
      <ol className="gen-steps" aria-label="שלבי המחולל">
        <li className={!shown ? "cur" : ""}><b>1</b> בוחרים הקלטה ולוחצים ״יצירת תרגיל״</li>
        <li className={shown && !shown.ok ? "cur" : ""}><b>2</b> בודקים את ההצעה: מה התלמידים יראו, ואם כל הבדיקות עברו</li>
        <li className={shown?.ok ? "cur" : ""}><b>3</b> ״הוספה לספרייה״: התרגיל נכנס כטיוטה</li>
        <li><b>4</b> בלשונית ״עריכת תרגילים״ מתקנים טקסט אם צריך ומאשרים</li>
      </ol>
      <div className="gen-layout">
        <section className="panel t-section gen-side" aria-label="הקלטות">
          <div className="t-head-row">
            <div className="t-h">1 · הקלטות</div>
            <span className={`chip ${home.provider === "claude" ? "okc" : "draft"}`}>
              ניסוח: {home.provider === "claude" ? "Claude" : home.provider === "simulated" ? "תשובות מאושרות" : "כבוי"}</span>
          </div>
          <p className="muted sm">מכל הקלטה המחולל בונה תרגיל: רגע העצירה, חלונות הזמן והראיות נקבעים לפי מה שקרה בהקלטה, והטקסטים לתלמיד נכתבים ונבדקים.</p>
          <div className="gen-recs">
            {home.labels.map((l) => {
              const mine = home.proposals.filter((p) => p.label === l.id);
              return (
                <article key={l.id} className={`gen-rec ${shown?.label === l.id ? "cur" : ""}`}>
                  <div className="gen-rec-top">
                    <b>{l.cause_label}</b>
                    {l.used_by.length ? <span className="muted sm">בשימוש: {l.used_by.join(", ")}</span> : <span className="chip okc sm-chip">לא בשימוש</span>}
                  </div>
                  <div className="muted sm">{l.station}</div>
                  <div className="gen-rec-actions">
                    <button className="primary" disabled={!!busy} onClick={() => run(l.id)}>{busy === l.id ? "יוצר…" : "יצירת תרגיל"}</button>
                    {mine.length > 0 && (
                      <button className="secondary auto" onClick={() => setSel(newest(mine))}>
                        {shown?.label === l.id ? "מוצגת" : `הצגת ההצעה${mine.length > 1 ? ` (${mine.length})` : ""}`}</button>
                    )}
                  </div>
                </article>
              );
            })}
          </div>
          {err && <div className="note warn">{err}</div>}
        </section>
        <div className="gen-main">
          {shown
            ? <ProposalCard key={shown.id} p={shown} onChange={() => { setSel(null); load(); }} onAdded={onAdded} />
            : <section className="panel t-section gen-empty"><div className="t-h">2 · ההצעה תופיע כאן</div>
                <p className="muted">בחרו הקלטה מהרשימה ולחצו ״יצירת תרגיל״. אחרי כמה שניות תופיע כאן ההצעה: מה התלמידים יראו בכל שלב, ובדיקות האיכות שלה.</p></section>}
        </div>
      </div>
    </div>
  );
}

function ProposalCard({ p, onChange, onAdded }: { p: Proposal; onChange: () => void; onAdded: (eid: string) => void }) {
  const [err, setErr] = useState<string | null>(null);
  return (
    <section className={`panel t-section gen-prop ${p.ok ? "ok" : "bad"}`} aria-label={`הצעה ${p.title}`}>
      <div className="t-head-row">
        <div><div className="t-h">2 · ההצעה: {p.title}</div>
          <div className="muted sm">נוסח ב־{p.provider === "claude" ? "Claude" : "תשובות מאושרות"} · {p.created.replace("T", " ").slice(0, 16)}</div></div>
        <div className="ct-actions">
          <button className="secondary auto" onClick={async () => { await teacherApi.dropProposal(p.id); onChange(); }}>מחיקה</button>
          <button className="primary" disabled={!p.ok} title={p.ok ? "" : "יש בדיקה שלא עברה"}
                  onClick={async () => { try { onAdded((await teacherApi.addProposal(p.id)).exercise_id); } catch (e) { setErr(e instanceof ApiError ? e.message : "שגיאה"); } }}>
            3 · הוספה לספרייה (כטיוטה)</button>
        </div>
      </div>
      <ul className="gen-checks">
        {p.checks.map((c) => <li key={c.id} className={c.ok ? "ok" : "bad"}><b>{c.ok ? "✓" : "✗"} {c.title}</b> <span className="muted">{c.detail}</span></li>)}
      </ul>
      <div className="gen-cols one">
        <div>
          <div className="t-h sm2">מה התלמידים רואים</div>
          <div className="pv-tab">
            <p>{p.student.goal}</p>
            <div className="pv-q">שאלת הבנה: {p.student.check.question}</div>
            <div className="pv-answers">{p.student.check.choices.map((c) => <span key={c}>{c}</span>)}</div>
            <div className="pv-sep">תחזית</div><p>{p.student.predict}</p>
            <div className="pv-sep">צפייה</div><p>{p.student.observe}</p>
            <div className="pv-sep">רמזים</div>
            {p.student.hints.map((h, i) => <div key={i} className="pv-hint"><b>רמז {i + 1}</b> {h}</div>)}
            <div className="pv-sep">בדיקה חוזרת</div><p>{p.student.recheck}</p>
            <div className="pv-sep">שאלת יציאה</div><p>{p.student.exit}</p>
          </div>
        </div>
        <div>
          <div className="t-h sm2">המבנה (נגזר בקוד)</div>
          <ul className="gen-struct sm">
            <li>עצירה בשנייה {p.structure.stop_s}</li>
            <li>חלונות: לפני <bdi dir="ltr">{p.structure.windows.before.join("–")}</bdi> · אחרי <bdi dir="ltr">{p.structure.windows.after.join("–")}</bdi> · בדיקה חוזרת <bdi dir="ltr">{p.structure.windows.recheck.join("–")}</bdi></li>
            <li>ערוצים בהתחלה: {p.structure.initial.join(", ")}</li>
            <li>השערות לבחירה: {p.structure.hypotheses.join(" · ")}</li>
          </ul>
          <details className="box t-key"><summary className="muted sm">התשובה והראיות (למורה בלבד) · לחצו להצגה</summary>
            <div><b>{p.teacher.cause}.</b> {p.teacher.conclusion}</div>
            <div className="muted sm">ראיות נדרשות: {p.teacher.evidence.join(" · ")}</div>
          </details>
        </div>
      </div>
      {err && <div className="note warn">{err}</div>}
    </section>
  );
}

function Editor({ id, onChanged }: { id: string; onChanged: () => void }) {
  const [doc, setDoc] = useState<ContentDoc | null>(null);
  const [vals, setVals] = useState<Values>({});
  const [serverErrors, setServerErrors] = useState<{ path: string; message: string }[]>([]);
  const [msg, setMsg] = useState<string | null>(null);
  const [showHistory, setShowHistory] = useState(false);
  const [me, setMe] = useState<Me | null>(null);
  useEffect(() => { authApi.me().then(setMe).catch(() => setMe(null)); }, []);

  const apply = (d: ContentDoc) => {
    setDoc(d);
    setVals(Object.fromEntries(d.fields.map((f) => [f.path, f.value])));
    setServerErrors(d.errors);
  };
  useEffect(() => { teacherApi.content(id).then(apply); }, [id]);

  const dirty = useMemo(() => doc ? doc.fields.filter((f) => JSON.stringify(vals[f.path]) !== JSON.stringify(f.value)).map((f) => f.path) : [], [doc, vals]);
  const leakTerms = ((vals["leak_terms"] as string[]) ?? []).filter((t) => t.trim());
  // Instant check while typing (the server checks again on save).
  const liveLeak = (f: ContentField): string | null => {
    if (f.audience !== "student") return null;
    const v = vals[f.path];
    const texts = Array.isArray(v) ? (v as string[]) : [String(v ?? "")];
    const hit = leakTerms.find((t) => texts.some((x) => x.includes(t)));
    return hit ? `חושף את התשובה: ״${hit}״` : null;
  };

  if (!doc) return <section className="panel t-section">טוען…</section>;
  const set = (path: string, v: unknown) => { setVals((x) => ({ ...x, [path]: v })); setMsg(null); };
  // A field being edited shows the live checks; the server's errors return on the next save.
  const errorsFor = (path: string) => {
    if (!dirty.includes(path)) return serverErrors.filter((e) => e.path === path);
    const out: { path: string; message: string }[] = [];
    const v = vals[path];
    if (path === "hints") (v as string[]).forEach((h, i) => { if (h.trim() && !h.trim().endsWith("?")) out.push({ path, message: `רמז ${i + 1} צריך להיות שאלה (להסתיים בסימן שאלה).` }); });
    if ((Array.isArray(v) ? (v as string[]) : [String(v ?? "")]).some((x) => !x.trim())) out.push({ path, message: "שדה ריק." });
    return out;
  };

  const save = async () => {
    try {
      const r = await teacherApi.contentSave(id, Object.fromEntries(dirty.map((p) => [p, vals[p]])), doc.version);
      if (!r.saved) { setServerErrors(r.errors); setMsg("לא נשמר. יש שדות לתיקון."); return; }
      apply(r.exercise);
      setMsg(!r.changed.length ? "אין שינוי לשמור." : r.pending ? "נשמר וממתין לאישור הרכז/ת. התלמידים ממשיכים לראות את הנוסח המאושר."
        : "נשמר ופעיל לתלמידים. התרגיל מסומן כטיוטה עד שרכז/ת יאשר/תאשר אותו שוב.");
      onChanged();
    } catch (e) { setMsg(e instanceof ApiError ? e.message : "שגיאה"); }
  };
  const action = async (a: "approve" | "revert") => {
    if (a === "revert" && !confirm("לחזור לנוסח שבמאגר? השינויים שנעשו כאן יימחקו (ההיסטוריה נשמרת).")) return;
    try { apply(await teacherApi.contentAction(id, a)); setMsg(a === "approve" ? "התוכן אושר." : "חזר לנוסח שבמאגר."); onChanged(); }
    catch (e) { setMsg(e instanceof ApiError ? e.message : "שגיאה"); }
  };

  const student = doc.fields.filter((f) => f.audience === "student");
  const teacherOnly = doc.fields.filter((f) => f.audience === "teacher");
  const edited = doc.fields.some((f) => f.changed);
  const approver = me?.can_approve !== false;          // the tenant's content approver (MVP package 4)
  const canApprove = approver && !dirty.length && !serverErrors.length && (doc.status !== "approved" || !!doc.pending?.length);

  const fieldBox = (f: ContentField) => {
    const errs = errorsFor(f.path);
    const live = liveLeak(f);
    const isDirty = dirty.includes(f.path);
    return (
      <div key={f.path} className={`ct-field ${errs.length || live ? "bad" : ""}`}>
        <label className="ct-label">
          {f.label}
          {isDirty && <span className="ct-dirty">לא נשמר</span>}
          {!isDirty && f.changed && <span className="muted sm">שונה מהמאגר</span>}
        </label>
        <FieldInput f={f} value={vals[f.path]} onChange={(v) => set(f.path, v)} vals={vals} setOther={set} />
        {live && <div className="ct-msg">{live}</div>}
        {errs.map((e, i) => <div key={i} className="ct-msg">{e.message}</div>)}
      </div>
    );
  };

  return (
    <div className="ct-main">
      <section className="panel t-section">
        <div className="ct-head">
          <div>
            <div className="t-h">תרגיל {doc.number} · {String(vals["title"] ?? "")}</div>
            <div className="muted sm">
              <span className={`chip ${STATUS[doc.status][1]} sm-chip`}>{STATUS[doc.status][0]}</span>
              {doc.approved_by && <> אושר בידי {doc.approved_by} ב־<bdi dir="ltr">{doc.approved_at?.replace("T", " ").slice(0, 16)}</bdi></>}
              {doc.status === "approved" && !doc.approved_by && " (מאושר במאגר)"}
            </div>
          </div>
          <div className="ct-actions">
            <a className="secondary auto link-btn" href="/teacher/prep">תצוגה מקדימה באשף</a>
            {edited && approver && <button className="secondary auto" onClick={() => action("revert")}>חזרה לנוסח המאגר</button>}
            {approver ? <button className="primary" disabled={!canApprove} onClick={() => action("approve")}
              title={dirty.length ? "קודם שומרים" : serverErrors.length ? "יש שדות לתיקון" : ""}>אישור התוכן</button>
              : <span className="muted sm">את השינויים מאשר/ת אחראי/ת התוכן של בית הספר.</span>}
          </div>
        </div>
        {!!doc.pending?.length && (
          <div className="note warn sm" role="status"><b>שינויים שממתינים לאישור הרכז/ת:</b>
            <ul>{doc.pending.map((p) => <li key={p.path}>{p.label}: ״{Array.isArray(p.value) ? p.value.join(" · ") : String(p.value)}״</li>)}</ul>
            {approver ? "אישור התוכן יפעיל אותם לתלמידים." : "התלמידים רואים בינתיים את הנוסח המאושר."}</div>
        )}
        {serverErrors.length > 0 && (
          <div className="note warn sm">{serverErrors.length} דברים לתקן לפני אישור. השדות מסומנים באדום.</div>
        )}
      </section>

      <div className="ct-split">
        <section className="panel t-section">
          <div className="t-h">מה התלמידים רואים</div>
          <p className="muted sm">אסור שיופיעו כאן מילים מרשימת ״מילים שאסור לראות״. הבדיקה רצה בזמן הקלדה ושוב בשמירה.</p>
          {student.map(fieldBox)}
        </section>
        <StudentPreview vals={vals} number={doc.number} />
      </div>

      <section className="panel t-section">
        <div className="t-h">למורה בלבד</div>
        {teacherOnly.filter((f) => f.path !== "check_answer").map(fieldBox)}
      </section>

      <section className="panel t-section">
        <div className="t-h">קבוע מהנתונים <span className="muted sm">(לא נערך כאן)</span></div>
        <div className="ct-fixed">
          <span><span className="muted">הקלטה</span> <b dir="ltr">{doc.fixed.recording}</b></span>
          <span><span className="muted">עצירה</span> <b>שנייה {doc.fixed.stop_s}</b></span>
          <span><span className="muted">הסיבה</span> <b>{doc.fixed.cause}</b></span>
          <span><span className="muted">ראיות נדרשות</span> <b>{doc.fixed.evidence.join(" · ")}</b></span>
        </div>
        <p className="muted sm">הסיבה, הראיות והחלונות קשורים למנוע האבחון ולהקלטה, ולכן משתנים רק בקבצים במאגר.</p>
      </section>

      <section className="panel t-section">
        <button className="more-btn" onClick={() => setShowHistory(!showHistory)}>{showHistory ? "הסתרת ההיסטוריה" : `היסטוריית שינויים (${doc.history.length})`}</button>
        {showHistory && (
          <ol className="ct-history">
            {doc.history.map((h, i) => (
              <li key={i}>
                <bdi dir="ltr" className="muted sm">{h.at.replace("T", " ").slice(0, 16)}</bdi> · <b>{h.by}</b> ·{" "}
                {h.field === "revert" ? "חזרה לנוסח המאגר" : h.field === "status" ? "אישור התוכן"
                  : <>שינוי ב{doc.fields.find((f) => f.path === h.field)?.label ?? h.field}
                      {(h.old !== undefined || h.new !== undefined) && (
                        <div className="ct-diff">
                          <del>{show(h.old)}</del>
                          <ins>{show(h.new)}</ins>
                        </div>
                      )}</>}
              </li>
            ))}
            {!doc.history.length && <li className="muted sm">אין עדיין שינויים.</li>}
          </ol>
        )}
      </section>

      {(dirty.length > 0 || msg) && (
        <div className="ct-savebar">
          {msg && <span>{msg}</span>}
          {dirty.length > 0 && <>
            <span>{dirty.length} שדות שונו</span>
            <button className="secondary auto" onClick={() => apply(doc)}>ביטול</button>
            <button className="primary" onClick={save}>שמירה</button>
          </>}
        </div>
      )}
    </div>
  );
}

function FieldInput({ f, value, onChange, vals, setOther }: {
  f: ContentField; value: unknown; onChange: (v: unknown) => void; vals: Values; setOther: (p: string, v: unknown) => void;
}) {
  if (f.kind === "text") {
    const v = String(value ?? "");
    return <textarea className="ct-input" rows={v.length > 90 ? 3 : 1} value={v} onChange={(e) => onChange(e.target.value)} />;
  }
  const items = (value as string[]) ?? [];
  if (f.path === "leak_terms") return <TermsInput items={items} onChange={onChange} />;
  if (f.path === "check.choices") {
    const ans = Number(vals["check_answer"] ?? 0);
    return (
      <div className="ct-choices">
        {items.map((c, i) => (
          <div key={i} className="ct-choice">
            <label className="ct-radio" title="התשובה הנכונה (למורה בלבד)">
              <input type="radio" name="check_answer" checked={ans === i} onChange={() => setOther("check_answer", i)} /> נכונה
            </label>
            <input className="ct-input" value={c} onChange={(e) => onChange(items.map((x, j) => (j === i ? e.target.value : x)))} />
            {items.length > 2 && <button className="x" aria-label="הסרה" onClick={() => {
              onChange(items.filter((_, j) => j !== i));
              if (ans >= i && ans > 0) setOther("check_answer", ans === i ? 0 : ans - 1);
            }}>×</button>}
          </div>
        ))}
        {items.length < 4 && <button className="more-btn" onClick={() => onChange([...items, ""])}>+ תשובה</button>}
      </div>
    );
  }
  // hints: fixed ladder of three
  return (
    <ol className="ct-hints">
      {items.map((h, i) => (
        <li key={i}><span className="pv-rung">רמז {i + 1}</span>
          <textarea className="ct-input" rows={1} value={h} onChange={(e) => onChange(items.map((x, j) => (j === i ? e.target.value : x)))} />
        </li>
      ))}
    </ol>
  );
}

function TermsInput({ items, onChange }: { items: string[]; onChange: (v: string[]) => void }) {
  const [t, setT] = useState("");
  const add = () => { const v = t.trim(); if (v && !items.includes(v)) onChange([...items, v]); setT(""); };
  return (
    <div className="ct-terms">
      <div className="pv-chips">
        {items.map((x) => (
          <span key={x} className="pv-chip ct-term">{x}<button className="x" aria-label={`הסרת ${x}`} onClick={() => onChange(items.filter((y) => y !== x))}>×</button></span>
        ))}
      </div>
      <form className="st-inline" onSubmit={(e) => { e.preventDefault(); add(); }}>
        <input className="ct-input" value={t} placeholder="מילה או צירוף" onChange={(e) => setT(e.target.value)} />
        <button className="secondary auto" type="submit" disabled={!t.trim()}>הוספה</button>
      </form>
    </div>
  );
}

const show = (v: unknown): string =>
  v === null || v === undefined ? "—" : Array.isArray(v) ? v.join(" · ") : String(v);

/** What the tablet will show, updated while typing (UI plan, item 23). */
function StudentPreview({ vals, number }: { vals: Values; number: number }) {
  const t = (k: string) => String(vals[k] ?? "");
  const list = (k: string) => (Array.isArray(vals[k]) ? (vals[k] as string[]) : []);
  return (
    <aside className="panel t-section ct-preview" aria-label="תצוגה לתלמיד">
      <div className="t-h">תצוגה לתלמיד <span className="muted sm">(מתעדכנת תוך כדי הקלדה)</span></div>
      <div className="pv-tab">
        <div className="pv-lead">תרגיל {number}</div>
        <p>{t("goal")}</p>
        <div className="pv-q">שאלת הבנה: {t("check.question")}</div>
        <div className="pv-answers">{list("check.choices").map((c, i) => <span key={i}>{c}</span>)}</div>
        <div className="pv-sep">תחזית</div>
        <p>{t("predict.prompt")}</p>
        <div className="pv-sep">צפייה</div>
        <p>{t("observe_prompt")}</p>
        <div className="pv-sep">רמזים</div>
        {list("hints").map((h, i) => <div key={i} className="pv-hint"><b>רמז {i + 1}</b> {h}</div>)}
        {t("recheck_prompt") && <><div className="pv-sep">בדיקה חוזרת</div><p>{t("recheck_prompt")}</p></>}
        <div className="pv-sep">שאלת יציאה</div>
        <p>{t("exit_question")}</p>
      </div>
    </aside>
  );
}
