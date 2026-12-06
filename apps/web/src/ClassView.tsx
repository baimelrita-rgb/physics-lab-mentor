import { useEffect, useState } from "react";
import { countF, countM } from "./texts";
import { authApi, teacherApi, type ClassData, type TrendRow } from "./api";
import { ClassNav, TeacherHeader, setQuery } from "./Teacher";

const PERIODS: [number | null, string][] = [[7, "שבוע"], [30, "חודש"], [90, "3 חודשים"], [null, "הכול"]];
const mmss = (s: number) => `${Math.floor(s / 60)}:${String(Math.round(s) % 60).padStart(2, "0")}`;

// Score 0..2 -> background/text. Same scale as the rubric on the live screen.
function heat(v: number | null): [string, string] {
  if (v === null) return ["#FFFFFF", "#9AA5B1"];
  if (v >= 1.75) return ["#CFE8D1", "#1F4D22"];
  if (v >= 1.25) return ["#E5F2E0", "#2E6B31"];
  if (v >= 0.75) return ["#FFF1D6", "#8A5A00"];
  return ["#FBE3E3", "#8A1F1F"];
}
const pct = (v: number | null) => (v === null ? "—" : `${Math.round(v * 100)}%`);

export function ClassView() {
  const [classes, setClasses] = useState<{ name: string; lessons: number; years?: string[] }[]>([]);
  const [year, setYearRaw] = useState<string | null>(new URLSearchParams(location.search).get("year"));
  const setYear = (y: string | null) => { setYearRaw(y); setQuery("year", y); };
  const [me, setMe] = useState<{ role?: string; demo?: boolean } | null>(null);
  useEffect(() => { authApi.me().then(setMe).catch(() => {}); }, []);
  const qs = new URLSearchParams(location.search);
  const [name, setNameRaw] = useState<string | null>(qs.get("class"));
  const [days, setDaysRaw] = useState<number | null>(qs.has("days") ? (qs.get("days") === "all" ? null : Number(qs.get("days"))) : 30);
  const setName = (n: string | null) => { setNameRaw(n); setQuery("class", n); };
  const setDays = (d: number | null) => { setDaysRaw(d); setQuery("days", d === null ? "all" : String(d)); };
  const [d, setD] = useState<ClassData | null>(null);

  useEffect(() => {
    teacherApi.classes().then((c) => { setClasses(c); setNameRaw((n) => n ?? c[0]?.name ?? null); });
  }, []);
  useEffect(() => {
    if (name) teacherApi.classView(name, days, year).then(setD);
  }, [name, days, year]);

  return (
    <div className="t-page">
      <TeacherHeader tab="class" />
      <div className="t-wrap">
        <ClassNav name={name} view="summary" />
        {(me?.demo || me?.role === "content_admin") && <TrendReport />}
        <section className="panel t-section cv-top">
          <div className="cv-pick">
            <span className="muted sm">כיתה</span>
            <div className="chips">
              {classes.map((c) => (
                <button key={c.name} className={`chip-btn ${c.name === name ? "sel" : ""}`} onClick={() => setName(c.name)}>
                  {c.name} <span className="cv-count">{c.lessons}</span></button>
              ))}
            </div>
          </div>
          {(classes.find((c) => c.name === name)?.years?.length ?? 0) > 0 && (
            <div className="cv-pick">
              <span className="muted sm">שנת לימודים</span>
              <div className="chips">
                <button className={`chip-btn sm ${!year ? "sel" : ""}`} onClick={() => setYear(null)}>כל השנים</button>
                {classes.find((c) => c.name === name)!.years!.map((y) => (
                  <button key={y} className={`chip-btn sm ${year === y ? "sel" : ""}`} onClick={() => setYear(y)}>{y}</button>
                ))}
              </div>
            </div>
          )}
          <div className="cv-pick">
            <span className="muted sm">תקופה</span>
            <div className="chips">
              {PERIODS.map(([v, l]) => (
                <button key={l} className={`chip-btn sm ${days === v ? "sel" : ""}`} onClick={() => setDays(v)}>{l}</button>
              ))}
            </div>
          </div>
          {!classes.length && (
            <div className="note">עדיין אין שיעורים שהתקיימו. רוצים לראות איך המסך נראה עם נתונים?{" "}
              <button className="secondary auto" onClick={async () => {
                try { const r = await teacherApi.demoClass(); location.search = `?class=${encodeURIComponent(r.class_name)}`; }
                catch { alert("לא הצלחנו ליצור כיתה לדוגמה."); }
              }}>יצירת כיתה לדוגמה</button>
              <div className="muted sm">15 תלמידים בדויים ו־4 שיעורים.</div></div>
          )}
        </section>

        {d && !d.lessons.length && <section className="panel t-section"><p className="muted">אין שיעורים בתקופה הזו.</p></section>}

        {d && d.lessons.length > 0 && (
          <>
            <section className="panel t-section">
              {/* docs/20, B3: the class level is its last lesson's; a period with two levels says so */}
              <div className="cv-level"><span className="t-level-tag">רמת הכיתה: {d.level_label ?? "לא נקבעה"}</span>
                {(d.mixed_levels?.length ?? 0) > 1 && <span className="note warn sm">בתקופה הזו היו שיעורים ברמות שונות ({d.mixed_levels!.join(", ")}). הממוצעים מערבבים ביניהן.</span>}</div>
              <div className="cv-lessons">
                {d.lessons.map((l) => (
                  <a key={l.id} className="cv-lesson" href={`/teacher/${l.id}`}>
                    <b dir="ltr">{l.date.slice(5).split("-").reverse().join(".")}</b>
                    <span>{l.number}</span><span className="muted sm">{countF(l.groups, "קבוצה", "קבוצות")}</span>
                    <span className="cv-lv sm">{l.level ? l.level_label : "רמה: לא נקבעה"}</span>
                  </a>
                ))}
              </div>
            </section>

            <div className="cv-grid">
              <section className="panel t-section">
                <div className="t-h">מפת מחוון לפי קבוצה</div>
                <p className="muted sm">ממוצע 0 עד 2 בכל היבט, בכל השיעורים שנבחרו. ציון שהמורה אישרה גובר על המוצע. היבט שקבוצה לא הגיעה אליו עד סוף השיעור נספר כ־0.</p>
                <div className="cv-scroll">
                  <table className="cv-heat">
                    <thead><tr><th>קבוצה</th>{d.aspects.map((a) => <th key={a}>{a}</th>)}<th>סיימו</th><th>רמזים</th></tr></thead>
                    <tbody>
                      {d.heatmap.map((h) => (
                        <tr key={h.label}>
                          <th>{h.label}</th>
                          {h.aspects.map((v, i) => {
                            const [bg, fg] = heat(v);
                            return <td key={i} style={{ background: bg, color: fg }} title={`${h.label} · ${d.aspects[i]}`}>{v === null ? "—" : v.toFixed(1)}</td>;
                          })}
                          <td className="cv-plain">{h.finished}/{h.sessions}</td>
                          <td className="cv-plain">{h.hints ?? "—"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <div className="cv-legend">
                  {[[2, "שולט"], [1.5, "כמעט"], [1, "חלקי"], [0, "חסר"]].map(([v, l]) => (
                    <span key={l as string}><i style={{ background: heat(v as number)[0] }} />{l}</span>
                  ))}
                </div>
              </section>

              {(d.abilities?.items.length ?? 0) > 0 && (
                <section className="panel t-section cv-abil">
                  <div className="t-h">יכולות חקר</div>
                  <p className="muted sm">בניסויי החקר הציון הוא לפי ארבע יכולות של סוג הניסוי, 0 עד 2 בכל יכולת. ממוצע בכל השיעורים שנבחרו. קבוצה שעוד עובדת נספרת רק כשהשיעור מסתיים.</p>
                  <div className="cv-scroll">
                    <table className="cv-heat">
                      <thead><tr><th>תלמיד/ה</th>{d.abilities!.items.map((a) => <th key={a.id} title={a.levels.join(" · ")}>{a.title}</th>)}</tr></thead>
                      <tbody>
                        <tr className="cv-abil-class"><th>הכיתה</th>{d.abilities!.items.map((a) => {
                          const [bg, fg] = heat(a.class);
                          return <td key={a.id} style={{ background: bg, color: fg }} title={`${a.groups} קבוצות`}>{a.class === null ? "—" : a.class.toFixed(1)}</td>;
                        })}</tr>
                        {d.abilities!.rows.map((r) => (
                          <tr key={r.label}>
                            <th>{r.label}</th>
                            {d.abilities!.items.map((a) => {
                              const v = r.values[a.id] ?? null; const [bg, fg] = heat(v);
                              return <td key={a.id} style={{ background: bg, color: fg }} title={`${r.label} · ${a.title}`}>{v === null ? "—" : v.toFixed(1)}</td>;
                            })}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </section>
              )}

              <section className="panel t-section">
                <div className="t-h">תפיסות שגויות נפוצות</div>
                {!d.misconceptions.length && <p className="muted">לא זוהו תפיסות שגויות בתקופה הזו.</p>}
                {d.misconceptions.map((m) => (
                  <div key={m.id} className="cv-mis">
                    <div className="cv-mis-h">
                      <b>{m.label}</b>
                      {m.direction && <span className={`cv-trend ${m.direction}`}>{m.direction === "down" ? "↘ יורדת" : m.direction === "up" ? "↗ עולה" : "→ יציבה"}</span>}
                    </div>
                    <div className="muted sm">{countF(m.groups, "קבוצה", "קבוצות")}: {m.group_names.join(", ")}</div>
                    <div className="cv-spark" aria-label="שיעור הקבוצות בכל שיעור">
                      {m.trend.map((t) => (
                        <div key={t.lesson} className="cv-spark-col" title={`${t.date}: ${pct(t.share)}`}>
                          <div className="cv-spark-bar" style={{ height: `${Math.max(4, (t.share ?? 0) * 100)}%` }} />
                          <span dir="ltr">{t.date.slice(5).split("-").reverse().join(".")}</span>
                        </div>
                      ))}
                    </div>
                  </div>
                ))}
              </section>
            </div>

            <div className="cv-grid">
              <section className="panel t-section">
                <div className="t-h">איפה נתקעים</div>
                <p className="muted sm">זמן חציוני בכל שלב. אדום: כמה פעמים קבוצה עברה את סף ה״תקוע״ ({mmss(d.threshold_s)} דק׳).</p>
                <div className="cv-stages">
                  {(() => {
                    const max = Math.max(1, ...d.stages.map((s) => s.median_s ?? 0));
                    return d.stages.filter((s) => s.sessions).map((s) => (
                      <div key={s.state} className="cv-stage">
                        <span className="cv-stage-l">{s.label}</span>
                        <div className="cv-stage-track">
                          <div className={`cv-stage-bar ${s.stuck ? "hot" : ""}`} style={{ width: `${((s.median_s ?? 0) / max) * 100}%` }} />
                        </div>
                        <span className="cv-stage-v" dir="ltr">{mmss(s.median_s ?? 0)}</span>
                        <span className="cv-badges">
                          {s.stuck > 0 && <span className="cv-badge stuck">{s.stuck} תקוע</span>}
                          {s.hints > 0 && <span className="cv-badge">{countM(s.hints, "רמז", "רמזים")}</span>}
                        </span>
                      </div>
                    ));
                  })()}
                </div>
              </section>

              <section className="panel t-section">
                <div className="t-h">שליטה בכרטיסי ידע</div>
                <p className="muted sm">מהמחוון של תרגילים שמלמדים את הכרטיס. ״אין נתונים״: עוד לא נעשה תרגיל שמלמד אותו.</p>
                <div className="cv-scroll">
                  <table className="cv-mastery">
                    <thead><tr><th>כרטיס</th><th>כיתה</th>{d.heatmap.map((h) => <th key={h.label}>{h.label.replace("קבוצה ", "")}</th>)}</tr></thead>
                    <tbody>
                      {d.mastery.map((m) => (
                        <tr key={m.id} className={m.class === null ? "nodata" : ""}>
                          <th>{m.title}</th>
                          <td className="cv-mbar">
                            {m.class === null ? <span className="muted sm">אין נתונים</span> : (
                              <><div className="cv-mtrack"><div style={{ width: pct(m.class) }} /></div><span>{pct(m.class)}</span></>
                            )}
                          </td>
                          {d.heatmap.map((h) => {
                            const v = m.groups[h.label];
                            const [bg, fg] = heat(v === null || v === undefined ? null : v * 2);
                            return <td key={h.label} style={{ background: bg, color: fg }}>{v == null ? "" : pct(v)}</td>;
                          })}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>
            </div>
            <p className="muted sm">השורות לפי תלמידי הכיתה (מהשמות שסימנו בהצטרפות). קבוצה שלא סימנה שמות מופיעה בשם הקבוצה. לפירוט על תלמיד אחד: דף התלמידים.</p>
          </>
        )}
      </div>
    </div>
  );
}

/** The coordinator's report (plan A7): how the average grade moved, per class and school year. No names. */
function TrendReport() {
  const [rows, setRows] = useState<TrendRow[] | null>(null);
  useEffect(() => { teacherApi.trend().then(setRows).catch(() => setRows([])); }, []);
  if (!rows?.length) return null;
  const ASPECTS = ["השערה ותחזית", "בחירת בדיקה", "איכות ראיה", "מסקנה"];
  const teachers = new Set(rows.map((r) => r.teacher)).size;
  return (
    <details open className="panel t-section cv-trend">
      <summary><b>דוח מגמה לרכז/ת</b> <span className="muted sm">· כל המורים והכיתות בבית הספר ({teachers} {teachers === 1 ? "מורה" : "מורים"}) · רק קבוצות שסיימו</span></summary>
      <div className="note sm">בדוח הזה אין שמות של תלמידים או של קבוצות. ההיבטים מוצגים כממוצע מתוך 2.</div>
      <table className="t-rubric"><thead><tr><th>מורה</th><th>כיתה</th><th>שנה</th><th>רמה</th><th>שיעורים</th><th>ממוצע ראשון</th><th>ממוצע אחרון</th><th>שינוי</th>
        {ASPECTS.map((a) => <th key={a}>{a}</th>)}<th>יכולות חקר</th></tr></thead>
        <tbody>
          {rows.map((r) => (
            <tr key={(r.teacher ?? "") + r.class_name + r.year + (r.level ?? "")}>
              <td>{r.teacher ?? "—"}</td><td className="b">{r.class_name}</td><td>{r.year}</td><td>{r.level_label ?? "לא נקבעה"}</td><td>{r.lessons.length}</td>
              <td>{r.lessons[0].average}/8</td><td>{r.lessons[r.lessons.length - 1].average}/8</td>
              <td>{r.change === null ? "—" : `${r.change > 0 ? "+" : ""}${r.change}`}</td>
              {r.aspects ? r.aspects.map((x, i) => <td key={i}>{x}</td>) : ASPECTS.map((a) => <td key={a}>—</td>)}
              <td className="sm">{r.abilities?.length ? r.abilities.map((a) => `${a.title} ${a.average ?? "—"}`).join(" · ") : "—"}</td>
            </tr>
          ))}
        </tbody></table>
    </details>
  );
}
