import { useCallback, useEffect, useState } from "react";
import { StudentAssist } from "./AssistPanel";
import { ApiError, teacherApi, type StudentDetail, type StudentsOverview } from "./api";
import { ClassNav, TeacherHeader, setQuery } from "./Teacher";

function heat(v: number | null): [string, string] {
  if (v === null) return ["#FFFFFF", "#9AA5B1"];
  if (v >= 1.75) return ["#CFE8D1", "#1F4D22"];
  if (v >= 1.25) return ["#E5F2E0", "#2E6B31"];
  if (v >= 0.75) return ["#FFF1D6", "#8A5A00"];
  return ["#FBE3E3", "#8A1F1F"];
}
const ddmm = (d: string) => d.slice(5).split("-").reverse().join(".");

export function Students() {
  const [classes, setClasses] = useState<{ name: string; lessons: number }[]>([]);
  const [name, setNameRaw] = useState<string | null>(new URLSearchParams(location.search).get("class"));
  const setName = (n: string | null) => { setNameRaw(n); setQuery("class", n); };
  const [ov, setOv] = useState<StudentsOverview | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [names, setNames] = useState("");
  const [newClass, setNewClass] = useState("");
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    teacherApi.classes().then((c) => { setClasses(c); setNameRaw((n) => n ?? c[0]?.name ?? null); });
  }, []);
  const load = useCallback(() => { if (name) teacherApi.students(name).then(setOv); }, [name]);
  useEffect(() => { setOv(null); setOpen(null); load(); }, [load]);

  const add = async () => {
    const list = names.split(/\n|,/).map((x) => x.trim()).filter(Boolean);
    if (!name || !list.length) return;
    try {
      const r = await teacherApi.rosterAdd(name, list); setNames(""); load();
      // QA I-06: same name twice is not added; tell the teacher which, so they can tell the students apart.
      setErr(r.skipped.length ? `השם כבר ברשימה ולא נוסף שוב: ${r.skipped.join(", ")}. אם אלה שני תלמידים, הוסיפו אות משפחה כדי להבחין.` : "");
    }
    catch (e) { setErr(e instanceof ApiError ? e.message : "שגיאה"); }
  };
  // Round 3 (docs/18): a new class is saved at once, even before it has names.
  const createClass = async () => {
    const n = newClass.trim();
    if (!n) return;
    try { await teacherApi.rosterAdd(n, []); } catch (e) { setErr(e instanceof ApiError ? e.message : "שגיאה"); return; }
    if (!classes.some((c) => c.name === n)) setClasses([...classes, { name: n, lessons: 0 }]);
    setName(n); setNewClass("");
  };

  const active = ov?.students.filter((s) => s.active) ?? [];
  const inactive = ov?.students.filter((s) => !s.active) ?? [];

  return (
    <div className="t-page">
      <TeacherHeader tab="students" />
      <div className="t-wrap">
        <ClassNav name={name} view="students" />
        <section className="panel t-section cv-top">
          <div className="cv-pick">
            <span className="muted sm">כיתה</span>
            <div className="chips">
              {classes.map((c) => (
                <button key={c.name} className={`chip-btn ${c.name === name ? "sel" : ""}`} onClick={() => setName(c.name)}>{c.name}</button>
              ))}
            </div>
          </div>
          <form className="cv-pick" onSubmit={(e) => { e.preventDefault(); createClass(); }}>
            <span className="muted sm">כיתה חדשה</span>
            <div className="st-inline">
              <input className="join-input" value={newClass} maxLength={40} placeholder="למשל י׳3" onChange={(e) => setNewClass(e.target.value)} />
              <button className="secondary auto" type="submit" disabled={!newClass.trim()}>הוספה</button>
            </div>
          </form>
        </section>

        {name && (
          <div className="st-layout">
            <section className="panel t-section">
              <div className="t-h">תלמידי {name}</div>
              {ov && !ov.students.length && <p className="muted">עדיין אין תלמידים ברשימה. הוסיפו שמות בטופס שבצד.</p>}
              {ov && ov.unassigned_sessions > 0 && (
                <div className="note sm">{ov.unassigned_sessions} מתוך {ov.sessions} קבוצות בכיתה הזו לא שויכו לתלמידים: הן לא סימנו שמות במסך ההצטרפות.</div>
              )}
              {ov && ov.students.length > 0 && (
                <div className="cv-scroll">
                  <table className="st-table">
                    <thead>
                      <tr><th>תלמיד</th><th>שיעורים</th>{ov.abilities.map((a) => <th key={a.id} className="st-asp" title="ממוצע 0 עד 2">{a.title}</th>)}
                        <th>תפיסות שגויות</th><th>אחרון</th></tr>
                    </thead>
                    <tbody>
                      {[...active, ...inactive].map((s) => (
                        <tr key={s.id} className={`${s.active ? "" : "inactive"} ${open === s.id ? "cur" : ""}`} onClick={() => setOpen(s.id)}
                          tabIndex={0} onKeyDown={(e) => e.key === "Enter" && setOpen(s.id)}>
                          <th>{s.name}{!s.active && <span className="muted sm"> (לא פעיל)</span>}</th>
                          <td className="cv-plain">{s.lessons}</td>
                          {ov.abilities.map((a) => {
                            const v = s.abilities[a.id] ?? null; const [bg, fg] = heat(v);
                            return <td key={a.id} className="st-cell" style={{ background: bg, color: fg }}>{v === null ? "—" : v.toFixed(1)}</td>;
                          })}
                          <td className="st-mis">{s.misconceptions.map((m) => <span key={m.id} className="st-mchip" title={m.label}>{m.label}</span>)}</td>
                          <td className="muted sm" dir="ltr">{s.last ? ddmm(s.last) : "—"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              <p className="muted sm">ציון של תלמיד הוא הציון של הקבוצה שלו בכל ניסוי חקר, לפי יכולות (0 עד 2). לחצו על שורה לפירוט.</p>
            </section>

            <aside className="panel t-section st-side">
              <div className="t-h">הוספת תלמידים</div>
              <p className="muted sm">שם בכל שורה. מספיק שם פרטי ואות ראשונה של שם המשפחה. השמות מוצגים לתלמידים בכיתה במסך ההצטרפות.</p>
              <textarea className="st-names" rows={6} value={names} onChange={(e) => setNames(e.target.value)} placeholder={"נועה כ.\nעומר ל."} />
              <button className="primary" onClick={add} disabled={!names.trim()}>הוספה לרשימה</button>
              {err && <div className="note warn sm">{err}</div>}
            </aside>
          </div>
        )}
      </div>
      {open && name && <StudentDrawer id={open} className={name} onClose={() => setOpen(null)} onChanged={load} />}
    </div>
  );
}

function StudentDrawer({ id, className, onClose, onChanged }: { id: string; className: string; onClose: () => void; onChanged: () => void }) {
  const [d, setD] = useState<StudentDetail | null>(null);
  const [edit, setEdit] = useState<string | null>(null);
  const load = useCallback(() => teacherApi.student(id, className).then(setD), [id, className]);
  useEffect(() => { load(); }, [load]);
  if (!d) return null;
  const save = async (patch: { name?: string; active?: boolean }) => { await teacherApi.rosterEdit(id, className, patch); setEdit(null); load(); onChanged(); };
  return (
    <div className="t-drawer-bg" onClick={onClose}>
      <aside className="t-drawer" onClick={(e) => e.stopPropagation()} aria-label="פירוט תלמיד">
        <div className="t-card-top">
          {edit === null
            ? <div className="t-h">{d.student.name}</div>
            : <input className="join-input" value={edit} maxLength={40} onChange={(e) => setEdit(e.target.value)} />}
          <button className="x big" onClick={onClose} aria-label="סגור">×</button>
        </div>
        <div className="st-actions">
          {edit === null
            ? <button className="secondary auto sm-btn" onClick={() => setEdit(d.student.name)}>שינוי שם</button>
            : <button className="primary sm-btn" onClick={() => save({ name: edit })} disabled={!edit.trim()}>שמירה</button>}
          <button className="secondary auto sm-btn" onClick={() => save({ active: !d.student.active })}>
            {d.student.active ? "סימון כלא פעיל (עזב את הכיתה)" : "החזרה לרשימה"}</button>
        </div>

        <StudentAssist key={id} load={() => teacherApi.studentAssist(id, className)} />

        {(d.ability_mastery.length) > 0 && <>
          <div className="t-h sm2">יכולות חקר</div>
          <div className="st-mastery">
            {d.ability_mastery.map((m) => (
              <div key={m.id} className={m.value === null ? "nodata" : ""}>
                <span className="sm">{m.title}</span>
                {m.value === null ? <span className="muted sm">אין נתונים</span> : (
                  <><div className="cv-mtrack"><div style={{ width: `${m.value * 100}%` }} /></div><b className="sm">{Math.round(m.value * 100)}%</b></>
                )}
              </div>
            ))}
          </div>
        </>}

        {d.inquiry.length > 0 && <>
          <div className="t-h sm2">ניסויי חקר ({d.inquiry.length})</div>
          <ol className="st-timeline">
            {[...d.inquiry].reverse().map((s) => (
              <li key={s.session}>
                <div className="t-card-top">
                  <b dir="ltr">{ddmm(s.date)}</b>
                  <span className="sm">{s.title}</span>
                  <span className="cv-lv sm">{s.level ? s.level_label : "רמה: לא נקבעה"}</span>
                  <a className="sm" href={`/teacher/${s.lesson}`}>לשיעור</a>
                </div>
                <div className="muted sm">{s.group}{s.partners.length ? ` · עם ${s.partners.join(", ")}` : ""} · {s.finished ? "סיים/ה" : "לא סיים/ה"}</div>
                {s.abilities.length > 0 ? (
                  <div className="st-scores">
                    {s.abilities.map((a) => { const [bg, fg] = heat(a.value); return <span key={a.id} title={a.title} style={{ background: bg, color: fg }}>{a.value ?? "—"}</span>; })}
                    <b className="sm">{s.total ?? "—"}/{s.out_of}{s.confirmed ? " · אושר" : " · מוצע"}</b>
                  </div>
                ) : <div className="muted sm">עוד לא הוערך</div>}
                {(s.misconceptions?.length ?? 0) > 0 && <div className="st-mis">{s.misconceptions!.map((m) => <span key={m.id} className="st-mchip">{m.label}</span>)}</div>}
                {s.teacher_note && <div className="sm">הערת מורה: {s.teacher_note}</div>}
              </li>
            ))}
          </ol>
        </>}

        {!d.inquiry.length && <p className="muted sm">עדיין לא השתתף/ה בניסוי חקר.</p>}
      </aside>
    </div>
  );
}
