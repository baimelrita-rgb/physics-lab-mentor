/**
 * The student tablet, new design (Dec 2026, canvas "מנטור מעבדה · עיצוב חדש לטאבלט").
 *
 * Five steps instead of eight, one task per screen. Every screen ends with a "to continue" bar that lists
 * what is still missing; the button opens only when the list is done. An "i" next to anything that may be
 * unclear opens a short explanation (texts are data: content/channels.yaml, knowledge.yaml, the station
 * brain). "Need the teacher" and "problem at the station" stay in the same place on the side.
 *
 * The server's state machine is unchanged; this file maps its states onto the five steps:
 *   1 הכנה          THEORY, before the safety briefing and the station check are done
 *   2 רקע           THEORY
 *   3 תחזית וצפייה  PREDICT, OBSERVE, HYPOTHESIZE
 *   4 חקירה          EVIDENCE, REASON
 *   5 סיכום          RECHECK, EXIT, CLOSED
 */
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api, ApiError, type Reading, type View, type WhyInfo } from "./api";
import { Chart, fmt, qualityLabel } from "./Chart";
import { HomeLink } from "./HomeLink";
import { countF, countM } from "./texts";

const PHASES = ["הכנה", "רקע", "תחזית וצפייה", "חקירה", "סיכום"];
const HINT_STATES = ["HYPOTHESIZE", "EVIDENCE", "REASON", "RECHECK"];
const DIR_BY_GENDER: Record<string, Record<string, string>> = {
  m: { up: "עולה", down: "יורד", same: "לא משתנה" },
  f: { up: "עולה", down: "יורדת", same: "לא משתנה" },
  fpl: { up: "עולות", down: "יורדות", same: "לא משתנות" },
};
const dirWord = (dir: string, gender = "m") => (DIR_BY_GENDER[gender] ?? DIR_BY_GENDER.m)[dir] ?? dir;
const DIR_ICON: Record<string, string> = { up: "M7 17 17 7M9 7h8v8", down: "M7 7l10 10M17 9v8H9", same: "M4 12h16M15 7l5 5-5 5" };
const EXPECT: [string, string][] = [["up", "יעלה"], ["down", "ירד"], ["same", "לא ישתנה"], ["unsure", "לא בטוחים"]];
const MIN_WORDS = 4;            // the same as content/brains/reasoning.yaml min_own_words

type Act = (p: Promise<View>, ai?: boolean) => Promise<boolean>;
type P = { v: View; act: Act; error: string | null };
type Screen = "safety" | "check" | "theory" | "predict" | "observe" | "evidence" | "reason" | "recheck" | "exit" | "closed";

const PHASE_OF: Record<Screen, number> = { safety: 0, check: 0, theory: 1, predict: 2, observe: 2, evidence: 3, reason: 3, recheck: 4, exit: 4, closed: 4 };
const MENTOR_TIP: Record<Screen, string> = {
  safety: "כמה כללים של העמדה, ואחריהם מתחילים. גם כשעובדים על הקלטה, כדאי לדעת אותם.",
  check: "לפני כל ניסוי בודקים שהמכשירים במצב ההתחלה. ערך קרוב לצפוי נחשב תואם.",
  theory: "מילה עם קו מנוקד? הקישו עליה ותקבלו הסבר קצר.",
  predict: "תחזית היא ניחוש מנומק. בסוף נשווה אותה למה שבאמת קרה, וגם תחזית שלא התקיימה מלמדת משהו.",
  observe: "בחרו את ההסבר שנראה לכם הכי סביר. בשלב הבא תבדקו אותו, ואפשר יהיה להחליף.",
  evidence: "איזה ערוץ יכול להבדיל בין ההשערה שלכם להשערות האחרות? מה הייתם מצפים לראות בו?",
  reason: "נימוק טוב אומר מה השתנה, באיזה ערוץ, ומה לא השתנה. כך אפשר לפסול את ההשערות האחרות.",
  recheck: "מדענים בודקים מסקנה גם על נתונים שלא ראו כשהגיעו אליה. זה מה שעושים עכשיו.",
  exit: "שאלה אחרונה, ואתם מסיימים.",
  closed: "המורה רואה את העבודה שלכם. אפשר להניח את הטאבלט.",
};

/* ---------------------------------------------------------------- shared pieces */

/** The "i": a short explanation that opens on tap (and closes on a second tap or a tap elsewhere). */
export function Tip({ label = "הסבר", children }: { label?: string; children: ReactNode }) {
  return (
    <details className="tip">
      <summary aria-label={label}><span aria-hidden="true">i</span></summary>
      <div className="tip-pop" role="note">{children}</div>
    </details>
  );
}

/** Glossary terms inside a text get a dotted underline and open their definition. */
function withTerms(text: string, glossary: { term: string; def: string }[]): ReactNode[] {
  const terms = [...glossary].sort((a, b) => b.term.length - a.term.length);
  if (!terms.length) return [text];
  const re = new RegExp(`(${terms.map((g) => g.term.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|")})`, "g");
  const used = new Set<string>();
  return text.split(re).map((part, i) => {
    const g = terms.find((x) => x.term === part);
    if (!g || used.has(g.term)) return part;
    used.add(g.term);                     // one underline per term per text is enough
    return <Term key={i} word={part} term={g.term} def={g.def} />;
  });
}

/** Round 2, 5.6: an inline button, not <details>: a block element there swallowed the space after the
 * word ("לעומסהמכני") and broke the line before a comma. */
function Term({ word, term, def }: { word: string; term: string; def: string }) {
  const [open, setOpen] = useState(false);
  return (
    <span className="term-w">
      <button type="button" className="term-b" aria-expanded={open} onClick={() => setOpen(!open)}>{word}</button>
      {open && <span className="tip-pop term-pop" role="note" onClick={() => setOpen(false)}><b>{term}:</b> {def}</span>}
    </span>
  );
}

type BarItem = { ok: boolean; text: string; optional?: boolean; bad?: boolean };

/** One screen: what to do now on top, the work in the middle, "to continue" at the bottom. */
function ScreenFrame({ kicker, title, lead, children, items, go, goLabel, error, wide }: {
  kicker: string; title: string; lead?: ReactNode; children: ReactNode;
  items: BarItem[]; go?: () => void; goLabel?: string; error?: string | null; wide?: boolean;
}) {
  const ready = items.every((i) => i.ok || i.optional);
  return (
    <main className="s2-main">
      <div className={`s2-content ${wide ? "wide" : ""}`}>
        <div className="s2-head">
          <div className="s2-kicker">{kicker}</div>
          <h1 className="s2-title">{title}</h1>
          {lead && <p className="s2-lead">{lead}</p>}
        </div>
        {children}
      </div>
      <div className="s2-bar">
        <div className="s2-bar-text">
          {go && <div className="s2-bar-k">כדי להמשיך</div>}
          <ul className="s2-bar-items">
            {items.map((i) => (
              <li key={i.text} className={i.bad ? "bad" : i.ok ? "ok" : i.optional ? "opt" : ""}>
                <span aria-hidden="true">{i.bad ? "!" : i.ok ? "✓" : "○"}</span> {i.text}
              </li>
            ))}
          </ul>
          {error && <div className="s2-error" role="alert">{translate(error)}</div>}
        </div>
        {go && goLabel && (
          <button type="button" className="s2-go" disabled={!ready} onClick={go}>{goLabel} <span aria-hidden="true">←</span></button>
        )}
      </div>
    </main>
  );
}

/** Reads a text aloud with the browser's Hebrew voice (simple display). Nothing is sent anywhere. */
/** Round 3 (docs/18): read-aloud on every screen, with a playing state and a stop button. */
export function ReadAloud({ text }: { text: string }) {
  const [on, setOn] = useState(false);
  useEffect(() => () => { if (on) window.speechSynthesis?.cancel(); }, [on]);
  if (typeof window === "undefined" || !("speechSynthesis" in window) || !text) return null;
  const stop = () => { window.speechSynthesis.cancel(); setOn(false); };
  const play = () => {
    window.speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(text); u.lang = "he-IL"; u.rate = 0.9;
    u.onend = () => setOn(false); u.onerror = () => setOn(false);
    window.speechSynthesis.speak(u); setOn(true);
  };
  return on
    ? <button type="button" className="s2-ghost sm s2-reading-aloud" aria-live="polite" onClick={stop}><span aria-hidden="true">⏹</span> מקריא… עצירה</button>
    : <button type="button" className="s2-ghost sm" onClick={play}><span aria-hidden="true">🔊</span> הקראה</button>;
}

function chanIndex(v: View) {
  const out: Record<string, { name: string; unit: string; info: string; part: string; open: boolean }> = {};
  for (const g of v.groups) for (const c of g.channels) out[c.key] = { ...c, part: g.title };
  return out;
}

function valueText(p: { value: number | null } | undefined, unit: string) {
  return !p ? "—" : p.value === null ? "חסר" : `${fmt(p.value)} ${unit}`;
}

/* ---------------------------------------------------------------- the station */

export function Station({ id }: { id: string }) {
  const [v, setV] = useState<View | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [foreign, setForeign] = useState(false);
  const [offline, setOffline] = useState(false);
  const fails = useRef(0);
  const prepKey = `lm-prep-${id}`;
  const [prepDone, setPrepDoneRaw] = useState(() => { try { return localStorage.getItem(prepKey) === "1"; } catch { return false; } });
  const setPrepDone = () => { setPrepDoneRaw(true); try { localStorage.setItem(prepKey, "1"); } catch { /* private mode */ } };

  // Round 3 (docs/18): each tablet can turn on large letters for itself (kept on this device only).
  const [big, setBig] = useState(() => { try { return localStorage.getItem("lm-big") === "1"; } catch { return false; } });
  const toggleBig = () => setBig((b) => { try { localStorage.setItem("lm-big", b ? "0" : "1"); } catch { /* private mode */ } return !b; });
  const [thinking, setThinking] = useState(false);     // "המנטור כותב…" while a mentor reply is on its way
  const act: Act = useCallback(async (p, ai) => {
    if (ai) setThinking(true);
    try { setV(await p); setError(null); return true; }
    catch (e) { setError(e instanceof ApiError ? e.message : "שגיאת תקשורת"); return false; }
    finally { if (ai) setThinking(false); }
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

  // Classroom tablet: the screen stays on, and leaving mid-exercise asks first.
  const working = !!v && v.state !== "CLOSED";
  useEffect(() => {
    if (!working || !("wakeLock" in navigator)) return;
    let lock: { release: () => Promise<void> } | null = null;
    const get = async () => { try { lock = await (navigator as any).wakeLock.request("screen"); } catch { /* not allowed */ } };
    const vis = () => { if (document.visibilityState === "visible") get(); };
    get(); document.addEventListener("visibilitychange", vis);
    return () => { document.removeEventListener("visibilitychange", vis); lock?.release().catch(() => {}); };
  }, [working]);
  // Round 3 (docs/18): no empty "leave page?" dialog. Everything is on the server, and the join page
  // offers "back to my station".
  useEffect(() => { try { localStorage.setItem("lm-last-station", id); } catch { /* private mode */ } }, [id]);
  // An open "i" closes when the group taps anywhere else.
  useEffect(() => {
    const close = (e: PointerEvent) => {
      document.querySelectorAll("details.tip[open], details.term[open]").forEach((d) => {
        if (!d.contains(e.target as Node)) d.removeAttribute("open");
      });
    };
    document.addEventListener("pointerdown", close);
    return () => document.removeEventListener("pointerdown", close);
  }, []);

  if (foreign) return (
    <div className="loading foreign">
      <b>העבודה של הקבוצה עברה לטאבלט אחר.</b>
      <span>כל קבוצה עובדת מטאבלט אחד. אם זו טעות, קראו למורה: אפשר להעביר את העבודה בחזרה לטאבלט הזה.</span>
    </div>
  );
  if (!v) return <div className="loading">טוען…</div>;

  if (v.hold) return (
    <div className="hold-screen" role="alertdialog" aria-labelledby="hold-title">
      <div className="hold-sign" aria-hidden="true">✋</div>
      <h1 id="hold-title">עצרו</h1>
      <p>הרחיקו ידיים מהעמדה ואל תגעו בה.</p>
      <p>המורה קיבל/ה הודעה ובדרך אליכם. העבודה תמשיך אחרי שהמורה יבדוק את העמדה.</p>
    </div>
  );

  if (v.merged_into) return (
    <div className="hold-screen ended" role="status">
      <div className="hold-sign" aria-hidden="true">⇄</div>
      <h1>אוחדתם עם {v.merged_into.label}</h1>
      <p>המורה איחד/ה את הקבוצה שלכם עם ״{v.merged_into.label}״. ממשיכים לעבוד יחד בטאבלט של ״{v.merged_into.label}״.</p>
    </div>
  );

  if (v.stopped) return (
    <div className="hold-screen ended" role="status">
      <div className="hold-sign" aria-hidden="true">✓</div>
      <h1>השיעור הסתיים</h1>
      <p>המורה סיים/ה את השיעור. העבודה שלכם נשמרה, ותודה על העבודה!</p>
      <p>אפשר להניח את הטאבלט.</p>
    </div>
  );

  const wantSafety = (v.safety.required || v.practice) && v.safety.briefing.length > 0;
  const wantCheck = (v.station_check.required || v.practice) && v.station_check.items.length > 0;
  const screen: Screen =
    v.state === "THEORY" ? (wantSafety && !v.safety.acked ? "safety" : wantCheck && !(v.station_check.done && prepDone) ? "check" : "theory")
    : v.state === "PREDICT" ? "predict"
    : v.state === "OBSERVE" || v.state === "HYPOTHESIZE" ? "observe"
    : v.state === "EVIDENCE" ? "evidence" : v.state === "REASON" ? "reason"
    : v.state === "RECHECK" ? "recheck" : v.state === "EXIT" ? "exit" : "closed";
  const phase = PHASE_OF[screen];
  const prepParts = (wantSafety ? 1 : 0) + (wantCheck ? 1 : 0);
  const props = { v, act, error };

  return (
    <div className={`station s2 ${v.simple ? "s2-simple" : ""} ${big ? "s2-big-text" : ""}`}>
      <header className="s2-top">
        <div className="s2-top-id">
          {v.practice && <HomeLink />}
          <b>{v.station?.title ?? "עמדה"}</b>
          <span>{v.label} · {v.exercise.number}</span>
        </div>
        <nav aria-label="שלבי התרגיל" className="s2-phases">
          {PHASES.map((name, i) => (
            <span key={name} className={i < phase ? "done" : i === phase ? "cur" : ""} aria-current={i === phase ? "step" : undefined}>
              {i < phase ? "✓" : i + 1} {name}
            </span>
          ))}
        </nav>
        <div className="s2-top-tools">
          <span className={`net ${offline ? "off" : ""}`} aria-hidden="true" />
          <span className="net-text sm" role="status">{offline ? "אין חיבור" : "מחובר"}</span>
          <button className="tb-full" aria-pressed={big} onClick={toggleBig}>{big ? "אותיות רגילות" : "אותיות גדולות"}</button>
          {document.fullscreenEnabled && !document.fullscreenElement && (
            <button className="tb-full" onClick={() => document.documentElement.requestFullscreen().catch(() => {})}>מסך מלא</button>
          )}
        </div>
      </header>
      <div className="sr-only" aria-live="polite">{`שלב ${phase + 1} מתוך 5: ${PHASES[phase]}.${v.paused ? " המורה עצר/ה את העבודה." : ""}${v.held ? " עוצרים לדיון." : ""}`}</div>
      {offline && <div className="offline" role="alert">מתחבר מחדש לשרת… העבודה שלכם שמורה.</div>}
      {v.held && !v.paused && <div className="held">כל הכבוד, הגעתם לנקודת הדיון. המורה עוצר/ת כאן את הכיתה: חשבו מה תגידו, ובקרוב ממשיכים.</div>}

      <div className="s2-body">
        {v.paused && (
          <div className="s2-paused" role="alert"><b>עיניים אל המורה</b><span>העבודה מושהית. ממשיכים כשהמורה מאפשר/ת.</span></div>
        )}
        {screen === "safety" && <SafetyScreen {...props} parts={prepParts} />}
        {screen === "check" && <CheckScreen {...props} parts={prepParts} onDone={setPrepDone} />}
        {screen === "theory" && <TheoryScreen {...props} />}
        {screen === "predict" && <PredictScreen {...props} />}
        {screen === "observe" && <ObserveScreen {...props} />}
        {screen === "evidence" && <EvidenceScreen {...props} />}
        {screen === "reason" && <ReasonScreen {...props} />}
        {screen === "recheck" && <RecheckScreen {...props} />}
        {screen === "exit" && <ExitScreen {...props} />}
        {screen === "closed" && <SummaryScreen {...props} />}
        <Aside v={v} act={act} tip={MENTOR_TIP[screen]} thinking={thinking} />
      </div>
    </div>
  );
}

/* ---------------------------------------------------------------- side panel */

/** The mentor is writing: three dots while a reply is on its way (item 7, "AI גלוי"). */
function Typing() {
  return (
    <div className="s2-typing" role="status" aria-live="polite">
      <span className="s2-dots" aria-hidden="true"><i /><i /><i /></span> המנטור כותב…
    </div>
  );
}

/** "למה שאלת את זה?": the teaching move behind a reply, and who phrased it. */
export function Why({ why, q = "למה שאלת את זה?" }: { why?: Partial<WhyInfo> | null; q?: string }) {
  const [open, setOpen] = useState(false);
  if (!why?.why) return null;
  return (
    <div className="s2-why">
      <div className="s2-why-row">
        <button type="button" className="s2-why-btn" aria-expanded={open} onClick={() => setOpen(!open)}>{q}</button>
        {why.source === "llm" && !String(why.source_label).includes("מדומה") && <span className={`s2-src ${why.source}`}>ניסוח של המנטור</span>}
      </div>
      {open && <p className="s2-why-text">{why.why}</p>}
    </div>
  );
}

/** Round 2, 3.6: an in-app dialog instead of the browser's confirm, with the kind of problem. */
function ProblemDialog({ v, act, onClose }: { v: View; act: Act; onClose: () => void }) {
  const [kind, setKind] = useState<"danger" | "tablet" | "other" | null>(null);
  const [text, setText] = useState("");
  const send = async () => { if (kind && (await act(api.problem(v.id, text, kind)))) onClose(); };
  const opts: [typeof kind, string, string][] = [
    ["danger", "סכנה בעמדה", "ריח, עשן, רעש חריג, משהו חם או שבור. העבודה נעצרת מיד."],
    ["tablet", "הטאבלט או המסך לא עובדים", "המורה מקבל/ת הודעה. ממשיכים לעבוד כשאפשר."],
    ["other", "משהו אחר", "כתבו בקצרה מה קרה."],
  ];
  return (
    <div className="s2-modal-bg" role="dialog" aria-modal="true" aria-labelledby="prob-h" onClick={onClose}>
      <div className="s2-modal" onClick={(e) => e.stopPropagation()}>
        <h2 id="prob-h">מה הבעיה?</h2>
        <div className="s2-prob-opts">
          {opts.map(([k, t, d]) => (
            <button key={k} type="button" className={`s2-prob ${k} ${kind === k ? "sel" : ""}`} aria-pressed={kind === k} onClick={() => setKind(k)}>
              <b>{t}</b><span>{d}</span>
            </button>
          ))}
        </div>
        {kind && kind !== "danger" && (
          <input className="s2-prob-text" maxLength={120} placeholder="מה קרה? (לא חובה)" value={text} onChange={(e) => setText(e.target.value)} />
        )}
        <div className="s2-modal-actions">
          <button type="button" className="s2-ghost" onClick={onClose}>ביטול</button>
          <button type="button" className={kind === "danger" ? "s2-stop" : "s2-go-btn"} disabled={!kind} onClick={send}>
            {kind === "danger" ? "לעצור ולקרוא למורה" : "לשלוח למורה"}</button>
        </div>
      </div>
    </div>
  );
}

function Aside({ v, act, tip, thinking }: { v: View; act: Act; tip: string; thinking: boolean }) {
  const hintsLeft = v.hints.left ?? v.hints.quota - v.hints.used;
  const [problem, setProblem] = useState(false);
  return (
    <aside className="s2-aside" aria-label="מנטור ועזרה">
      <div className="s2-aside-scroll">
        <div className="s2-aside-k">המנטור</div>
        {/* Round 2, 5.2: the group's own question above the answer, and the two before it. */}
        {v.mentor_reply && (v.chat ?? []).slice(0, -1).map((m, k) => (
          <div key={k} className="s2-chat-old"><p className="s2-chat-q">{m.q}</p><p className="s2-a">{m.a}</p></div>
        ))}
        {v.mentor_reply && v.chat?.length ? <p className="s2-chat-q">{v.chat[v.chat.length - 1].q}</p> : null}
        {thinking ? <Typing /> : <p className="s2-bubble">{v.mentor_reply?.text ?? tip}</p>}
        {!thinking && <ReadAloud text={v.mentor_reply?.text ?? tip} />}
        {!thinking && v.mentor_reply && <Why why={v.mentor_reply} />}
        {!thinking && v.mentor_reply && v.mentor_reply.chips.length > 0 && (
          <div className="s2-chips">
            {v.mentor_reply.chips.map((c) => <button key={c} type="button" className="s2-chip" onClick={() => act(api.ask(v.id, c), true)}>{c}</button>)}
          </div>
        )}
        {v.lesson_closed && v.state !== "CLOSED" && <div className="note teacher"><div className="muted sm">מהמורה</div>השיעור הסתיים. אפשר לסיים את השלב שאתם בו.</div>}
        {/* Round 3: every message from the teacher stays, newest first, in every step. */}
        {(v.messages?.length ?? 0) > 0 && (
          <div className="note teacher s2-msgs">
            <div className="muted sm">{v.messages!.length === 1 ? "הודעה מהמורה" : "הודעות מהמורה"}</div>
            {[...v.messages!].reverse().slice(0, 3).map((m, i) => <p key={i} className={i ? "old" : ""}>{m}</p>)}
            <ReadAloud text={v.messages![v.messages!.length - 1]} />
          </div>
        )}
        {!v.messages?.length && v.note_from_teacher && <div className="note teacher"><div className="muted sm">הודעה מהמורה</div>{v.note_from_teacher}</div>}
        {v.hints.given.map((h, i) => (
          <div key={i} className="hint"><span className="badge">{v.hints.sources[i] === "teacher" ? "רמז מהמורה" : `רמז ${v.hints.sources.slice(0, i + 1).filter((x) => x === "student").length}`}</span><p>{h}</p><ReadAloud text={h} />
            <Why why={v.hints.why?.[i]} q="למה הרמז הזה?" /></div>
        ))}
        {HINT_STATES.includes(v.state) && (
          <button type="button" className="s2-ghost" disabled={hintsLeft <= 0 || (v.hints.wait ?? 0) > 0} onClick={() => act(api.hint(v.id), true)}>
            רמז · {hintsLeft <= 0 ? "אין רמזים נוספים" : (v.hints.wait ?? 0) > 0 ? `הרמז הבא בעוד ${v.hints.wait} שניות: נסו בינתיים בעצמכם` : `נשארו ${hintsLeft}`}
          </button>
        )}
        {v.can_ask && <AskBox v={v} act={act} />}
      </div>
      {(v.state !== "CLOSED" || v.hand) && (
        <div className="s2-sos">
          <button className={`hand-btn ${v.hand ? "on" : ""}`} aria-pressed={v.hand} onClick={() => act(api.hand(v.id, !v.hand))}>
            <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M18 11V6a2 2 0 0 0-4 0v5" /><path d="M14 10V4a2 2 0 0 0-4 0v6" /><path d="M10 10.5V6a2 2 0 0 0-4 0v8" /><path d="M18 8a2 2 0 1 1 4 0v6a8 8 0 0 1-8 8h-2c-2.8 0-4.5-.86-5.99-2.34l-3.6-3.6a2 2 0 0 1 2.83-2.82L7 15" /></svg>
            {v.hand ? "ביקשתם את המורה · ביטול" : "צריכים את המורה"}
          </button>
          <button className="problem-btn" onClick={() => setProblem(true)}>
            <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3" /><path d="M12 9v4" /><path d="M12 17h.01" /></svg>
            בעיה בעמדה
          </button>
          {problem && <ProblemDialog v={v} act={act} onClose={() => setProblem(false)} />}
        </div>
      )}
    </aside>
  );
}

function AskBox({ v, act }: { v: View; act: Act }) {
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const send = async () => {
    if (!q.trim()) return;
    setBusy(true); await act(api.ask(v.id, q), true); setBusy(false); setQ("");
  };
  return (
    <div className="s2-ask">
      <label htmlFor="ask" className="sr-only">שאלה למנטור</label>
      <input id="ask" maxLength={300} placeholder="שאלה למנטור" value={q} onChange={(e) => setQ(e.target.value)}
             onKeyDown={(e) => { if (e.key === "Enter") send(); }} />
      <button type="button" className="s2-ghost" disabled={busy || !q.trim()} onClick={send}>{busy ? "…" : "שאלו"}</button>
    </div>
  );
}

/* ---------------------------------------------------------------- 1 · preparation */

function SafetyScreen({ v, act, error, parts }: P & { parts: number }) {
  const rules = v.safety.briefing;
  const [ok, setOkRaw] = useState<boolean[]>(() => {
    const kept = v.ui?.safety as boolean[] | undefined;
    return rules.map((_, i) => !!kept?.[i]);
  });
  const setOk = (n: boolean[]) => { setOkRaw(n); api.ui(v.id, "safety", n); };
  const count = ok.filter(Boolean).length;
  return (
    <ScreenFrame kicker={`הכנה · חלק 1 מתוך ${parts}`} title="בטיחות בעמדה" lead="קראו כל כלל בקול, ולחצו ״הבנו״."
      items={[{ ok: count === rules.length, text: `סמנו ״הבנו״ בכל ${rules.length} הכללים · ${count} מתוך ${rules.length}` }]}
      goLabel={parts > 1 ? "המשך: בדיקת העמדה" : "המשך: רקע"} go={() => act(api.safetyAck(v.id))} error={error}>
      <ReadAloud text={rules.map((r) => r.text).join(". ")} />
      <ul className="s2-list">
        {rules.map((r, i) => (
          <li key={r.text} className="s2-row">
            <span className="s2-badge warn" aria-hidden="true">{r.icon}</span>
            <span className="s2-row-text">{r.text}{r.why && <Tip label="למה זה חשוב">{r.why}</Tip>}</span>
            <button type="button" className={`s2-toggle ${ok[i] ? "on" : ""}`} aria-pressed={ok[i]}
                    onClick={() => setOk(ok.map((x, k) => (k === i ? !x : x)))}>{ok[i] ? "✓ הבנו" : "הבנו"}</button>
          </li>
        ))}
      </ul>
    </ScreenFrame>
  );
}

function CheckScreen({ v, act, error, parts, onDone }: P & { parts: number; onDone: () => void }) {
  const items = v.station_check.items;
  const done = items.filter((i) => i.result === "ok").length;
  const bad = items.filter((i) => i.result === "bad");
  const set = (key: string, r: "ok" | "bad" | null) => act(api.stationCheck(v.id, key, r));
  return (
    <ScreenFrame kicker={`הכנה · חלק ${parts} מתוך ${parts}`} title="בדיקת העמדה"
      lead={<>העמדה הוכנה לשיעור. הסתכלו על הצגים בעמדה, והשוו כל ערך לערך הצפוי.
        <Tip label="מה מותר לעשות בעמדה">לא לוחצים על שום כפתור בעמדה: רק מסתכלים על הצגים. ערך קרוב לצפוי, בהפרש קטן, נחשב תואם.</Tip></>}
      items={bad.length ? [{ ok: false, bad: true, text: `${bad.map((b) => b.what).join(", ")} לא תואם: המורה קיבל/ה הודעה. אחרי התיקון סמנו שוב.` }]
        : [{ ok: done === items.length, text: `סמנו את ${items.length} הבדיקות · ${done} מתוך ${items.length}` }]}
      goLabel="המשך: רקע" go={onDone} error={error}>
      {v.station && (
        <ol className="s2-path" aria-label="מסלול האנרגיה בעמדה">
          {v.station.path.map((p, i) => <li key={p.id}>{i > 0 && <span aria-hidden="true">←</span>}{p.name}</li>)}
        </ol>
      )}
      <ul className="s2-list">
        {items.map((it, i) => (
          <li key={it.key} className={`s2-row ${it.result ?? ""}`}>
            <span className="s2-badge" aria-hidden="true">{i + 1}</span>
            <span className="s2-row-text col">
              <span><b>{it.what}</b><Tip label="איפה רואים את זה">{it.info}</Tip></span>
              <span className="muted">{it.display}</span>
            </span>
            <span className="s2-expect"><span className="muted sm">צפוי</span><b dir="ltr">{it.expect}</b></span>
            {it.result === "ok" && <span className="s2-state ok">✓ תואם <button type="button" className="s2-link" onClick={() => set(it.key, null)}>שינוי</button></span>}
            {it.result === "bad" && <span className="s2-state bad">✗ לא תואם · המורה בדרך <button type="button" className="s2-link" onClick={() => set(it.key, null)}>שינוי</button></span>}
            {!it.result && (
              <span className="s2-pair">
                <button type="button" className="s2-toggle okc" onClick={() => set(it.key, "ok")}>✓ תואם</button>
                <button type="button" className="s2-toggle badc" onClick={() => set(it.key, "bad")}>✗ לא תואם</button>
              </span>
            )}
          </li>
        ))}
      </ul>
    </ScreenFrame>
  );
}

/* ---------------------------------------------------------------- 2 · background */

function TheoryScreen({ v, act, error }: P) {
  const ex = v.exercise;
  const kept = (v.ui?.cards as boolean[] | undefined) ?? [];
  const [i, setI] = useState(() => Math.min(Number(v.ui?.card ?? 0), ex.cards.length - 1));
  const [seen, setSeen] = useState<boolean[]>(() => ex.cards.map((_, k) => k === 0 || !!kept[k] || !!v.theory_answer?.correct));
  const [wrong, setWrong] = useState(() => (v.theory_answer && !v.theory_answer.correct ? v.theory_tries ?? 0 : 0));
  const go = (k: number) => {
    const n = Math.max(0, Math.min(ex.cards.length - 1, k));
    setI(n);
    setSeen((s) => { const next = s.map((x, j) => x || j === n); api.ui(v.id, "cards", next); return next; });
    api.ui(v.id, "card", n);
  };
  const card = ex.cards[i];
  // docs/19: the level (or the simple display) puts the formula behind the "i"
  const tipFormula = v.simple || card.formula_mode === "tip";
  const answered = v.theory_answer;
  const allSeen = seen.every(Boolean);
  const passed = !!answered?.correct || wrong >= 2;      // plan L7: after two tries the group may go on
  const hl = ex.cards.findIndex((c) => c.id === ex.check.highlight_card);
  return (
    <ScreenFrame kicker="רקע" title="מה צריך לדעת לפני שמתחילים" wide
      items={[{ ok: allSeen, text: ex.cards.length === 1 ? "קראתם את הכרטיס" : `קראתם את כל ${ex.cards.length} הכרטיסים` },
              { ok: passed, text: !answered?.correct && wrong >= 2
                  ? (allSeen ? "ניסיתם פעמיים: אפשר להמשיך" : "ניסיתם פעמיים: אחרי שתקראו את כל הכרטיסים אפשר להמשיך")
                  : "עניתם נכון על שאלת ההבנה" }]}
      goLabel="המשך: תחזית" go={() => act(api.advance(v.id))} error={error}>
      <article className="s2-card">
        <div className="s2-card-head"><h2>{card.title}</h2><span className="muted">כרטיס {i + 1} מתוך {ex.cards.length}</span></div>
        <p className="s2-card-body">{withTerms(card.body, v.glossary)}</p>
        <div><ReadAloud text={`${card.title}. ${card.body}`} /></div>
        {card.formula && !tipFormula && <div className="s2-formula" dir="ltr">{card.formula}</div>}
        {card.formula_note && !tipFormula && <div className="muted sm">{card.formula_note}</div>}
        {/* Round 3 (docs/18): in the simple display the formula is one tap away, not on the card. */}
        {card.formula && tipFormula && (
          <div className="s2-formula-tip"><span className="muted sm">רוצים לראות את הנוסחה?</span>
            <Tip label="הנוסחה"><span dir="ltr" className="s2-formula">{card.formula}</span>{card.formula_note && <span className="sm"> {card.formula_note}</span>}</Tip></div>
        )}
        <div className="s2-card-nav">
          <button type="button" className="s2-ghost" disabled={i === 0} onClick={() => go(i - 1)}>→ הכרטיס הקודם</button>
          <span className="s2-carddots"><span aria-hidden="true">{ex.cards.map((_, k) => <i key={k} className={k === i ? "cur" : seen[k] ? "seen" : ""} />)}</span></span>
          {i < ex.cards.length - 1
            ? <button type="button" className="s2-next" onClick={() => go(i + 1)}>הכרטיס הבא ←</button>
            : <span className="muted sm">זה הכרטיס האחרון</span>}
        </div>
      </article>
      <section className="s2-q" aria-labelledby="q">
        <h2 id="q">שאלת הבנה: {ex.check.question}</h2>
        <ReadAloud text={`${ex.check.question} ${ex.check.choices.join(". ")}`} />
        <div className="s2-opts">
          {ex.check.choices.map((c, k) => {
            const sel = answered?.choice === k;
            return (
              <button key={c} type="button" className={`s2-opt ${sel ? (answered!.correct ? "right" : "wrong") : ""}`} aria-pressed={sel}
                      onClick={async () => { const was = answered?.choice; if (await act(api.theory(v.id, k)) && k !== was) setWrong((w) => w + 1); }}>{c}</button>
            );
          })}
        </div>
        {answered && !answered.correct && (
          <div className="note warn">לא בדיוק. קראו שוב את כרטיס {hl + 1} (״{ex.cards[hl]?.title}״) ונסו שוב.{" "}
            {hl >= 0 && hl !== i && <button type="button" className="s2-link" onClick={() => go(hl)}>לכרטיס</button>}</div>
        )}
        {ex.check.explain && <div className="note info"><b>איך מגיעים לתשובה:</b> {ex.check.explain}</div>}
        {answered?.correct && <div className="note ok">נכון! יפה מאוד.</div>}
      </section>
    </ScreenFrame>
  );
}

/* ---------------------------------------------------------------- 3 · prediction and observation */

function PredictScreen({ v, act, error }: P) {
  const draft = v.ui?.predict as { dirs?: Record<string, string>; text?: string } | undefined;
  const [dirs, setDirsRaw] = useState<Record<string, string>>(v.prediction?.directions ?? draft?.dirs ?? {});
  const [text, setTextRaw] = useState(v.prediction?.text ?? draft?.text ?? "");
  const setDirs = (d: Record<string, string>) => { setDirsRaw(d); api.ui(v.id, "predict", { dirs: d, text }); };
  const setText = (t: string) => { setTextRaw(t); api.ui(v.id, "predict", { dirs, text: t }); };
  const idx = chanIndex(v);
  const chans = v.exercise.predict_channels;
  const chosen = chans.filter((c) => dirs[c.key]).length;
  return (
    <ScreenFrame kicker="תחזית וצפייה · חלק 1 מתוך 2" title="מה לדעתכם יקרה?"
      lead={<>{v.mentor} אין כאן תשובה נכונה או לא נכונה.</>}
      items={[{ ok: chosen === chans.length, text: `בחרו תחזית לכל אחד מ־${chans.length} הערכים · ${chosen} מתוך ${chans.length}` }]}
      goLabel="שמרו ובואו נצפה" error={error}
      go={async () => { if (await act(api.predict(v.id, dirs, text))) await act(api.advance(v.id)); }}>
      <ReadAloud text={v.mentor} />
      <ul className="s2-list">
        {chans.map((c) => (
          <li key={c.key} className="s2-row">
            <span className="s2-row-name"><b>{c.name}</b>{idx[c.key]?.info && <Tip label="מה זה">{idx[c.key].info}</Tip>}</span>
            <span className="s2-opts grow">
              {["up", "down", "same"].map((d) => (
                <button key={d} type="button" className={`s2-opt ${dirs[c.key] === d ? "sel" : ""}`} aria-pressed={dirs[c.key] === d}
                        onClick={() => setDirs({ ...dirs, [c.key]: d })}>
                  <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={DIR_ICON[d]} /></svg>
                  {dirWord(d, c.gender)}
                </button>
              ))}
            </span>
          </li>
        ))}
      </ul>
      <div className="s2-notice">
        <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M3 3v18h18" /><path d="m7 15 4-4 3 3 5-6" /></svg>
        עוד אין גרף, וזה בכוונה: קודם מנחשים, ורק אחר כך רואים את הנתונים.
      </div>
      <details className="s2-more">
        <summary>רוצים להסביר למה? (לא חובה)</summary>
        <label htmlFor="ptext" className="muted">כתבו משפט אחד</label>
        <textarea id="ptext" rows={2} maxLength={300} value={text} onChange={(e) => setText(e.target.value)} />
      </details>
    </ScreenFrame>
  );
}

function HypothesisPicker({ v, onPick }: { v: View; onPick: (code: string) => void }) {
  return (
    <div className="s2-hyps">
      {v.exercise.hypotheses.map((h) => (
        <div key={h.code} className={`s2-hyp ${v.hypothesis === h.code ? "sel" : ""}`}>
          <button type="button" aria-pressed={v.hypothesis === h.code} onClick={() => onPick(h.code)}>
            <span aria-hidden="true">{v.hypothesis === h.code ? "●" : "○"}</span> {h.label}
          </button>
          {h.explain && <Tip label="מה זה אומר">{h.explain}</Tip>}
        </div>
      ))}
    </div>
  );
}

function ObserveScreen({ v, act, error }: P) {
  const ex = v.exercise;
  const reached = v.visible_t >= ex.stop_s;
  const key = Object.keys(v.series)[0];
  // At the stop point the server moves on to the hypothesis step by itself (hints and questions open there).
  const moved = useRef(false);
  useEffect(() => {
    if (v.state === "OBSERVE" && reached && !v.paused && !v.held && !moved.current) {
      moved.current = true;
      act(api.advance(v.id)).then((ok) => { if (!ok) moved.current = false; });
    }
  }, [v.state, reached, v.paused, v.held, v.id, act]);
  // Round 3: after a refresh the recording may already be at the stop; the group can watch it again.
  const [replay, setReplay] = useState<number | null>(null);
  const timer = useRef<number | null>(null);
  useEffect(() => () => { if (timer.current) window.clearInterval(timer.current); }, []);
  const startReplay = () => {
    setReplay(0);
    timer.current = window.setInterval(() => setReplay((t) => {
      if (t === null || t + 1 >= ex.stop_s) { if (timer.current) window.clearInterval(timer.current); timer.current = null; return null; }
      return t + 1;
    }), 250);
  };
  const pick = async (code: string) => {
    if (v.state === "OBSERVE" && !(await act(api.advance(v.id)))) return;
    await act(api.hypothesis(v.id, code));
  };
  return (
    <ScreenFrame kicker="תחזית וצפייה · חלק 2 מתוך 2" title={reached ? "מה ראיתם? בחרו השערה" : "צופים בהקלטה"} lead={!reached ? v.mentor : undefined}
      items={[{ ok: reached, text: reached ? "צפיתם עד רגע העצירה" : `ההקלטה מתנגנת · שנייה ${Math.max(v.visible_t, 0)} מתוך ${ex.stop_s}` },
              { ok: !!v.hypothesis, text: "בחרתם השערה אחת" }]}
      goLabel="המשך: בודקים בנתונים" go={() => act(api.advance(v.id))} error={error} wide>
      {key && (
        <figure className="s2-figure">
          <figcaption>
            <span><b>{v.series[key].name}</b> <span className="muted">({v.series[key].unit})</span>
              <Tip label="איך קוראים את הגרף">הזמן מתקדם משמאל לימין, בשניות. הקו המקווקו = הרגע הנוכחי. ההקלטה נעצרת ברגע העצירה, ואת ההמשך תראו בסוף.</Tip></span>
            {reached ? <span className="s2-pill ok">✓ ההקלטה הגיעה לרגע העצירה</span> : <span className="s2-pill">שנייה {Math.max(v.visible_t, 0)}</span>}
          </figcaption>
          <Chart name={v.series[key].name} unit={v.series[key].unit} points={v.series[key].points} duration={ex.duration}
                 visibleT={replay ?? v.visible_t} windows={{ before: ex.windows.before, after: ex.windows.after }} color="#15191E" cursor={null}
                 runs={v.recording.runs.length > 1 ? v.recording.runs : []} legend />
          {reached && (
            <button type="button" className="s2-ghost s2-replay" disabled={replay !== null} onClick={startReplay}>
              {replay !== null ? `▶ מנגן שוב… שנייה ${replay}` : "↺ צפו שוב בהקלטה"}</button>
          )}
        </figure>
      )}
      {reached && (
        <fieldset className="s2-fieldset">
          <legend>מה לדעתכם גרם לשינוי?</legend>
          <HypothesisPicker v={v} onPick={pick} />
        </fieldset>
      )}
    </ScreenFrame>
  );
}

/* ---------------------------------------------------------------- 4 · investigation */

function useSelectedChannel(v: View) {
  const open = Object.keys(v.series);
  // Round 3: the channel on screen is kept on the server, so a refresh comes back to it.
  const saved = typeof v.ui?.channel === "string" ? (v.ui.channel as string) : null;
  const [sel, setSelRaw] = useState<string | null>(saved);
  const setSel = (k: string | null) => { setSelRaw(k); if (k) api.ui(v.id, "channel", k); };
  const cur = sel ?? open[open.length - 1] ?? null;
  return [cur, setSel] as const;
}

function HypothesisLine({ v, act, canChange }: { v: View; act: Act; canChange: boolean }) {
  const [open, setOpen] = useState(false);
  const hyp = v.exercise.hypotheses.find((h) => h.code === v.hypothesis);
  return (
    <div className="s2-hypline">
      <span className="muted">ההשערה שלכם</span><b>{hyp?.label ?? "—"}</b>
      {canChange && <button type="button" className="s2-ghost sm" onClick={() => setOpen(!open)} aria-expanded={open}>{open ? "סגירה" : "שנו השערה"}</button>}
      {open && (
        <div className="s2-hyp-pop">
          <div className="muted sm">הקריאות שאספתם נשארות.</div>
          <HypothesisPicker v={v} onPick={async (c) => { if (await act(api.hypothesis(v.id, c))) setOpen(false); }} />
        </div>
      )}
    </div>
  );
}

function EvidenceScreen({ v, act, error }: P) {
  const ex = v.exercise;
  const idx = chanIndex(v);
  const [cur, setCur] = useSelectedChannel(v);
  const [pending, setPending] = useState<string | null>(null);
  const [more, setMore] = useState(false);
  const [cursor, setCursor] = useState<number | null>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const available = Object.keys(idx);
  const primaryAll = [...new Set([...Object.keys(v.series), ...ex.predict_channels.map((c) => c.key)])].filter((k) => available.includes(k));
  const primary = v.simple ? primaryAll.slice(0, 4) : primaryAll;        // simple display: at most four channels (plan U3)
  const rest = v.simple ? [] : available.filter((k) => !primary.includes(k));
  const shown = cur && v.series[cur] ? cur : null;
  const tBefore = Math.round((ex.windows.before[0] + ex.windows.before[1]) / 2);
  const tAfter = Math.min(v.visible_t, Math.round((ex.windows.after[0] + ex.windows.after[1]) / 2));
  const point = (k: string, t: number) => v.series[k]?.points.find((p) => p.t === t);
  const save = async (k: string, t: number) => {
    const name = idx[k].name;
    if (v.readings.some((r) => r.channel === k && r.t === t)) { setSaved(`הקריאה הזו כבר שמורה: ${name} בשנייה ${t}`); return; }
    if (await act(api.reading(v.id, k, t))) setSaved(`נשמר: ${name} ${valueText(point(k, t), idx[k].unit)} בשנייה ${t}`);
  };
  const pick = (k: string) => { setCursor(null); setSaved(null); if (v.series[k]) { setCur(k); setPending(null); } else setPending(k); };
  const n = v.readings.length;
  const min = v.min_readings;
  const pair = Object.keys(v.series).some((k) =>
    v.readings.some((r) => r.channel === k && r.t >= ex.windows.before[0] && r.t <= ex.windows.before[1]) &&
    v.readings.some((r) => r.channel === k && r.t >= ex.windows.after[0] && r.t <= ex.windows.after[1]));
  const rejected = v.feedback && !v.feedback.passed ? v.feedback : null;
  const chanButton = (k: string) => (
    <div key={k} className="s2-chan-row">
      <button type="button" className={`s2-chan ${k === (pending ?? shown) ? "sel" : ""}`} aria-pressed={k === (pending ?? shown)} onClick={() => pick(k)}>
        <span>{idx[k].name}</span><span className="sm">{idx[k].part}{idx[k].open ? " · פתוח" : ""}</span>
      </button>
      {idx[k].info && <Tip label="מה הערוץ מודד">{idx[k].info}</Tip>}
    </div>
  );
  return (
    <ScreenFrame kicker="חקירה · חלק 1 מתוך 2" title="בדקו את ההשערה בנתונים" wide error={error}
      items={min > 0 ? [{ ok: n >= min, text: `לפחות ${min} קריאות (${n})` },
                        { ok: pair, optional: true, text: "מומלץ: מאותו ערוץ, קריאה ״לפני״ וגם ״אחרי״" }]
                     : [{ ok: true, text: "בהשערה ״אין די ראיות״ אפשר להמשיך גם בלי קריאות" }]}
      goLabel="המשך: כותבים נימוק" go={() => act(api.advance(v.id))}>
      <HypothesisLine v={v} act={act} canChange />
      {rejected && (
        <div className="s2-alert warn" role="status">
          <b>עוד צעד אחד</b>
          <p>{rejected.message}</p><ReadAloud text={rejected.message} />
          <Why why={rejected} q="למה המנטור כתב את זה?" />
          <span className="sm">מה עושים: שומרים בגרף את הקריאה שחסרה, ואז חוזרים לנימוק. הקריאות החדשות יסומנו בו מראש.</span>
        </div>
      )}
      {v.contradiction && (
        <div className="s2-alert warn" role="status">
          <p>{v.contradiction.text}</p>
          <button type="button" className="s2-ghost sm" onClick={() => act(api.keepHypothesis(v.id))}>נשארים עם ההשערה</button>
        </div>
      )}
      <div className="s2-work">
        <nav className="s2-chans" aria-label="ערוצים">
          <div className="s2-chans-head"><b>איזה ערוץ לבדוק?</b>
            <Tip label="מה זה ערוץ">ערוץ = מדידה אחת בעמדה, למשל מהירות או תדר. בוחרים ערוץ, והגרף שלו מופיע באמצע.</Tip></div>
          {primary.map(chanButton)}
          {rest.length > 0 && (
            <button type="button" className="s2-more-btn" aria-expanded={more} onClick={() => setMore(!more)}>{more ? "פחות ערוצים" : `+ עוד ${rest.length} ערוצים`}</button>
          )}
          {more && rest.map(chanButton)}
        </nav>
        <section className="s2-graph" aria-label="גרף">
          {pending ? (
            <div className="s2-expect-card">
              <b>לפני שרואים את {idx[pending].name}: מה אתם מצפים לראות אחרי השינוי?</b>
              <div className="s2-opts">
                {EXPECT.map(([k, label]) => (
                  <button key={k} type="button" className="s2-opt"
                          onClick={async () => { if (await act(api.open(v.id, pending, k))) { setCur(pending); setPending(null); } }}>{label}</button>
                ))}
              </div>
            </div>
          ) : shown ? (
            <>
              <figure className="s2-figure">
                <figcaption>
                  <span><b>{v.series[shown].name}</b> <span className="muted">({v.series[shown].unit})</span></span>
                  <span className="s2-legend">
                    <Tip label="איך שומרים קריאה">הכפתורים למטה שומרים קריאה מאמצע כל אזור. רוצים שנייה אחרת? גררו על הגרף, ולחצו ״שמרו בשנייה הזו״.</Tip></span>
                </figcaption>
                <Chart name={v.series[shown].name} unit={v.series[shown].unit} points={v.series[shown].points} duration={ex.duration}
                       visibleT={v.visible_t} windows={{ before: ex.windows.before, after: ex.windows.after }} color="#15191E"
                       cursor={cursor} onCursor={setCursor} sketch={v.prediction?.sketch?.[shown]}
                       runs={v.recording.runs.length > 1 ? v.recording.runs : []} legend />
              </figure>
              <div className="s2-save">
                <button type="button" className="s2-save-btn before" onClick={() => save(shown, tBefore)}>
                  ＋ שמרו קריאה ״לפני״ <span>שנייה {tBefore} · <bdi dir="ltr">{valueText(point(shown, tBefore), v.series[shown].unit)}</bdi></span></button>
                <button type="button" className="s2-save-btn after" onClick={() => save(shown, tAfter)}>
                  ＋ שמרו קריאה ״אחרי״ <span>שנייה {tAfter} · <bdi dir="ltr">{valueText(point(shown, tAfter), v.series[shown].unit)}</bdi></span></button>
                {cursor !== null && (
                  <button type="button" className="s2-ghost" onClick={() => save(shown, cursor)}>
                    ＋ שמרו בשנייה הזו ({cursor} · <bdi dir="ltr">{valueText(point(shown, cursor), v.series[shown].unit)}</bdi>)</button>
                )}
              </div>
            </>
          ) : <div className="s2-notice">בחרו ערוץ מהרשימה כדי לראות את הגרף שלו.</div>}
          <Tray v={v} act={act} saved={saved} />
        </section>
      </div>
    </ScreenFrame>
  );
}

function Tray({ v, act, saved, removable = true }: { v: View; act: Act; saved?: string | null; removable?: boolean }) {
  return (
    <div className="s2-tray">
      <b>הקריאות שלכם</b>
      <Tip label="מה זו קריאה">קריאה = מספר אחד מהגרף, ברגע מסוים. בנימוק תסמנו את הקריאות כדי להראות על מה אתם מתבססים.</Tip>
      {!v.readings.length && <span className="muted">עוד אין קריאות.</span>}
      {v.readings.map((r) => (
        <span key={r.id} className={`s2-reading q-${r.quality}`}>
          {phaseTag(v, r.t)}{readingText(r)}
          {removable && <button type="button" className="x" aria-label={`הסירו את הקריאה ${r.name} בשנייה ${r.t}`} onClick={() => act(api.removeReading(v.id, r.id))}>×</button>}
        </span>
      ))}
      {saved && <span className="s2-saved" role="status">✓ {saved}</span>}
    </div>
  );
}

/** Round 3: the reading's place in the recording in words, so before/after is not told by colour alone. */
function phaseTag(v: View, t: number) {
  const w = v.exercise.windows;
  const tag = t >= v.exercise.stop_s ? "המשך" : t <= w.before[1] ? "לפני" : t >= w.after[0] ? "אחרי" : null;
  return tag ? <b className="s2-phase">{tag}: </b> : null;
}

function readingText(r: Reading) {
  const val = r.value === null ? "חסר" : `${fmt(r.value)} ${r.unit}`;
  return <>{r.name} · שנייה {r.t} · <bdi dir="ltr">{val}</bdi>{r.quality !== "ok" && <> · {qualityLabel(r.quality, r.age_s)}</>}</>;
}

function ReasonScreen({ v, act, error }: P) {
  const draftKey = `lm-draft-${v.id}`;
  const [text, setTextRaw] = useState(() => { try { return localStorage.getItem(draftKey) ?? ""; } catch { return ""; } });
  const setText = (t: string) => { setTextRaw(t); try { localStorage.setItem(draftKey, t); } catch { /* private mode */ } };
  // Round 3 (docs/18): when the measurement itself is the story (a missing or stale value), that reading is
  // the evidence, so every saved reading starts marked; otherwise the good ones do.
  // The kind of the hypothesis comes from brain 1 (fault: the measurement is the story; none: "the data do not decide").
  const hypKind = v.exercise.hypotheses.find((h) => h.code === v.hypothesis)?.kind;
  const faultStory = hypKind === "fault" || hypKind === "none";
  const [cited, setCited] = useState<string[]>(() => v.readings.filter((r) => faultStory || r.quality === "ok").map((r) => r.id));
  const insufficient = hypKind === "none";
  const minCited = insufficient ? 0 : 2;
  // Same count as the server: the sentence starters are not the group's words; V, W and numbers are.
  const words = useMemo(() => {
    let t = text;
    for (const s of ["לפני השינוי ראינו ש", "ואחרי השינוי", "לכן ההשערה שלנו"]) t = t.split(s).join(" ");
    return (t.match(/[א-ת״"']+|[A-Za-z]+|\d+(?:[.,]\d+)*/g) ?? []).filter((w) => !/^\d/.test(w)).length;
  }, [text]);
  const minWords = insufficient || v.simple ? 3 : MIN_WORDS;
  const box = useRef<HTMLTextAreaElement>(null);
  const previous = v.feedback && !v.feedback.passed ? v.feedback : null;
  const starters = ["לפני השינוי ראינו ש", "ואחרי השינוי", "לכן ההשערה שלנו"];
  return (
    <ScreenFrame kicker="חקירה · חלק 2 מתוך 2" title="למה אתם חושבים כך?" error={error}
      items={[...(minCited ? [{ ok: cited.length >= minCited, text: `לפחות ${minCited} קריאות מסומנות (${cited.length})` }] : []),
              { ok: words >= minWords, text: `נימוק במילים שלכם (${minWords} מילים לפחות)` }]}
      goLabel="שלחו נימוק" go={() => act(api.reason(v.id, text, cited), true)}>
      <HypothesisLine v={v} act={act} canChange />
      <button type="button" className="s2-ghost s2-back" onClick={() => act(api.back(v.id))}>→ חזרה לגרף (הנימוק נשמר)</button>
      {previous && <div className="s2-alert warn" role="status"><b>{previous.outcome === "weak_reason" ? "הקריאות טובות. עכשיו כתבו את הנימוק מחדש" : "המשוב על הנימוק הקודם"}</b>
        <p>{previous.message}</p><ReadAloud text={previous.message} /><Why why={previous} q="למה המנטור כתב את זה?" /></div>}
      <section className="s2-panel" aria-labelledby="cite">
        <div className="s2-panel-head"><h2 id="cite">על אילו קריאות אתם מתבססים?</h2>
          <Tip label="איך בוחרים">הקריאות התקינות כבר מסומנות. הסירו סימון מקריאה שלא קשורה לנימוק{insufficient ? "" : ". צריך לפחות שתיים"}.</Tip></div>
        <div className="s2-chips">
          {v.readings.map((r) => {
            const on = cited.includes(r.id);
            return (
              <button key={r.id} type="button" className={`s2-cite ${on ? "on" : ""}`} aria-pressed={on}
                      onClick={() => setCited(on ? cited.filter((c) => c !== r.id) : [...cited, r.id])}>
                <span aria-hidden="true">{on ? "✓" : "+"}</span> {readingText(r)}
              </button>
            );
          })}
          {!v.readings.length && <span className="muted">אין קריאות שמורות.</span>}
        </div>
      </section>
      <section className="s2-panel grow" aria-labelledby="write">
        <div className="s2-panel-head"><label id="write" htmlFor="reason"><b>כתבו נימוק קצר</b></label>
          <span className="muted sm">אפשר להתחיל ממשפט מוכן:</span></div>
        <div className="s2-chips">
          {starters.map((s) => (
            <button key={s} type="button" className="s2-starter" onClick={() => {
              setText((text ? text.trim() + " " : "") + s + (s.endsWith(" ש") ? "" : " "));
              setTimeout(() => { const b = box.current; if (b) { b.focus(); b.setSelectionRange(b.value.length, b.value.length); } }, 0);
            }}>+ {s}</button>
          ))}
        </div>
        <textarea id="reason" ref={box} rows={3} maxLength={300} placeholder="מה ראיתם, ובאיזה ערוץ?" value={text} onChange={(e) => setText(e.target.value)} />
        <div className="muted sm">נימוק טוב אומר מה קרה בכל ערוץ שבחרתם (עלה, ירד או נשאר), ולמה זה מתאים להשערה. הטיוטה נשמרת בטאבלט.</div>
      </section>
    </ScreenFrame>
  );
}

/* ---------------------------------------------------------------- 5 · summary */

function RecheckScreen({ v, act, error }: P) {
  const ex = v.exercise;
  const [cur, setCur] = useSelectedChannel(v);
  const shown = cur && v.series[cur] ? cur : null;
  const target = Math.round((ex.windows.recheck[0] + ex.windows.recheck[1]) / 2);
  const t = Math.min(v.visible_t, target);
  const canSave = v.visible_t > ex.stop_s;
  const after = v.readings.some((r) => r.t > ex.stop_s);
  const point = shown ? v.series[shown].points.find((p) => p.t === t) : undefined;
  return (
    <ScreenFrame kicker="סיכום · חלק 1 מתוך 2" title="המסקנה מחזיקה גם בהמשך?" lead={v.mentor} error={error} wide
      items={[{ ok: after, text: "שמרתם קריאה אחת מההמשך, אחרי רגע העצירה" }]}
      goLabel="המשך: שאלה אחרונה" go={() => act(api.advance(v.id))}>
      {v.feedback?.passed && <div className="s2-alert ok"><b>✓ הנימוק נשען על ראיות</b><p>{v.feedback.message}</p><ReadAloud text={v.feedback.message} /><Why why={v.feedback} q="למה המנטור כתב את זה?" /></div>}
      <div className="s2-chips" role="group" aria-label="ערוץ">
        {Object.keys(v.series).map((k) => (
          <button key={k} type="button" className={`s2-cite ${k === shown ? "on" : ""}`} aria-pressed={k === shown} onClick={() => setCur(k)}>{v.series[k].name}</button>
        ))}
      </div>
      {shown && (
        <figure className="s2-figure">
          <figcaption><span><b>{v.series[shown].name}</b> <span className="muted">({v.series[shown].unit}) · עכשיו רואים גם את מה שקרה אחרי רגע העצירה</span>
            <Tip label="מה חדש בגרף">עכשיו רואים גם את מה שקרה אחרי רגע העצירה. בדיקה חוזרת = לבדוק שהמסקנה נכונה גם בנתונים חדשים.</Tip></span></figcaption>
          <Chart name={v.series[shown].name} unit={v.series[shown].unit} points={v.series[shown].points} duration={ex.duration}
                 visibleT={v.visible_t} windows={{ before: ex.windows.before, after: ex.windows.recheck }} color="#15191E" cursor={null}
                 runs={v.recording.runs.length > 1 ? v.recording.runs : []} legend afterLabel="חלון ״ההמשך״: מכאן שומרים קריאה" />
        </figure>
      )}
      <div className="s2-save">
        {shown && (
          <button type="button" className="s2-save-btn after" disabled={!canSave} onClick={() => act(api.reading(v.id, shown, t))}>
            {canSave ? <>＋ שמרו קריאה מההמשך <span>שנייה {t} · <bdi dir="ltr">{valueText(point, v.series[shown].unit)}</bdi></span></> : "ההקלטה ממשיכה…"}
          </button>
        )}
      </div>
      <Tray v={v} act={act} removable={false} />
    </ScreenFrame>
  );
}

function ExitScreen({ v, act, error }: P) {
  // Round 3 (docs/18): the answer is kept as a draft, so the "explain more" round does not erase it.
  const draftKey = `lm-exit-${v.id}`;
  const [text, setTextRaw] = useState(() => { try { return localStorage.getItem(draftKey) ?? ""; } catch { return ""; } });
  const setText = (t: string) => { setTextRaw(t); try { localStorage.setItem(draftKey, t); } catch { /* private mode */ } };
  return (
    <ScreenFrame kicker="סיכום · חלק 2 מתוך 2" title="שאלה אחרונה" error={error}
      items={[{ ok: text.trim().split(/\s+/).filter((w) => w.length > 1).length >= 3, text: "כתבתם תשובה במשפט (3 מילים לפחות)" }]}
      goLabel="שלחו וסיימו" go={() => act(api.exit(v.id, text))}>
      <section className="s2-panel grow">
        <label htmlFor="exit" className="s2-exit-q">{withTerms(v.mentor, v.glossary)}</label>
        <ReadAloud text={v.mentor} />
        <textarea id="exit" rows={5} maxLength={300} value={text} onChange={(e) => setText(e.target.value)} />
      </section>
    </ScreenFrame>
  );
}

/** Plan L10: an optional number to work out for a group that finished. The right answer is never shown. */
function ExtensionCard({ v, act }: { v: View; act: Act }) {
  const e = v.extension;
  const [val, setVal] = useState("");
  if (!e) return null;
  return (
    <section className="s2-panel" aria-label="שאלת הרחבה">
      <div className="muted">שאלת הרחבה (לא חובה)</div>
      <b>{e.question}</b>
      {e.answered ? (
        <div className={`note ${e.answered.correct ? "ok" : "warn"}`}>{e.answered.correct ? "נכון! חישבתם נכון." : e.answered.left ? `יצא לכם ${e.answered.value}${e.unit}. בדקו את החישוב ונסו שוב (${e.answered.left === 1 ? "נשאר ניסיון אחד" : `נשארו ${e.answered.left} ניסיונות`}).` : `יצא לכם ${e.answered.value}${e.unit}. נגמרו הניסיונות: שאלו את המורה איך מחשבים.`}</div>
      ) : null}
      {!e.answered?.correct && (e.answered?.left ?? 1) > 0 && (
        <div className="s2-ask">
          <label htmlFor="ext" className="sr-only">התשובה שלכם</label>
          <input id="ext" inputMode="decimal" dir="ltr" value={val} placeholder={`התשובה ב־${e.unit || "מספר"}`} onChange={(ev) => setVal(ev.target.value.replace(/[^\d.,-]/g, ""))} />
          <button type="button" className="s2-ghost" disabled={!val.trim() || Number.isNaN(Number(val.replace(",", ".")))} onClick={() => act(api.extension(v.id, Number(val.replace(",", "."))))}>בדקו</button>
        </div>
      )}
    </section>
  );
}

/** Round 3: an answer box for the question to think about (kept with the group's work). */
function ReflectAnswer({ v }: { v: View }) {
  const [t, setT] = useState(String(v.ui?.reflect ?? ""));
  const [saved, setSaved] = useState(!!v.ui?.reflect);
  return (
    <div className="s2-ask">
      <label htmlFor="reflect" className="sr-only">התשובה שלכם לשאלה למחשבה</label>
      <input id="reflect" maxLength={300} placeholder="אפשר לכתוב כאן תשובה (לא חובה)" value={t} onChange={(e) => { setT(e.target.value); setSaved(false); }} />
      <button type="button" className="s2-ghost" disabled={!t.trim() || saved} onClick={() => { api.ui(v.id, "reflect", t.trim()); setSaved(true); }}>{saved ? "נשמר ✓" : "שמירה"}</button>
    </div>
  );
}

/** Item 5: the group's personal wrap-up, written once after the exercise (Claude, or texts from data). */
function ReflectionCard({ v, act }: { v: View; act: Act }) {
  const asked = useRef(false);
  useEffect(() => {
    if (!v.reflection && !asked.current) { asked.current = true; act(api.reflection(v.id)); }
  }, [v.reflection, v.id, act]);
  const r = v.reflection?.report;
  return (
    <section className="s2-panel s2-reflect" aria-label="הסיכום האישי שלכם">
      <div className="s2-why-row"><div className="muted">הסיכום האישי שלכם</div>
        </div>
      {!r ? <Typing /> : (
        <>
          <p><b>מה עשיתם טוב:</b> {r.did_well}</p>
          <p><b>מה לשפר:</b> {r.improve}</p>
          <p><b>שאלה למחשבה:</b> {r.reflect_question}</p>
          <ReflectAnswer v={v} />
        </>
      )}
    </section>
  );
}

function SummaryScreen({ v, act }: P) {
  const s = v.summary;
  const gender = (name: string) => v.exercise.predict_channels.find((c) => c.name === name)?.gender ?? "m";
  return (
    <ScreenFrame kicker="סיכום" title="✓ סיימתם את התרגיל" items={[{ ok: true, text: "המורה רואה את העבודה שלכם" }]}>
      {s && (
        <div className="s2-summary">
          <section className="s2-panel">
            <div className="muted">מה גיליתם</div>
            <b className="s2-big">{s.cause}{s.right ? " ✓" : ""}</b>
            {s.right && <p className="ok-text">זו באמת הסיבה לשינוי בהקלטה. הגעתם אליה בעצמכם מהנתונים.</p>}
            {s.decisive.length > 0 && <p>הראיות שהכריעו: {s.decisive.join(" · ")}</p>}
          </section>
          {s.prediction_checks.length > 0 && (
            <section className="s2-panel">
              <div className="muted">התחזית שלכם מול מה שקרה</div>
              {s.prediction_checks.map((c) => (
                <div key={c.channel}>{c.match ? "✓" : "✗"} {c.channel}: ניבאתם ״{dirWord(c.predicted, gender(c.channel))}״, ובפועל ״{dirWord(c.actual, gender(c.channel))}״</div>
              ))}
            </section>
          )}
          {v.from_teacher && (
            <section className="s2-panel s2-from-teacher" aria-label="מהמורה">
              <div className="muted">מהמורה</div>
              {v.from_teacher.total != null && <b className="s2-big">{v.from_teacher.total} מתוך 8</b>}
              {v.from_teacher.note && <p>{v.from_teacher.note}</p>}
            </section>
          )}
          {v.lesson_closed && <div className="s2-alert info">השיעור הסתיים. תודה על העבודה!</div>}
          <ReflectionCard v={v} act={act} />
          <ExtensionCard v={v} act={act} />
          {/* Round 3: no attempt counter (students felt shamed by "15 ניסיונות"); hints they asked and the teacher's apart. */}
          <p className="muted">הדרך: {countF(v.readings.length, "קריאה", "קריאות")} · {s.hints ? `${countM(s.hints, "רמז", "רמזים")} שביקשתם` : "בלי רמזים"}{s.teacher_hints ? ` · ${countM(s.teacher_hints, "רמז", "רמזים")} מהמורה` : ""}</p>
        </div>
      )}
    </ScreenFrame>
  );
}

/* ---------------------------------------------------------------- errors */

const ERRORS: Record<string, string> = {
  "save at least 2 readings": "שמרו לפחות שתי קריאות לפני שממשיכים.",
  "cite at least 2 readings": "סמנו לפחות שתי קריאות לנימוק.",
  "save a reading after the stop point": "שמרו לפחות קריאה אחת אחרי רגע העצירה.",
  "choose a hypothesis first": "בחרו השערה קודם.",
  "no hints left": "נוצלו כל הרמזים.",
  "wait before the next hint": "הרמז הבא ייפתח בעוד רגע. נסו בינתיים לבדוק בגרף.",
  "channel is not open": "פתחו את הערוץ קודם.",
  "that second is not visible yet": "השנייה הזו עוד לא הוצגה.",
  "paused by teacher": "העבודה הושהתה על ידי המורה.",
  "held for class discussion": "הכיתה עוצרת כאן לדיון. ממשיכים אחרי הדיון.",
  "empty question": "כתבו שאלה קודם.",
  "write a short reason": "כתבו נימוק קצר במילים שלכם לפני השליחה.",
  "write a reason in words": "כתבו במילים מה ראיתם בקריאות, למשל איזה ערוץ השתנה ואיך.",
  "station on hold": "העמדה מושהית עד לבדיקה של המורה.",
  "confirm the safety briefing first": "אשרו קודם את כללי הבטיחות.",
  "check the station first": "סיימו קודם את בדיקת העמדה.",
  "the recording has not reached the stop point": "ההקלטה עוד לא הגיעה לרגע העצירה.",
  "empty answer": "כתבו תשובה קודם.",
  "explain the exit answer": "נסו להסביר במשפט, בעזרת מושג מהתרגיל. אחרי זה אפשר לשלוח שוב.",
};
function translate(e: string) { return ERRORS[e] ?? e; }
