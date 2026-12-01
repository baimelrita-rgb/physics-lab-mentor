import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError, type View } from "./api";
import { Chart, fmt, qualityLabel } from "./Chart";
import { EnergyPath, EnergyStrip } from "./EnergyPath";
import { HomeLink } from "./HomeLink";

const COLORS = ["#15191E", "#1E4FA8", "#C2570C"];
const DIRS: [string, string][] = [["up", "עולה"], ["down", "יורד"], ["same", "לא משתנה"]];
// "rises / falls" agree with the channel's name (gender in content/channels.yaml): מהירות יורדת, מומנט יורד.
const DIR_BY_GENDER: Record<string, Record<string, string>> = {
  m: { up: "עולה", down: "יורד", same: "לא משתנה" },
  f: { up: "עולה", down: "יורדת", same: "לא משתנה" },
  fpl: { up: "עולות", down: "יורדות", same: "לא משתנות" },
};
const dirWord = (dir: string, gender = "m") => (DIR_BY_GENDER[gender] ?? DIR_BY_GENDER.m)[dir] ?? dir;
const EXPECT: [string, string][] = [["up", "יעלה"], ["down", "ירד"], ["same", "לא ישתנה"], ["unsure", "לא בטוח"]];
const READING_STATES = ["HYPOTHESIZE", "EVIDENCE", "REASON", "RECHECK"];
const HINT_STATES = READING_STATES;

export function Station({ id }: { id: string }) {
  const [v, setV] = useState<View | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [foreign, setForeign] = useState(false);
  const [offline, setOffline] = useState(false);
  const fails = useRef(0);

  const act = useCallback(async (p: Promise<View>) => {
    try { setV(await p); setError(null); }
    catch (e) { setError(e instanceof ApiError ? e.message : "שגיאת תקשורת"); }
  }, []);

  useEffect(() => {
    let alive = true;
    const tick = async () => {
      try { const nv = await api.get(id); if (alive) { setV(nv); setForeign(false); fails.current = 0; setOffline(false); } }
      catch (e) {
        if (e instanceof ApiError && e.status === 403) setForeign(true);
        else if (++fails.current >= 3) setOffline(true);           // keep the last view, show "reconnecting"
      }
    };
    tick();
    const h = setInterval(tick, 700);
    return () => { alive = false; clearInterval(h); };
  }, [id]);

  // Classroom tablet behaviour (UI plan, item 6): screen stays on, no accidental exit mid-exercise.
  const working = !!v && v.state !== "CLOSED";
  useEffect(() => {
    if (!working || !("wakeLock" in navigator)) return;
    let lock: { release: () => Promise<void> } | null = null;
    const get = async () => { try { lock = await (navigator as any).wakeLock.request("screen"); } catch { /* not allowed */ } };
    const vis = () => { if (document.visibilityState === "visible") get(); };
    get(); document.addEventListener("visibilitychange", vis);
    return () => { document.removeEventListener("visibilitychange", vis); lock?.release().catch(() => {}); };
  }, [working]);
  useEffect(() => {
    if (!working) return;
    const warn = (e: BeforeUnloadEvent) => { e.preventDefault(); e.returnValue = ""; };
    addEventListener("beforeunload", warn);
    return () => removeEventListener("beforeunload", warn);
  }, [working]);

  if (foreign) return (
    <div className="loading foreign">
      <b>העמדה הזו פתוחה בטאבלט אחר.</b>
      <span>כל קבוצה עובדת מהטאבלט שבו הצטרפה. כדי לעבור לטאבלט הזה, בקשו מהמורה ״העבר לטאבלט אחר״ ורעננו את הדף.</span>
    </div>
  );
  if (!v) return <div className="loading">טוען…</div>;
  const ex = v.exercise;

  // Safety first (improvement plan U7, L9): a hold covers the whole screen until the teacher checks
  // the station; before step 1 the group confirms the station's safety briefing.
  if (v.hold) return (
    <div className="hold-screen" role="alertdialog" aria-labelledby="hold-title">
      <div className="hold-sign" aria-hidden="true">✋</div>
      <h1 id="hold-title">עצרו</h1>
      <p>הרחיקו ידיים מהעמדה ואל תגעו בה.</p>
      <p>המורה קיבל/ה הודעה ובדרך אליכם. העבודה תמשיך אחרי שהמורה יבדוק את העמדה.</p>
    </div>
  );
  if (v.safety?.required && !v.safety.acked && v.state === "THEORY") return (
    <div className="safety-screen">
      <section className="panel safety-card" aria-labelledby="safety-title">
        <h1 id="safety-title">לפני שמתחילים: בטיחות בעמדה</h1>
        <ul className="safety-list">
          {v.safety.briefing.map((b) => (
            <li key={b.text}><span className="safety-icon" aria-hidden="true">{b.icon}</span><span>{b.text}</span></li>
          ))}
        </ul>
        <button className="primary big" onClick={() => act(api.safetyAck(v.id))}>קראנו, אפשר להתחיל</button>
        <ProblemButton id={v.id} act={act} />
      </section>
    </div>
  );

  return (
    <div className="station">
      <header className="topbar">
        <div className="tb-group">
          {v.practice && <HomeLink />}
          <div className="tb-title">{v.station?.title ?? "עמדה"}</div>
          <div className="tb-sub">{v.label}</div>
        </div>
        <div className="tb-group">
          <span className="chip dark">{v.recording.alias}</span>
          <span className="chip amber">הקלטה · נתונים סינתטיים</span>
          {ex.status === "draft" && <span className="chip draft">תוכן טיוטה</span>}
        </div>
        <div className="tb-group tb-clock">
          <span className={`net ${offline ? "off" : ""}`} role="status" aria-label={offline ? "אין חיבור לשרת" : "מחובר"} title={offline ? "אין חיבור לשרת" : "מחובר"} />
          {document.fullscreenEnabled && !document.fullscreenElement && (
            <button className="tb-full" onClick={() => document.documentElement.requestFullscreen().catch(() => {})}>מסך מלא</button>
          )}
          <span>שנייה</span>
          <span className="tb-time">{Math.max(v.visible_t, 0)}</span>
          {v.visible_t === ex.stop_s && ["OBSERVE", "HYPOTHESIZE", "EVIDENCE", "REASON"].includes(v.state) && (
            <span className="tb-stop">עצירה</span>
          )}
        </div>
      </header>

      <nav className="stepper" aria-label="שלבי התרגיל">
        {v.steps.map((label, i) => (
          <div key={label} className={`step ${i === v.step ? "cur" : i < v.step ? "done" : ""}`} aria-current={i === v.step ? "step" : undefined}>
            <span className="step-n">{i + 1}</span><span>{label}</span>
          </div>
        ))}
        <div className="step-ex">{ex.number}</div>
      </nav>

      <div className="sr-only" aria-live="polite">{`שלב ${v.step + 1} מתוך ${v.steps.length}: ${v.steps[v.step]}.${v.paused ? " המורה השהה את העבודה." : ""}${v.held ? " עוצרים לדיון." : ""}${v.state === "OBSERVE" && v.visible_t >= ex.stop_s ? " ההקלטה הגיעה לרגע העצירה." : ""}`}</div>
      {offline && <div className="offline" role="alert">מתחבר מחדש לשרת… העבודה שלכם שמורה.</div>}
      {v.paused && <div className="paused">המורה השהה את העבודה. המתינו להוראות.</div>}
      {v.held && !v.paused && <div className="held">כל הכבוד, הגעתם לנקודת הדיון. המורה עוצרת כאן את הכיתה: חשבו מה תגידו, ובקרוב ממשיכים.</div>}

      <main className="work">
        {v.state === "THEORY" ? <Theory v={v} act={act} /> :
         v.state === "PREDICT" ? <Predict v={v} act={act} /> :
         <Investigate v={v} act={act} />}
        <Mentor v={v} act={act} error={error} />
      </main>

      <footer className="footbar">
        <span>הפעלה ועצירה בלחצנים הפיזיים בלבד · המסך לקריאה</span>
        <span>קו מקווקו = רגע נוכחי · אזור אפור = נתון חסר</span>
      </footer>
    </div>
  );
}

type P = { v: View; act: (p: Promise<View>) => Promise<void> | void };

function Theory({ v, act }: P) {
  const ex = v.exercise;
  const hl = v.theory_answer && !v.theory_answer.correct ? ex.check.highlight_card : null;
  return (
    <section className="panel center theory">
      <div className="lead">{ex.number}</div>
      {v.station && <EnergyPath path={v.station.path} />}
      <div className="cards">
        {ex.cards.map((c) => (
          <article key={c.id} className={`kcard ${hl === c.id ? "hl" : ""}`}>
            <div className="kcard-id">{c.id}</div>
            <h3>{c.title}</h3>
            <p>{c.body}</p>
            {c.formula && <div className="formula" dir="ltr">{c.formula}</div>}
          </article>
        ))}
      </div>
      <Glossary items={v.glossary} />
      <div className="check">
        <div className="check-q">שאלת הבנה: {ex.check.question}</div>
        <div className="chips answers">
          {ex.check.choices.map((c, i) => (
            <button key={c} className={`chip-btn ${v.theory_answer?.choice === i ? "sel" : ""}`}
                    onClick={() => act(api.theory(v.id, i))}>{c}</button>
          ))}
        </div>
        {v.theory_answer && (
          <div className={`note ${v.theory_answer.correct ? "ok" : "warn"}`}>
            {v.theory_answer.correct ? "נכון." : "לא בדיוק. קראו שוב את הכרטיס המודגש ונסו שוב."}
          </div>
        )}
      </div>
    </section>
  );
}

function sketchDirection(pts: [number, number][], stop: number): string {
  const before = pts.filter(([t]) => t < stop).map(([, y]) => y);
  const after = pts.filter(([t]) => t >= stop).map(([, y]) => y);
  if (!before.length || !after.length) return "";
  const d = after.reduce((a, b) => a + b, 0) / after.length - before.reduce((a, b) => a + b, 0) / before.length;
  return d > 0.1 ? "up" : d < -0.1 ? "down" : "same";
}

/** Draw the expected curve with a finger (UI plan, item 14). Time runs left to right like the graphs. */
function SketchPad({ duration, stop, pts, onChange }: { duration: number; stop: number; pts: [number, number][]; onChange: (p: [number, number][]) => void }) {
  const ref = useRef<SVGSVGElement>(null);
  const drawing = useRef(false);
  const W = 680, H = 120, X0 = 8, X1 = 672, Y0 = 10, Y1 = 110;
  const at = (e: React.PointerEvent): [number, number] => {
    const r = ref.current!.getBoundingClientRect();
    const px = ((e.clientX - r.left) / r.width) * W, py = ((e.clientY - r.top) / r.height) * H;
    const t = Math.max(0, Math.min(duration, ((px - X0) / (X1 - X0)) * duration));
    const y = Math.max(0, Math.min(1, (Y1 - py) / (Y1 - Y0)));
    return [Math.round(t * 10) / 10, Math.round(y * 1000) / 1000];
  };
  const x = (t: number) => X0 + (t / duration) * (X1 - X0);
  return (
    <div className="sketch-box">
    {pts.length < 2 && (
      // The empty pad looked like a graph that does not load (owner's test): say what it is for.
      <div className="sketch-ph" aria-hidden="true">
        <b>✎ כאן מציירים את התחזית שלכם</b>
        <span>הנתונים של ההקלטה יוצגו אחרי ״שמרו תחזית והתחילו את ההקלטה״</span>
      </div>
    )}
    <svg ref={ref} className="sketch" viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" style={{ direction: "ltr" }}
         role="img" aria-label="ציור התחזית: גררו אצבע משמאל לימין"
         onPointerDown={(e) => { drawing.current = true; (e.target as Element).setPointerCapture?.(e.pointerId); onChange([at(e)]); }}
         onPointerMove={(e) => {
           if (!drawing.current) return;
           const p = at(e);
           // keep one value per moment in time, left to right
           onChange([...pts.filter(([t]) => Math.abs(t - p[0]) > duration / 120), p].sort((a, b) => a[0] - b[0]));
         }}
         onPointerUp={() => { drawing.current = false; }} onPointerCancel={() => { drawing.current = false; }}>
      <rect x={X0} y={Y0} width={X1 - X0} height={Y1 - Y0} fill="#FAFBFC" stroke="var(--border)" />
      <line x1={x(stop)} x2={x(stop)} y1={Y0} y2={Y1} stroke="var(--primary)" strokeDasharray="4 4" vectorEffect="non-scaling-stroke" />
      {pts.length > 1 && <polyline points={pts.map(([t, y]) => `${x(t)},${Y1 - y * (Y1 - Y0)}`).join(" ")} fill="none"
                                   stroke="#8A63D2" strokeWidth={3} strokeLinecap="round" vectorEffect="non-scaling-stroke" />}
    </svg>
    </div>
  );
}

function Predict({ v, act }: P) {
  const [dirs, setDirs] = useState<Record<string, string>>(v.prediction?.directions ?? {});
  const [text, setText] = useState(v.prediction?.text ?? "");
  const [sketch, setSketch] = useState<Record<string, [number, number][]>>(v.prediction?.sketch ?? {});
  const [touched, setTouched] = useState<Record<string, boolean>>({});
  const ex = v.exercise;
  const draw = (k: string, p: [number, number][]) => {
    setSketch({ ...sketch, [k]: p });
    const d = sketchDirection(p, ex.stop_s);
    if (d && !touched[k]) setDirs((cur) => ({ ...cur, [k]: d }));     // the drawing picks the direction
  };
  const submit = async () => {
    const drawn = Object.fromEntries(Object.entries(sketch).filter(([, p]) => p.length > 1));
    await act(api.predict(v.id, dirs, text, drawn));
    await act(api.advance(v.id));
  };
  return (
    <section className="panel center predict">
      <div className="lead">תחזית</div>
      <p className="prompt">{v.mentor}</p>
      {v.exercise.predict_channels.map((c) => (
        <div key={c.key} className="pred-block">
          <div className="pred-row">
            <span className="pred-name">{c.name}</span>
            <div className="chips">
              {DIRS.map(([k]) => (
                <button key={k} className={`chip-btn ${dirs[c.key] === k ? "sel" : ""}`}
                        onClick={() => { setDirs({ ...dirs, [c.key]: k }); setTouched({ ...touched, [c.key]: true }); }}>{dirWord(k, c.gender)}</button>
              ))}
            </div>
          </div>
          <div className="sketch-wrap">
            <div className="sketch-k muted sm">
              <span>אפשר גם לצייר באצבע מה יקרה ל{c.name} לאורך ההקלטה (לא חובה). הקו המקווקו = רגע העצירה.</span>
              {(sketch[c.key]?.length ?? 0) > 1 && <button className="secondary auto sm-btn" onClick={() => setSketch({ ...sketch, [c.key]: [] })}>נקו ציור</button>}
            </div>
            <SketchPad duration={ex.duration} stop={ex.stop_s} pts={sketch[c.key] ?? []} onChange={(p) => draw(c.key, p)} />
            <div className="sketch-axis muted sm" dir="ltr"><span>שנייה 0</span><span>שנייה {ex.duration}</span></div>
          </div>
        </div>
      ))}
      <label className="field-label" htmlFor="ptext">למה? (לא חובה, עד 300 תווים)</label>
      <textarea id="ptext" rows={3} maxLength={300} value={text} onChange={(e) => setText(e.target.value)} />
      <button className="primary big" disabled={!Object.keys(dirs).length && !text.trim()} onClick={submit}>
        שמרו תחזית והתחילו את ההקלטה
      </button>
    </section>
  );
}

function Investigate({ v, act }: P) {
  const ex = v.exercise;
  const [asking, setAsking] = useState<string | null>(null);
  const [cursor, setCursor] = useState<number | null>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const keys = Object.keys(v.series).slice(-3);
  const canRead = READING_STATES.includes(v.state) && !v.paused;
  const cur = canRead ? Math.max(0, Math.min(v.visible_t, cursor ?? v.visible_t)) : null;
  const step = (d: number) => setCursor(Math.max(0, Math.min(v.visible_t, (cur ?? v.visible_t) + d)));
  const valueAt = (k: string) => v.series[k].points.find((p) => p.t === cur);
  const windows = v.state === "RECHECK" || v.state === "EXIT" || v.state === "CLOSED"
    ? { before: ex.windows.before, after: ex.windows.recheck }
    : { before: ex.windows.before, after: ex.windows.after };

  return (
    <>
      <section className="panel channels" aria-label="ערוצי מדידה">
        <div className="panel-title">ערוצי מדידה</div>
        {v.groups.map((g) => (
          <div key={g.id} className="ch-group">
            <div className="ch-group-title">{g.title}</div>
            {g.channels.map((c) => (
              <div key={c.key}>
                <button className={`ch ${c.open ? "open" : ""}`}
                        onClick={() => c.open ? act(api.close(v.id, c.key)) : setAsking(asking === c.key ? null : c.key)}>
                  <span>{c.name}</span><span className={`dot ${c.open ? "on" : ""}`} />
                </button>
                {asking === c.key && (
                  <div className="expect">
                    <div>מה אתם מצפים לראות?</div>
                    <div className="chips">
                      {EXPECT.map(([k, label]) => (
                        <button key={k} className="chip-btn sm" onClick={() => { setAsking(null); act(api.open(v.id, c.key, k)); }}>{label}</button>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            ))}
          </div>
        ))}
      </section>

      <section className="graphs">
        <div className="panel graph-panel" tabIndex={canRead ? 0 : -1} aria-label="גרפים. חיצים ימינה ושמאלה מזיזים את הסמן בשנייה"
             onKeyDown={(e) => { if (!canRead) return; if (e.key === "ArrowRight") { step(1); e.preventDefault(); } if (e.key === "ArrowLeft") { step(-1); e.preventDefault(); } }}>
          <div className="legend">
            <span><i className="sw before" />חלון לפני · שניות <bdi dir="ltr">{windows.before[0]}–{windows.before[1]}</bdi></span>
            <span><i className="sw after" />חלון אחרי · שניות <bdi dir="ltr">{windows.after[0]}–{windows.after[1]}</bdi></span>
            {v.prediction?.sketch && Object.keys(v.prediction.sketch).some((k) => keys.includes(k)) && (
              <span><i className="sw sketch-sw" />התחזית שציירתם</span>
            )}
            <span className="legend-hint">{canRead ? "גררו על הגרף כדי לבחור שנייה, ואז שמרו קריאה" : "ציר זמן משותף · שניות מתחילת ההרצה"}</span>
          </div>
          {v.station && <EnergyStrip path={v.station.path} open={v.groups.filter((g) => g.channels.some((c) => c.open)).map((g) => g.id)} />}
          {keys.map((k, i) => (
            <Chart key={k} name={v.series[k].name} unit={v.series[k].unit} points={v.series[k].points}
                   duration={ex.duration} visibleT={v.visible_t} windows={windows} color={COLORS[i % 3]}
                   cursor={cur} onCursor={canRead ? setCursor : undefined} sketch={v.prediction?.sketch?.[k]}
                   runs={v.recording.runs.length > 1 ? v.recording.runs : []} />
          ))}
          <div className="xaxis" dir="ltr">
            {Array.from({ length: Math.floor((ex.duration - 1) / (ex.duration > 50 ? 10 : 5)) + 1 }, (_, i) => i * (ex.duration > 50 ? 10 : 5)).map((t) => (
              <span key={t} style={{ left: `${((8 + (t / ex.duration) * 664) / 680) * 100}%` }}>{t}</span>
            ))}
            <span style={{ left: "98.8%" }}>{ex.duration} ש׳</span>
          </div>
        </div>
        {canRead && cur !== null && keys.length > 0 && (
          <div className="panel cursor-bar" aria-label="סמן קריאה">
            <div className="cb-time" dir="ltr">
              <button className="cb-step" aria-label="שנייה אחורה" onClick={() => step(-1)}>−1</button>
              <div className="cb-t"><span className="muted sm">שנייה</span><b>{cur}</b></div>
              <button className="cb-step" aria-label="שנייה קדימה" onClick={() => step(1)}>+1</button>
            </div>
            <div className="cb-k">שמרו קריאה<br /><span className="muted sm">בשנייה {cur}</span></div>
            <div className="cb-save">
              {keys.map((k) => {
                const p = valueAt(k);
                const val = !p ? "—" : p.value === null ? "חסר" : `${fmt(p.value)} ${v.series[k].unit}`;
                const dup = v.readings.some((r) => r.channel === k && r.t === cur);
                return (
                  <button key={k} className={`cb-btn ${dup ? "done" : ""}`} aria-label={`שמרו קריאה: ${v.series[k].name} בשנייה ${cur}`}
                          onClick={async () => {
                            if (dup) { setSaved(`הקריאה הזו כבר שמורה: ${v.series[k].name} בשנייה ${cur}`); return; }
                            await act(api.reading(v.id, k, cur));
                            setSaved(`נשמר: ${v.series[k].name} ${val} בשנייה ${cur}`);
                          }}>
                    <span className="cb-do">{dup ? "✓ שמור" : "＋ שמרו"}</span>
                    <span>{v.series[k].name}</span>
                    <bdi dir="ltr" className="cb-val">{val}</bdi>
                  </button>
                );
              })}
            </div>
          </div>
        )}
        {saved && canRead && <div className="note ok sm saved-toast" role="status" onAnimationEnd={() => setSaved(null)}>{saved}</div>}
        <Tray v={v} act={act} />
      </section>
    </>
  );
}

function Tray({ v, act }: P) {
  if (!READING_STATES.includes(v.state) && !v.readings.length) return null;
  return (
    <div className="panel tray">
      <div className="tray-title">קריאות שאספתם
        {READING_STATES.includes(v.state) && v.min_readings > 0 && (
          <span className={`tray-count ${v.readings.length >= v.min_readings ? "ok" : ""}`}>
            {v.readings.length >= v.min_readings ? `${v.readings.length} קריאות ✓` : `${v.readings.length} מתוך ${v.min_readings} לפחות`}
          </span>
        )}
      </div>
      {!v.readings.length && <span className="muted">עדיין אין קריאות.</span>}
      {v.readings.map((r) => (
        <span key={r.id} className={`reading q-${r.quality}`}>
          {r.name} · <span dir="ltr">{r.value === null ? "חסר" : `${fmt(r.value)} ${r.unit}`}</span> · ש׳ {r.t}
          {r.quality !== "ok" && <> · {qualityLabel(r.quality, r.age_s)}</>}
          {READING_STATES.includes(v.state) && v.state !== "REASON" && (
            <button className="x" aria-label="הסר קריאה" onClick={() => act(api.removeReading(v.id, r.id))}>×</button>
          )}
        </span>
      ))}
    </div>
  );
}

function Mentor({ v, act, error }: P & { error: string | null }) {
  const ex = v.exercise;
  const genderOf = (name: string) => ex.predict_channels.find((c) => c.name === name)?.gender ?? "m";
  const draftKey = `lm-draft-${v.id}`;
  const [cited, setCited] = useState<string[]>([]);
  const [text, setTextRaw] = useState(() => { try { return localStorage.getItem(draftKey) ?? ""; } catch { return ""; } });
  const setText = (t: string) => { setTextRaw(t); try { localStorage.setItem(draftKey, t); } catch { /* private mode */ } };
  const hyp = ex.hypotheses.find((h) => h.code === v.hypothesis);
  const hintsLeft = v.hints.quota - v.hints.used;
  const [changing, setChanging] = useState(false);
  const readingsMissing = Math.max(0, v.min_readings - v.readings.length);
  useEffect(() => {
    if (v.state !== "REASON") return;
    setCited((cur) => {
      const ids = new Set(v.readings.map((r) => r.id));
      const keep = cur.filter((c) => ids.has(c));
      const add = v.readings.filter((r) => r.quality === "ok" && !keep.includes(r.id)).map((r) => r.id);
      return [...keep, ...add];
    });
  }, [v.state]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <aside className="panel mentor" aria-label="מנטור">
      <div className="mentor-head">
        <div className="mentor-title">מנטור</div>
        <span className="muted sm">המורה רואה את השיחה</span>
      </div>
      {v.state !== "CLOSED" && (
        // Always in view, whatever the panel scrolls to (owner's test): help and safety are one tap away.
        <div className="mentor-sos">
          <button className={`hand-btn ${v.hand ? "on" : ""}`} aria-pressed={v.hand}
                  onClick={() => act(api.hand(v.id, !v.hand))}>
            <span aria-hidden="true">✋</span> {v.hand ? "ביקשתם את המורה · ביטול" : "צריכים את המורה"}
          </button>
          <ProblemButton id={v.id} act={act} />
        </div>
      )}

      {/* A rejected reason, first thing in the panel: what the mentor said and what to do now. */}
      {v.feedback && !v.feedback.passed && ["EVIDENCE", "REASON"].includes(v.state) && (
        <div className="note warn rejected" role="status">
          <b>{v.state === "EVIDENCE" ? "הנימוק עוד לא התקבל" : "המשוב על הנימוק הקודם"}</b>
          <p>{v.feedback.message}</p>
          {v.state === "EVIDENCE" && (
            <ol className="next-steps">
              {["misconception", "not_matching"].includes(v.feedback.outcome) && (
                <li>בדקו אם ההשערה מתיישבת עם הנתונים.{" "}
                  {!changing && <button className="secondary auto sm" onClick={() => setChanging(true)}>שנו השערה</button>}</li>
              )}
              <li>שמרו בגרף את הקריאה שחסרה (״＋ שמרו״).</li>
              <li>חזרו לנימוק: הקריאות החדשות יסומנו בו מראש.</li>
            </ol>
          )}
        </div>
      )}

      {hyp && v.state !== "HYPOTHESIZE" && (
        <div className="box">
          <div className="muted sm">ההשערה שלכם</div>
          <div className="hyp-row">
            <span>{hyp.label}</span>
            {v.state === "EVIDENCE" && !changing && (
              <button className="secondary auto sm" onClick={() => setChanging(true)}>שנו השערה</button>
            )}
          </div>
          {v.state === "EVIDENCE" && changing && (
            <div className="stack">
              <div className="muted sm">הקריאות שאספתם נשארות.</div>
              <div className="chips">
                {ex.hypotheses.map((h) => (
                  <button key={h.code} className={`chip-btn ${v.hypothesis === h.code ? "sel" : ""}`}
                          onClick={async () => { await act(api.hypothesis(v.id, h.code)); setChanging(false); }}>{h.label}</button>
                ))}
              </div>
              <button className="secondary auto sm" onClick={() => setChanging(false)}>ביטול</button>
            </div>
          )}
        </div>
      )}

      {v.contradiction && (
        <div className="note warn contradiction" role="status">
          <p>{v.contradiction.text}</p>
          <div className="chips">
            <button className="chip-btn" onClick={() => setChanging(true)}>שנו השערה</button>
            <button className="chip-btn" onClick={() => act(api.keepHypothesis(v.id))}>נשארים עם ההשערה</button>
          </div>
        </div>
      )}

      {v.note_from_teacher && (
        <div className="note teacher"><div className="muted sm">הודעה מהמורה</div>{v.note_from_teacher}</div>
      )}

      {v.feedback?.passed && v.state === "RECHECK" && <div className="note ok">{v.feedback.message}</div>}

      <div className="mentor-card">
        <p>{v.mentor}</p>
        {v.state === "THEORY" && <button className="primary" onClick={() => act(api.advance(v.id))}>התחילו</button>}
        {v.state === "OBSERVE" && (v.visible_t >= ex.stop_s
          ? <button className="primary" onClick={() => act(api.advance(v.id))}>ראיתי, בואו נסביר</button>
          : <div className="muted">ההקלטה מתנגנת… שנייה {Math.max(v.visible_t, 0)} מתוך {ex.stop_s}</div>)}
      </div>

      {(v.state === "HYPOTHESIZE" || v.state === "REASON") && (
        <div className="stack">
          <div className="muted sm">{v.state === "HYPOTHESIZE" ? "בחרו השערה" : "ההשערה בנימוק"}</div>
          <div className="chips">
            {ex.hypotheses.map((h) => (
              <button key={h.code} className={`chip-btn ${v.hypothesis === h.code ? "sel" : ""}`}
                      onClick={() => act(api.hypothesis(v.id, h.code))}>{h.label}</button>
            ))}
          </div>
          {v.state === "HYPOTHESIZE" && (
            <button className="primary" disabled={!v.hypothesis} onClick={() => act(api.advance(v.id))}>המשיכו לבדיקת ראיות</button>
          )}
        </div>
      )}

      {v.hints.given.length > 0 && (
        <div className="stack">
          {v.hints.given.map((h, i) => (
            <div key={i} className="hint"><span className="badge">רמז {i + 1} מתוך {v.hints.quota}{v.hints.sources[i] === "teacher" ? " · מהמורה" : ""}</span><p>{h}</p></div>
          ))}
        </div>
      )}

      {v.state === "REASON" && (
        <div className="stack">
          <div className="muted sm">על אילו קריאות הנימוק נשען? (לפחות שתיים · {cited.length} נבחרו)</div>
          <div className="cite-chips" role="group" aria-label="קריאות לנימוק">
            {v.readings.map((r) => {
              const on = cited.includes(r.id);
              return (
                <button key={r.id} className={`cite-chip ${on ? "on" : ""}`} aria-pressed={on}
                        onClick={() => setCited(on ? cited.filter((c) => c !== r.id) : [...cited, r.id])}>
                  <span aria-hidden="true">{on ? "✓" : "+"}</span> {r.name} · <bdi dir="ltr">{r.value === null ? "חסר" : `${fmt(r.value)} ${r.unit}`}</bdi> · שנייה {r.t}
                </button>
              );
            })}
          </div>
          <label className="field-label" htmlFor="reason">נימוק (עד 300 תווים)</label>
          <textarea id="reason" rows={3} maxLength={300} placeholder="מה ראיתם, ומתי?" value={text} onChange={(e) => setText(e.target.value)}
                    onFocus={(e) => { const el = e.currentTarget; setTimeout(() => el.scrollIntoView({ block: "center", behavior: "smooth" }), 300); }} />
          <div className="muted sm">הטיוטה נשמרת בטאבלט גם אם הדף נסגר.</div>
          <button className="primary big" disabled={text.trim().length < 3} onClick={() => act(api.reason(v.id, text, cited))}>שלחו נימוק</button>
        </div>
      )}

      {v.can_ask && <AskBox v={v} act={act} />}

      {v.state === "EXIT" && <ExitForm v={v} act={act} />}

      {v.state === "CLOSED" && (
        <div className="stack summary">
          <div className="note ok"><b>סיימתם את התרגיל.</b></div>
          {v.summary && <>
            <div className="sum-row"><span className="muted sm">מה גיליתם</span><b>{v.summary.cause}</b></div>
            {v.summary.decisive.length > 0 && (
              <div className="sum-row"><span className="muted sm">הראיות שהכריעו</span><span>{v.summary.decisive.join(" · ")}</span></div>
            )}
            {v.summary.prediction_checks.length > 0 && (
              <div className="sum-row"><span className="muted sm">התחזית שלכם מול מה שקרה</span>
                {v.summary.prediction_checks.map((c) => (
                  <span key={c.channel}>{c.match ? "✓" : "✗"} {c.channel}: ניבאתם ״{dirWord(c.predicted, genderOf(c.channel))}״, ובפועל ״{dirWord(c.actual, genderOf(c.channel))}״</span>
                ))}
              </div>
            )}
            <div className="sum-row"><span className="muted sm">הדרך</span><span>{v.summary.attempts} ניסיונות נימוק · {v.summary.hints} רמזים · {v.readings.length} קריאות</span></div>
            <div className="note">{v.summary.tip}</div>
          </>}
        </div>
      )}

      <div className="mentor-foot">
        {v.state === "EVIDENCE" && (
          <>
            <button className="primary big" disabled={readingsMissing > 0} onClick={() => act(api.advance(v.id))}>עברו לנימוק</button>
            {readingsMissing > 0 && (
              <div className="muted sm">{readingsMissing === 1 ? "חסרה עוד קריאה אחת" : `חסרות עוד ${readingsMissing} קריאות`} כדי לעבור לנימוק: בחרו שנייה בגרף ולחצו ״שמרו״.</div>
            )}
          </>
        )}
        {v.state === "RECHECK" && (
          <button className="primary big" onClick={() => act(api.advance(v.id))}>בדקתי, המשך</button>
        )}
        {HINT_STATES.includes(v.state) && (
          <button className="secondary" disabled={hintsLeft <= 0} onClick={() => act(api.hint(v.id))}>
            רמז · {hintsLeft > 0 ? `נותרו ${hintsLeft}` : "אין רמזים נוספים"}
          </button>
        )}
        {error && <div className="note warn">{translate(error)}</div>}
      </div>
    </aside>
  );
}

function AskBox({ v, act }: P) {
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const send = async (text: string) => {
    if (!text.trim()) return;
    setBusy(true); await act(api.ask(v.id, text)); setBusy(false); setQ("");
  };
  return (
    <div className="stack ask">
      {v.mentor_reply && (
        <div className="reply">
          <p>{v.mentor_reply.text}</p>
          {v.mentor_reply.chips.length > 0 && (
            <div className="chips">
              {v.mentor_reply.chips.map((c) => <button key={c} className="chip-btn sm" disabled={busy} onClick={() => send(c)}>{c}</button>)}
            </div>
          )}
        </div>
      )}
      <div className="ask-row">
        <input aria-label="שאלה למנטור" maxLength={300} placeholder="שאלה למנטור (עד 300 תווים)" value={q}
               onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") send(q); }} />
        <button className="secondary auto" disabled={busy || !q.trim()} onClick={() => send(q)}>{busy ? "…" : "שאל"}</button>
      </div>
    </div>
  );
}

function ExitForm({ v, act }: P) {
  const [text, setText] = useState("");
  return (
    <div className="stack">
      <label className="field-label" htmlFor="exit">תשובה (עד 300 תווים)</label>
      <textarea id="exit" rows={4} maxLength={300} value={text} onChange={(e) => setText(e.target.value)} />
      <button className="primary big" disabled={!text.trim()} onClick={() => act(api.exit(v.id, text))}>שלחו וסיימו</button>
    </div>
  );
}

const ERRORS: Record<string, string> = {
  "save at least 2 readings": "שמרו לפחות שתי קריאות לפני שממשיכים.",
  "cite at least 2 readings": "סמנו לפחות שתי קריאות לנימוק.",
  "save a reading after the stop point": "שמרו לפחות קריאה אחת אחרי רגע העצירה.",
  "choose a hypothesis first": "בחרו השערה קודם.",
  "no hints left": "נוצלו כל הרמזים.",
  "channel is not open": "פתחו את הערוץ קודם.",
  "that second is not visible yet": "השנייה הזו עוד לא הוצגה.",
  "paused by teacher": "העבודה הושהתה על ידי המורה.",
  "held for class discussion": "הכיתה עוצרת כאן לדיון. ממשיכים אחרי הדיון.",
  "empty question": "כתבו שאלה קודם.",
  "write a short reason": "כתבו נימוק קצר במילים שלכם לפני השליחה.",
  "write a reason in words": "כתבו במילים מה ראיתם בקריאות, למשל איזה ערוץ השתנה ואיך.",
  "station on hold": "העמדה מושהית עד לבדיקה של המורה.",
};
function translate(e: string) { return ERRORS[e] ?? e; }

function Glossary({ items }: { items: { term: string; def: string }[] }) {
  if (!items?.length) return null;
  return (
    <details className="glossary">
      <summary>מילון מונחים</summary>
      <dl>{items.map((x) => <div key={x.term}><dt>{x.term}</dt><dd>{x.def}</dd></div>)}</dl>
    </details>
  );
}

/** The red "problem at the station" button (improvement plan U7): smell, smoke, noise, someone hurt. */
function ProblemButton({ id, act }: { id: string; act: (p: Promise<View>) => void }) {
  return (
    <button className="problem-btn" onClick={() => {
      if (confirm("לעצור את העבודה בעמדה ולקרוא למורה עכשיו?")) act(api.problem(id));
    }}>
      <span aria-hidden="true">⚠</span> בעיה בעמדה
    </button>
  );
}
