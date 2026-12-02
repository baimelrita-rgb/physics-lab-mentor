/* Round 2, 6.2: the coordinator manages the school's accounts: add a teacher or a substitute,
 * change a role, turn an account off. A new account gets a one-time password shown once. */
import { useEffect, useState } from "react";
import { ApiError, teacherApi, type LimitRow, type UserRow } from "./api";
import { TeacherHeader } from "./Teacher";

const ROLES: [string, string][] = [["teacher", "מורה"], ["substitute", "מחליף/ה"], ["content_admin", "רכז/ת"]];

export function Users() {
  const [rows, setRows] = useState<UserRow[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [form, setForm] = useState({ username: "", name: "", role: "teacher" });
  const [created, setCreated] = useState<{ username: string; password: string } | null>(null);
  const load = () => teacherApi.users().then(setRows).catch((e) => setErr(e instanceof ApiError && e.status === 403 ? "המסך הזה לרכז/ת המגמה." : "שגיאה בטעינה"));
  useEffect(() => { load(); }, []);
  const run = async (p: Promise<unknown>) => {
    try { setErr(null); const r = await p; if (Array.isArray(r)) setRows(r as UserRow[]); else load(); return r; }
    catch (e) { setErr(e instanceof ApiError ? (e.message === "username exists" ? "שם המשתמש כבר קיים." : e.message.includes("username") ? "שם משתמש: אותיות באנגלית, ספרות, נקודה או קו תחתון." : e.message.includes("own") ? "אי אפשר להוריד לעצמך את הרשאת הרכז/ת." : e.message) : "שגיאה"); return null; }
  };
  return (
    <div className="t-page">
      <TeacherHeader tab="users" />
      <div className="t-wrap">
        <h1>משתמשים והגדרות רכז/ת</h1>
        {err && <div className="note warn" role="alert">{err}</div>}
        {rows && (
          <section className="panel t-section">
            <table className="t-rubric users-table"><thead><tr><th>שם</th><th>שם משתמש</th><th>תפקיד</th><th>מצב</th></tr></thead>
              <tbody>
                {rows.map((u) => (
                  <tr key={u.username} className={u.active ? "" : "muted"}>
                    <td className="b">{u.name}{u.me ? " (את/ה)" : ""}</td><td dir="ltr">{u.username}</td>
                    <td><select value={u.role} aria-label={`תפקיד של ${u.name}`} onChange={(e) => run(teacherApi.userPatch(u.username, { role: e.target.value }))}>
                      {ROLES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></td>
                    <td>{u.me ? "פעיל" : <button className="secondary auto sm-btn" onClick={() => run(teacherApi.userPatch(u.username, { active: !u.active }))}>
                      {u.active ? "השבתה" : "הפעלה מחדש"}</button>}</td>
                  </tr>
                ))}
              </tbody></table>
            {!rows.length && <p className="muted">עדיין אין חשבונות (מצב הדגמה). החשבון הראשון שתוסיפו כאן יסיים את מצב ההדגמה: מאותו רגע נכנסים עם שם משתמש וסיסמה.</p>}
            <p className="muted sm">חשבון מושבת לא נמחק: השיעורים והציונים שלו נשמרים, אבל אי אפשר להיכנס איתו.</p>
          </section>
        )}
        <section className="panel t-section">
          <div className="t-h">הוספת משתמש</div>
          <div className="users-form">
            <label>שם מלא<input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></label>
            <label>שם משתמש (באנגלית)<input dir="ltr" value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value.trim() })} /></label>
            <label>תפקיד<select value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}>
              {ROLES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
            <button className="primary" disabled={!form.username || !form.name.trim()} onClick={async () => {
              const r = await run(teacherApi.userAdd(form.username, form.name, form.role));
              if (r) { setCreated(r as { username: string; password: string }); setForm({ username: "", name: "", role: "teacher" }); load(); }
            }}>הוספה</button>
          </div>
          {created && (
            <div className="note ok" role="status">
              נוצר חשבון <b dir="ltr">{created.username}</b>. סיסמה זמנית: <b dir="ltr">{created.password}</b>
              <div className="sm">הסיסמה מוצגת פעם אחת בלבד. מסרו אותה למורה באופן אישי.</div>
            </div>
          )}
        </section>
        <SafetyLimits />
      </div>
    </div>
  );
}

/** Round 2, 6.3: proposed safety thresholds, confirmed one by one after checking them with Talem. */
function SafetyLimits() {
  const [rows, setRows] = useState<LimitRow[] | null>(null);
  const [note, setNote] = useState<Record<string, string>>({});
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { teacherApi.limits().then(setRows).catch(() => {}); }, []);
  if (!rows) return null;
  return (
    <section className="panel t-section">
      <div className="t-h">ספי בטיחות בעמדה</div>
      <p className="muted sm">המערכת מתריעה כשמדידה חוצה סף. ספים מוצעים מסומנים ״עוד לא אושר סופית״ בהתראות. מאשרים סף רק אחרי בדיקה עם תלם, וכותבים מי בדק.</p>
      {err && <div className="note warn sm">{err}</div>}
      {rows.map((r) => (
        <div key={r.id} className="box limit-row">
          <div><b>{r.title}</b> <span className="muted sm">{r.min != null ? `מ־${r.min} ` : ""}{r.max != null ? `עד ${r.max}` : ""} · {r.source}</span></div>
          {r.status === "approved"
            ? <div className="sm ok-text">✓ אושר בידי {r.approved_by} ב־{r.approved_at}{r.note ? ` · ${r.note}` : ""}</div>
            : <div className="t-msg">
                <input placeholder="מי בדק ואיך (חובה), למשל: נבדק מול לוחית הרכיב עם המהנדס של תלם" value={note[r.id] ?? ""}
                  onChange={(e) => setNote({ ...note, [r.id]: e.target.value })} aria-label={`אישור ${r.title}`} />
                <button className="secondary auto" disabled={!(note[r.id] ?? "").trim()} onClick={async () => {
                  try { setRows(await teacherApi.approveLimit(r.id, note[r.id])); setErr(null); } catch { setErr("רק רכז/ת יכול/ה לאשר סף."); }
                }}>אישור הסף</button>
              </div>}
        </div>
      ))}
    </section>
  );
}
