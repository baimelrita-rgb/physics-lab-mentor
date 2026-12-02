import { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { api, ApiError, type ExerciseItem } from "./api";
import { Station } from "./Station";
import { Workbench } from "./workbench/Workbench";
import { Monitor, MonitorList } from "./Monitor";
import { TeacherHeader, TeacherHome, TeacherLive, TeacherLogin } from "./Teacher";
import { LessonPrep } from "./Prep";
import { ClassView } from "./ClassView";
import { Students } from "./Students";
import { ContentTab } from "./Content";
import { Privacy } from "./Privacy";
import { Users } from "./Users";
import { HomeLink } from "./HomeLink";
import "./styles.css";

// Routes:
//   /                   home (choose teacher or station)
//   /teacher            open a lesson        /teacher/<lesson id>  live lesson
//   /join               station join screen (S0)
//   /station/<id>       student screen       /demo  exercise picker without a lesson
/** A recording exercise opens the station screen; an inquiry exercise opens the workbench (docs/22). */
function stationPath(s: { id: string; kind?: string }): string {
  return s.kind === "flow" ? `/flow/${s.id}` : `/station/${s.id}`;
}

function App() {
  const path = location.pathname;
  let m;
  if ((m = path.match(/^\/station\/(\w+)/))) return <Station id={m[1]} />;
  if ((m = path.match(/^\/flow\/(\w+)/))) return <Workbench id={m[1]} />;      // inquiry exercises (docs/22)
  if (path.startsWith("/teacher/login")) return <TeacherLogin />;
  if (path.startsWith("/teacher/prep")) return <LessonPrep />;
  if (path.startsWith("/teacher/class")) return <ClassView />;
  if (path.startsWith("/teacher/students")) return <Students />;
  if (path.startsWith("/teacher/content")) return <ContentTab />;
  if (path.startsWith("/teacher/privacy")) return <Privacy />;
  if (path.startsWith("/teacher/users")) return <Users />;
  if (path.startsWith("/teacher/stations")) return <StationsPage />;
  if ((m = path.match(/^\/teacher\/(\w+)/))) return <TeacherLive lessonId={m[1]} />;
  if (path.startsWith("/teacher")) return <TeacherHome />;
  if ((m = path.match(/^\/monitor\/([\w-]+)/))) return <Monitor id={m[1]} />;
  if (path.startsWith("/monitor")) return <MonitorList />;
  if (path.startsWith("/join")) return <Join />;
  if (path.startsWith("/demo")) return <Picker />;
  return <Home />;
}

function Home() {
  return (
    <div className="picker">
      <h1>מנטור מעבדה · עמדה 1</h1>
      <p className="muted">גרסת הדגמה: העמדה פועלת על הקלטות.</p>
      <div className="picker-list">
        <a className="picker-item" href="/teacher"><b>מסך מורה</b><span>פתיחת שיעור ומעקב חי אחרי העמדות</span></a>
        <a className="picker-item" href="/join"><b>הצטרפות לעמדה</b><span>הקלדת קוד השיעור שהמורה פתח</span></a>
        <a className="picker-item" href="/demo"><b>תרגול בלי שיעור</b><span>פתיחת תרגיל ישירות, בלי מסך מורה</span></a>
        <a className="picker-item" href="/monitor"><b>ניטור עמדות</b><span>ערכים חיים מהבקר בעמדה ומצב מעטפת הבטיחות</span></a>
      </div>
    </div>
  );
}

function Join() {
  const params = new URLSearchParams(location.search);
  const [code, setCode] = useState(params.get("code") ?? "");
  const [label, setLabel] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [roster, setRoster] = useState<{ id: string; name: string; taken: boolean }[]>([]);
  const [members, setMembers] = useState<string[]>([]);
  // Round 3 (docs/18): an old error goes away as soon as the group changes what it typed.
  useEffect(() => { setError(null); }, [code, label, members]);
  const last = (() => { try { return localStorage.getItem("lm-last-station"); } catch { return null; } })();
  useEffect(() => {
    setRoster([]); setMembers([]);
    if (code.length === 6) api.joinInfo(code).then((x) => setRoster(x.roster)).catch(() => setRoster([]));
  }, [code]);
  const toggle = (id: string) => setMembers((m) => (m.includes(id) ? m.filter((x) => x !== id) : [...m, id]));
  const [again, setAgain] = useState<{ label: string; stage: string } | null>(null);
  // Round 3: a disabled button says what is still missing.
  const missing = code.length !== 6 ? `הקלידו את קוד השיעור: 6 ספרות${code.length ? ` (הוקלדו ${code.length})` : ""}.`
    : !label.trim() ? "כתבו שם לקבוצה."
    : roster.length > 0 && !members.length ? "סמנו לפחות שם אחד של מי שבקבוצה." : null;
  const go = async (resume = false) => {
    try { const s = await api.join(code, label, members, resume); location.href = stationPath(s); }
    catch (e) {
      if (e instanceof ApiError && e.detail?.code === "GROUP_EXISTS") { setAgain({ label: e.detail.label, stage: e.detail.stage }); return; }
      setError(e instanceof ApiError && e.message === "lesson code not found" ? "הקוד לא נמצא. בדקו מול המורה."
        : e instanceof ApiError && e.message === "lesson ended" ? "השיעור עם הקוד הזה כבר הסתיים. בקשו מהמורה קוד חדש."
        : e instanceof ApiError && e.message === "choose another name" ? "השם הזה לא מתאים לשיעור. בחרו שם אחר לקבוצה."
        : "שגיאה בהצטרפות");
    }
  };
  return (
    <div className="station">
      <header className="topbar"><div className="tb-group"><HomeLink /><div className="tb-title">מנטור מעבדה</div></div></header>
      <div className="join">
        <div className="panel join-box">
          <div className="lead">הצטרפות לשיעור</div>
          <label className="field-label" htmlFor="code">קוד שיעור (6 ספרות)</label>
          <input id="code" className="join-code" dir="ltr" inputMode="numeric" maxLength={6} value={code}
                 onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} />
          <label className="field-label" htmlFor="label">שם הקבוצה</label>
          <input id="label" className="join-input" maxLength={30} value={label} placeholder="למשל: קבוצה 3" onChange={(e) => setLabel(e.target.value)} />
          {roster.length > 0 && (
            <fieldset className="join-members">
              <legend className="field-label">מי בקבוצה? סמנו את השמות שלכם</legend>
              <div className="chips">
                {roster.map((r) => (
                  <button key={r.id} type="button" className={`chip-btn sm ${members.includes(r.id) ? "sel" : ""} ${r.taken && !members.includes(r.id) ? "taken" : ""}`}
                    aria-pressed={members.includes(r.id)} onClick={() => toggle(r.id)}>{r.name}</button>
                ))}
              </div>
              <div className="muted sm">שם מעומעם כבר סומן בקבוצה אחרת. אפשר לסמן אותו אם זו טעות.</div>
            </fieldset>
          )}
          <button className="primary big" disabled={!!missing} onClick={() => go()}>הצטרפו</button>
          {missing && <div className="muted sm join-missing" role="status">{missing}</div>}
          {last && <a className="secondary auto join-back" href={last.startsWith("/") ? last : `/station/${last}`}>← חזרה לעמדה שלי</a>}
          {again && (
            <div className="note warn rejoin" role="alert">
              <b>נראה שכבר התחלתם.</b>
              <span>קבוצה בשם ״{again.label}״ כבר עובדת בשיעור הזה, בשלב {again.stage}. להמשיך מאיפה שעצרתם?</span>
              <div className="s2-pair">
                <button className="primary" onClick={() => go(true)}>כן, להמשיך</button>
                <button className="secondary auto" onClick={() => { setAgain(null); setLabel(""); setError("בחרו לקבוצה שלכם שם אחר, למשל עם מספר: ״קבוצה 5״."); document.getElementById("label")?.focus(); }}>לא, זו קבוצה אחרת</button>
              </div>
            </div>
          )}
          {error && <div className="note warn" role="alert">{error}</div>}
        </div>
      </div>
    </div>
  );
}

function Picker() {
  const [items, setItems] = useState<ExerciseItem[]>([]);
  useEffect(() => { api.exercises().then(setItems); }, []);
  const [err, setErr] = useState<string | null>(null);
  const start = async (id: string) => {
    try { const s = await api.create(id); location.href = stationPath(s); }
    catch { setErr("תרגול בלי שיעור פתוח רק למורה מחוברת או במצב הדגמה. תלמידים מצטרפים עם קוד שיעור."); }
  };
  return (
    <div className="picker">
      <HomeLink light />
      <h1>תרגול בלי שיעור</h1>
      <p className="muted">בחרו תרגיל כדי לפתוח סשן עמדה.</p>
      {err && <div className="note warn">{err}</div>}
      <div className="picker-list">
        {items.map((e) => (
          <button key={e.id} className="picker-item" disabled={!e.available} onClick={() => start(e.id)}>
            <b>{e.number}</b>
            <span className={`chip ${e.status === "approved" ? "okc" : "draft"}`}>
              {e.status === "approved" ? "תוכן מאושר" : "תוכן טיוטה"}
            </span>
            {!e.available && <span className="muted">חסרה הקלטה</span>}
          </button>
        ))}
      </div>
    </div>
  );
}

createRoot(document.getElementById("root")!).render(<StrictMode><App /></StrictMode>);

function StationsPage() {
  return (
    <div className="t-page">
      <TeacherHeader tab="stations" />
      <div className="t-wrap"><section className="panel t-section"><MonitorList embedded /></section></div>
    </div>
  );
}
