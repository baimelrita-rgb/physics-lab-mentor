// The X–Y view of a series (docs/22: series table and scatter graph). One point per value of the control,
// the predicted shape named above the graph, and the straight line through the points drawn only once the
// whole series is judged. Points are marked with a shape and a number, so colour is never the only cue.
import type { SeriesView } from "./flowApi";
import { fmtVal } from "./SyncGraphs";

const W = 520, H = 270, L = 56, R = 24, T = 26, B = 40;

export function SeriesGraph({ s }: { s: SeriesView }) {
  const xs = [...s.values, ...s.points.map((p) => p.x)];
  const ys = s.points.map((p) => p.y);
  const x0 = Math.min(0, ...xs), x1 = Math.max(...xs) * 1.05 || 1;
  const yHi = ys.length ? Math.max(...ys) : 1;
  const y0 = 0, y1 = yHi > 0 ? yHi * 1.15 : 1;
  const X = (v: number) => L + ((v - x0) / (x1 - x0)) * (W - L - R);
  const Y = (v: number) => H - B - ((v - y0) / (y1 - y0)) * (H - T - B);
  const xt = [...new Set([x0, ...s.values, ...s.points.map((p) => p.x)])];
  const yt = [0, 0.25, 0.5, 0.75, 1].map((k) => y0 + k * (y1 - y0));
  const pred = s.predicted ? s.shape_names[s.predicted] ?? s.predicted : null;
  const line = s.fit ? [x0, x1].map((x) => [X(x), Y(s.fit!.intercept + s.fit!.slope * x)]) : null;
  const desc = s.points.map((p) => `${fmtVal(p.x, 1)} ${s.x.unit}: ${p.text}`).join("; ");
  return (
    <figure className="wb-xy">
      <figcaption>
        <b>{s.y.name}</b> מול <b>{s.x.name}</b>
        {pred && <span className="muted sm"> · הצורה שחזיתם: {pred}</span>}
        <span className="muted sm"> · {s.points.length} נקודות{!s.done ? `, נמדדת נקודה ${s.index + 1} מתוך ${s.values.length}` : ""}</span>
      </figcaption>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${s.y.name} מול ${s.x.name}: ${desc || "אין עדיין נקודות"}`} style={{ direction: "ltr" }}>
        {yt.map((v, i) => (
          <g key={`y${i}`}>
            <line x1={L} x2={W - R} y1={Y(v)} y2={Y(v)} className="wb-xy-grid" />
            <text x={L - 6} y={Y(v) + 4} textAnchor="end" className="wb-xy-tick">{fmtVal(v, 0)}</text>
          </g>
        ))}
        {xt.map((v, i) => <text key={`x${i}`} x={X(v)} y={H - B + 16} textAnchor="middle" className="wb-xy-tick">{fmtVal(v, v % 1 ? 1 : 0)}</text>)}
        <line x1={L} x2={W - R} y1={H - B} y2={H - B} className="wb-xy-axis" />
        <line x1={L} x2={L} y1={T} y2={H - B} className="wb-xy-axis" />
        <text x={(L + W - R) / 2} y={H - 6} textAnchor="middle" className="wb-xy-lab">{s.x.name} ({s.x.unit})</text>
        <text x={L} y={T - 10} textAnchor="middle" className="wb-xy-lab">{s.y.unit}</text>
        {s.values.slice(s.index, s.index + 1).filter(() => !s.done).map((v) => (
          <line key="next" x1={X(v)} x2={X(v)} y1={T} y2={H - B} className="wb-xy-next" />
        ))}
        {line && <line x1={line[0][0]} y1={line[0][1]} x2={line[1][0]} y2={line[1][1]} className="wb-xy-fit" />}
        {s.points.map((p, i) => (
          <g key={i}>
            {p.role === "baseline"
              ? <rect x={X(p.x) - 5} y={Y(p.y) - 5} width={10} height={10} className="wb-xy-pt base" />
              : <circle cx={X(p.x)} cy={Y(p.y)} r={6} className="wb-xy-pt" />}
            {/* below the point, on the side away from the frame, so a label never leaves the graph */}
            <text x={X(p.x) > W * 0.7 ? X(p.x) - 9 : X(p.x) + 9} y={X(p.x) > W * 0.7 ? Y(p.y) - 10 : Y(p.y) + 18} textAnchor={X(p.x) > W * 0.7 ? "end" : "start"} className="wb-xy-ptlab">{p.text}</text>
          </g>
        ))}
      </svg>
      <p className="muted sm">■ נקודה ראשונה (הבסיס) · ● נקודות הסדרה{line ? " · הקו: הקו הישר הקרוב ביותר לנקודות" : ""}</p>
    </figure>
  );
}
