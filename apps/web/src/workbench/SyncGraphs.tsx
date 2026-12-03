// Synchronized graphs (docs/22, section 3.2): one graph per chosen signal, one time axis, one cursor.
// The kind of a channel picks the drawing (line / steps / state band); instances of one signal (U, V, W)
// share a graph with distinct dash patterns and a text legend, so colour is never the only cue.
import { useRef } from "react";
import type { SeriesPoint, SignalInfo } from "./flowApi";

const W = 700, H = 92, X0 = 6, X1 = 694, Y0 = 8, Y1 = 84;
const DASH = [undefined, "7 4", "2 4"];

type Win = { label: string; t0: number; t1: number };
type Props = {
  signals: SignalInfo[];
  series: Record<string, SeriesPoint[]>;
  xmax: number; upto: number;                 // axis end, and the last second the group may pick
  windowS: number;
  selection: { t0: number; t1: number } | null;
  onPick?: (t1: number) => void;
  resolution?: number;                        // pick a moment at this step (a row), instead of a window end in seconds
  windows: Win[];
  refused: Win | null;
  events: { t: number; text: string }[];
  frozen: boolean;
};

export function fmtVal(v: number | string | null | undefined, decimals: number): string {
  if (v === null || v === undefined) return "חסר";
  if (typeof v === "string") return v;
  return v.toLocaleString("en-US", { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
}

export function SyncGraphs(p: Props) {
  const box = useRef<HTMLDivElement>(null);
  const dragging = useRef(false);
  const x = (t: number) => X0 + (t / Math.max(p.xmax, 1)) * (X1 - X0);
  const pick = (e: React.PointerEvent) => {
    if (!p.onPick || !box.current) return;
    const r = box.current.getBoundingClientRect();
    const px = ((e.clientX - r.left) / r.width) * W;
    const raw = ((px - X0) / (X1 - X0)) * p.xmax;
    if (p.resolution) {
      const t = Math.round(raw / p.resolution) * p.resolution;
      p.onPick(Math.max(0, Math.min(p.upto, Number(t.toFixed(3)))));
      return;
    }
    const t = Math.round(raw);
    p.onPick(Math.max(p.windowS, Math.min(Math.floor(p.upto), t)));
  };
  const step = p.xmax > 120 ? 30 : p.xmax > 60 ? 20 : 10;
  const ticks: number[] = [];
  for (let t = 0; t <= p.xmax; t += step) ticks.push(t);

  return (
    <div className={`wb-graphs ${p.frozen ? "frozen" : ""}`}>
      <div ref={box} className={`wb-graph-stack ${p.onPick ? "pickable" : ""}`}
           onPointerDown={(e) => { dragging.current = true; (e.target as Element).setPointerCapture?.(e.pointerId); pick(e); }}
           onPointerMove={(e) => { if (dragging.current) pick(e); }}
           onPointerUp={() => { dragging.current = false; }} onPointerCancel={() => { dragging.current = false; }}>
        {p.signals.map((sig) => <Graph key={sig.role} sig={sig} series={p.series} x={x} p={p} />)}
      </div>
      <div className="wb-xaxis" dir="ltr" aria-hidden="true">
        {ticks.map((t) => <span key={t} style={{ left: `${(x(t) / W) * 100}%` }}>{t}</span>)}
        {p.events.map((e, i) => <i key={i} className="wb-ev" style={{ left: `${(x(e.t) / W) * 100}%` }} title={`${e.t} ש׳ · ${e.text}`}>▲</i>)}
        <em>שניות</em>
      </div>
    </div>
  );
}

function Graph({ sig, series, x, p }: { sig: SignalInfo; series: Record<string, SeriesPoint[]>; x: (t: number) => number; p: Props }) {
  const nums = sig.channels.flatMap((c) => (series[c.key] ?? []).map((q) => q[1]).filter((v): v is number => typeof v === "number"));
  const hasText = sig.channels.some((c) => (series[c.key] ?? []).some((q) => typeof q[1] === "string"));
  // levels and states are text: a band with the value written in it; numbers: a line (or steps)
  const kind = hasText ? "categorical" : (sig.channels[0]?.kind ?? "continuous");
  let lo = nums.length ? Math.min(...nums) : 0, hi = nums.length ? Math.max(...nums) : 1;
  const span = Math.max(hi - lo, Math.abs(hi) * 0.05, 0.1);
  const mid = (hi + lo) / 2;
  const ylo = mid - span * 0.65, yhi = mid + span * 0.65;
  const y = (v: number) => Y1 - ((v - ylo) / (yhi - ylo)) * (Y1 - Y0);
  const dec = sig.channels[0]?.decimals ?? 2;
  const last = (c: string) => { const s = series[c] ?? []; return s.length ? s[s.length - 1] : null; };
  const label = (name: string) => name.replace(sig.name, "").trim();

  return (
    <figure className="wb-graph">
      <figcaption>
        <b>{sig.name}</b>
        {sig.channels[0]?.unit && <span className="muted"> ({sig.channels[0].unit})</span>}
        {sig.channels.length > 1 && (
          <span className="wb-legend" dir="ltr">
            {sig.channels.map((c, i) => <span key={c.key}><svg width="22" height="8"><line x1="0" y1="4" x2="22" y2="4" stroke="currentColor" strokeWidth="2" strokeDasharray={DASH[i % 3]} /></svg>{c.instance ?? label(c.name)}</span>)}
          </span>
        )}
        <span className="wb-now" dir="ltr">
          {sig.channels.map((c) => { const l = last(c.key); return <span key={c.key}>{sig.channels.length > 1 ? `${c.instance ?? ""} ` : ""}{typeof l?.[1] === "string" ? (c.labels?.[l[1]] ?? l[1]) : fmtVal(l?.[1] ?? null, dec)}{l && l[2] !== "ok" ? ` · ${l[2] === "stale" ? "ישן" : "חסר"}` : ""}</span>; })}
        </span>
      </figcaption>
      <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" role="img" aria-label={`${sig.name}: ${describe(sig, series, dec)}`} style={{ direction: "ltr" }}>
        {p.windows.map((w, i) => (
          <g key={`w${i}`}>
            <rect x={x(w.t0)} y={2} width={Math.max(2, x(w.t1) - x(w.t0))} height={H - 4} className={`wb-win saved r${i % 3}`} />
          </g>
        ))}
        {p.refused && <rect x={x(p.refused.t0)} y={2} width={Math.max(2, x(p.refused.t1) - x(p.refused.t0))} height={H - 4} className="wb-win refused" />}
        {p.selection && <rect x={x(p.selection.t0)} y={1} width={Math.max(2, x(p.selection.t1) - x(p.selection.t0))} height={H - 2} className="wb-win sel" />}
        {p.events.map((e, i) => <line key={`e${i}`} x1={x(e.t)} x2={x(e.t)} y1={0} y2={H} className="wb-evline" vectorEffect="non-scaling-stroke" />)}
        <line x1={X0} x2={X1} y1={Y1} y2={Y1} stroke="var(--axis)" strokeWidth={1} vectorEffect="non-scaling-stroke" />
        {kind === "categorical"
          ? <States sig={sig} series={series} x={x} />
          : sig.channels.map((c, i) => {
              const pts = (series[c.key] ?? []).filter((q) => typeof q[1] === "number");
              const d = pts.map((q, k) => k === 0 ? `M${x(q[0])},${y(q[1] as number)}`
                : kind === "step" ? `H${x(q[0])} V${y(q[1] as number)}` : `L${x(q[0])},${y(q[1] as number)}`).join(" ");
              return <path key={c.key} d={d} fill="none" stroke="var(--text)" strokeWidth={2} strokeDasharray={DASH[i % 3]} vectorEffect="non-scaling-stroke" />;
            })}
      </svg>
      {kind !== "categorical" && nums.length > 0 && (
        <>
          <span className="wb-ylab top" dir="ltr">{fmtVal(hi, dec)}</span>
          {fmtVal(hi, dec) !== fmtVal(lo, dec) && <span className="wb-ylab bottom" dir="ltr">{fmtVal(lo, dec)}</span>}
        </>
      )}
      {p.windows.length > 0 && sig === p.signals[0] && p.windows.map((w, i) => (
        <span key={i} className="wb-winlab" style={{ left: `${(x(w.t0) / W) * 100}%` }}>{w.label}</span>
      ))}
    </figure>
  );
}

/** A state channel: a band with the state written in it. */
function States({ sig, series, x }: { sig: SignalInfo; series: Record<string, SeriesPoint[]>; x: (t: number) => number }) {
  const pts = series[sig.channels[0]?.key] ?? [];
  const segs: { t0: number; t1: number; v: string }[] = [];
  pts.forEach((q) => {
    const v = String(q[1] ?? "חסר");
    const last = segs[segs.length - 1];
    if (last && last.v === v) last.t1 = q[0]; else segs.push({ t0: q[0], t1: q[0], v });
  });
  return <>{segs.map((s, i) => (
    <g key={i}>
      <rect x={x(s.t0)} y={30} width={Math.max(2, x(s.t1) - x(s.t0))} height={32} className={`wb-state s${i % 2}`} />
      <text x={x(s.t0) + 4} y={52} className="wb-statetext">{sig.channels[0]?.labels?.[s.v] ?? s.v}</text>
    </g>
  ))}</>;
}

function describe(sig: SignalInfo, series: Record<string, SeriesPoint[]>, dec: number): string {
  const s = series[sig.channels[0]?.key] ?? [];
  if (s.length < 2) return "אין עדיין נתונים";
  return `בשנייה ${s[0][0]}: ${fmtVal(s[0][1], dec)}, בשנייה ${s[s.length - 1][0]}: ${fmtVal(s[s.length - 1][1], dec)}`;
}
