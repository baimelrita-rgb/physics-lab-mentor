import { useRef } from "react";
import type { Point } from "./api";

// Minimum vertical span per unit, so sensor noise does not look like a change.
const MIN_SPAN: Record<string, number> = {
  Hz: 10, rpm: 100, A: 0.5, "N·m": 1, V: 20, W: 100, "°C": 5, "mm/s": 1,
};
const W = 680, H = 110, X0 = 8, X1 = 672, Y0 = 8, Y1 = 102;

type Props = {
  name: string; unit: string; points: Point[]; duration: number; visibleT: number;
  windows: { before: [number, number]; after: [number, number] };
  color: string;
  /** Reading cursor (seconds). Dragging on the chart moves it; nothing is saved until the student taps "save". */
  cursor: number | null; onCursor?: (t: number) => void;
  /** The group's own finger sketch from the prediction step, y from 0 (low) to 1 (high). */
  sketch?: [number, number][];
  runs?: { from: number; label: string }[];
  /** Round 3: a text legend under the graph (colour is never the only cue). */
  legend?: boolean;
  /** What the second shaded window means on this screen ("אחרי השינוי", or the recheck window). */
  afterLabel?: string;
};

export function Chart({ name, unit, points, duration, visibleT, windows, color, cursor, onCursor, sketch, runs = [], legend = false, afterLabel = "חלון ״אחרי השינוי״" }: Props) {
  const ref = useRef<SVGSVGElement>(null);
  const vals = points.map((p) => p.value).filter((v): v is number => v !== null);
  let lo = Math.min(...vals), hi = Math.max(...vals);
  if (!vals.length) { lo = 0; hi = 1; }
  // Round 2, 5.4: the axis labels show the highest and lowest measured values, not the padded frame
  // (a padded "1,543" above a 1,500 synchronous speed looked like impossible data).
  const dataLo = lo, dataHi = hi;
  const span = Math.max(hi - lo, MIN_SPAN[unit] ?? 1);
  const mid = (hi + lo) / 2;
  lo = mid - span * 0.6; hi = mid + span * 0.6;
  const x = (t: number) => X0 + (t / duration) * (X1 - X0);
  const y = (v: number) => Y1 - ((v - lo) / (hi - lo)) * (Y1 - Y0);

  // Split into segments: a gap stays a gap; stale points are drawn dashed.
  const segs: { pts: string; stale: boolean }[] = [];
  let cur: string[] = [], curStale = false;
  const flush = () => { if (cur.length) segs.push({ pts: cur.join(" "), stale: curStale }); cur = []; };
  // Round 3: two runs (EX-05) are separate recordings, so the line is not joined across them.
  const runStart = new Set(runs.slice(1).map((r) => r.from));
  points.forEach((p, i) => {
    if (runStart.has(p.t)) flush();
    if (p.value === null) { flush(); return; }
    const stale = p.quality === "stale";
    if (cur.length && stale !== curStale) {
      const prev = points[i - 1];
      flush();
      if (prev?.value != null && !runStart.has(p.t)) cur.push(`${x(prev.t)},${y(prev.value)}`);
    }
    curStale = stale;
    cur.push(`${x(p.t)},${y(p.value)}`);
  });
  flush();

  const last = [...points].reverse().find((p) => p.t === visibleT);
  const nowText = last ? (last.value === null ? "חסר" : `${fmt(last.value)} ${unit}`) : "—";
  const nowQuality = last?.quality ?? "ok";
  const gaps = points.filter((p) => p.value === null);
  const hasStale = points.some((p) => p.quality === "stale");
  const flat = fmt(dataHi) === fmt(dataLo);
  // Seconds under the axis: every 10 s (every 20 s on long recordings).
  const step = duration > 80 ? 20 : 10;
  const ticks: number[] = [];
  for (let t = 0; t <= duration; t += step) ticks.push(t);

  // Drag (finger or mouse) to move the cursor; the value bubble shows what would be saved.
  const dragging = useRef(false);
  function move(e: React.PointerEvent) {
    if (!onCursor || !ref.current) return;
    const r = ref.current.getBoundingClientRect();
    const px = ((e.clientX - r.left) / r.width) * W;
    const t = Math.round(((px - X0) / (X1 - X0)) * duration);
    onCursor(Math.max(0, Math.min(visibleT, t)));
  }
  const atCur = cursor !== null && cursor >= 0 && cursor <= visibleT ? points.find((p) => p.t === cursor) : undefined;
  const curText = atCur ? (atCur.value === null ? "חסר" : `${fmt(atCur.value)} ${unit}`) : "";
  const curLeft = cursor !== null ? (x(cursor) / W) * 100 : 0;

  return (
    <div className="strip">
      <div className="strip-head">
        <div className="strip-name">{name}</div>
        <div className="strip-now" dir="ltr">
          {nowText}{" "}
          <span className={`q q-${nowQuality}`}>{qualityLabel(nowQuality, last?.age_s ?? 0)}</span>
        </div>
      </div>
      <div className="strip-body">
        {flat
          ? <span className="ylab mid" dir="ltr" title="הערך שנמדד לאורך כל ההקלטה">{fmt(dataHi)}</span>
          : <>
              <span className="ylab top" dir="ltr" title="הערך הגבוה שנמדד">{fmt(dataHi)}</span>
              <span className="ylab bottom" dir="ltr" title="הערך הנמוך שנמדד">{fmt(dataLo)}</span>
            </>}
        {runs.map((r) => (
          <span key={r.label} className="runlab" style={{ left: `${((X0 + (r.from / duration) * (X1 - X0)) / W) * 100 + 1}%` }}>{r.label}</span>
        ))}
        {atCur && (
          <span className={`cur-bubble ${curLeft > 80 ? "edge-r" : curLeft < 20 ? "edge-l" : ""}`} dir="ltr"
                style={{ left: `${curLeft}%` }}>{curText}</span>
        )}
        <svg ref={ref} style={{ direction: "ltr" }} viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none"
             className={onCursor ? "draggable" : ""} role="img" aria-label={describe(name, unit, points, visibleT)}
             onPointerDown={(e) => { if (!onCursor) return; dragging.current = true; (e.target as Element).setPointerCapture?.(e.pointerId); move(e); }}
             onPointerMove={(e) => { if (dragging.current) move(e); }}
             onPointerUp={() => { dragging.current = false; }} onPointerCancel={() => { dragging.current = false; }}>
          <rect x={x(windows.before[0])} y={Y0 - 4} width={x(windows.before[1]) - x(windows.before[0])} height={Y1 - Y0 + 8} fill="var(--win-before)" />
          <rect x={x(windows.after[0])} y={Y0 - 4} width={x(windows.after[1]) - x(windows.after[0])} height={Y1 - Y0 + 8} fill="var(--win-after)" />
          {gaps.map((g) => (
            <rect key={g.t} x={x(g.t) - 4} y={Y0} width={8} height={Y1 - Y0} fill="var(--gap)" />
          ))}
          <line x1={X0} y1={Y1} x2={X1} y2={Y1} stroke="var(--axis)" strokeWidth={1} />
          {runs.slice(1).map((r) => (
            <line key={r.from} x1={x(r.from - 0.5)} y1={Y0 - 4} x2={x(r.from - 0.5)} y2={Y1} stroke="var(--muted)" strokeWidth={2} vectorEffect="non-scaling-stroke" />
          ))}
          {sketch && sketch.length > 1 && (
            <polyline points={sketch.map(([t, v]) => `${x(t)},${Y1 - v * (Y1 - Y0)}`).join(" ")} fill="none"
                      stroke="#8A63D2" strokeWidth={2.5} strokeDasharray="7 5" strokeLinecap="round" vectorEffect="non-scaling-stroke" />
          )}
          {segs.map((s, i) => (
            <polyline key={i} points={s.pts} fill="none" stroke={s.stale ? "var(--muted)" : color}
                      strokeWidth={2.5} strokeDasharray={s.stale ? "6 5" : undefined} vectorEffect="non-scaling-stroke" />
          ))}
          {atCur && (
            <line x1={x(cursor!)} y1={0} x2={x(cursor!)} y2={H} stroke="var(--primary)" strokeWidth={3}
                  vectorEffect="non-scaling-stroke" />
          )}
          {atCur && atCur.value !== null && (
            <circle cx={x(cursor!)} cy={y(atCur.value)} r={4} fill="var(--primary)" />
          )}
          {visibleT >= 0 && (
            <line x1={x(visibleT)} y1={2} x2={x(visibleT)} y2={Y1} stroke="var(--text)" strokeWidth={1.5}
                  strokeDasharray="4 3" vectorEffect="non-scaling-stroke" />
          )}
        </svg>
        <div className="xticks" dir="ltr" aria-hidden="true">
          {ticks.map((t) => <span key={t} style={{ left: `${(x(t) / W) * 100}%` }}>{t}</span>)}
          <em>שניות</em>
        </div>
      </div>
      {legend && (
        <div className="chart-legend">
          <span><i className="sw before" /> {runs.length > 1 ? `חלון ב${runs[0].label}` : "חלון ״לפני השינוי״"}</span>
          <span><i className="sw after" /> {runs.length > 1 ? `חלון ב${runs[1].label}` : afterLabel}</span>
          <span><i className="sw now" /> הקו המקווקו: עכשיו בהקלטה</span>
          {gaps.length > 0 && <span><i className="sw gap" /> פס אפור: אין מדידה</span>}
          {hasStale && <span><i className="sw stale" /> קו אפור מקווקו: ערך ישן, לא מתעדכן</span>}
          {runs.length > 1 && <span><i className="sw run" /> קו אנכי: הרצה חדשה</span>}
          {sketch && sketch.length > 1 && <span><i className="sw sketch" /> סגול מקווקו: הציור שלכם מהתחזית</span>}
          {onCursor && <span>👆 גררו על הגרף כדי לבחור שנייה</span>}
        </div>
      )}
    </div>
  );
}

export function fmt(v: number): string {
  const a = Math.abs(v);
  const d = a >= 100 ? 0 : a >= 10 ? 1 : a >= 1 ? 2 : 3;
  return v.toLocaleString("en-US", { maximumFractionDigits: d, minimumFractionDigits: d === 0 ? 0 : 1 });
}

export function qualityLabel(q: string, age: number): string {
  if (q === "missing") return "חסר";
  if (q === "stale") return `ישן · ${age} ש׳`;
  return "ok";
}

/** What a screen reader says for a graph: first and last value, and where it changed most. */
function describe(name: string, unit: string, points: Point[], upto: number): string {
  const pts = points.filter((p) => p.value !== null && p.t <= upto) as { t: number; value: number }[];
  if (pts.length < 2) return `${name}: אין עדיין נתונים`;
  let jump = 1;
  for (let i = 1; i < pts.length; i++) if (Math.abs(pts[i].value - pts[i - 1].value) > Math.abs(pts[jump].value - pts[jump - 1].value)) jump = i;
  const a = pts[0], b = pts[pts.length - 1];
  return `${name}: בשנייה ${a.t} ${fmt(a.value)} ${unit}, בשנייה ${b.t} ${fmt(b.value)} ${unit}. השינוי הגדול ביותר סביב שנייה ${pts[jump].t}.`;
}
