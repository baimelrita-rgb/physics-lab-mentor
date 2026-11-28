/**
 * The station as a picture (UI plan, items 16 and 18): the energy path from the grid to the load,
 * right to left like Hebrew reading. Parts with an open channel are marked, so the numbers on the
 * graphs stay tied to the hardware on the bench.
 */
const NODES: { id: string; groups: string[]; name: string; sub: string }[] = [
  { id: "grid", groups: ["grid"], name: "רשת", sub: "220 וולט · 50 הרץ" },
  { id: "drive", groups: ["drive"], name: "ווסת תדר", sub: "קובע תדר יציאה" },
  { id: "motor", groups: ["output", "motor"], name: "מנוע", sub: "שלושה מוליכים" },
  { id: "shaft", groups: ["shaft"], name: "ציר", sub: "מהירות · מומנט" },
  { id: "load", groups: [], name: "בלם", sub: "העומס המכני" },
];

/** One line of chips for the evidence screen: readable at any width. */
export function EnergyStrip({ open = [] }: { open?: string[] }) {
  return (
    <div className="energy-strip" aria-label="מסלול האנרגיה בעמדה">
      {NODES.map((n, i) => {
        const on = n.groups.some((g) => open.includes(g));
        return (
          <span key={n.id} className="es-item">
            {i > 0 && <span className="es-arrow" aria-hidden="true">←</span>}
            <span className={`es-node ${on ? "on" : ""}`}>{n.name}{on && <span className="sr-only"> (נמדד)</span>}</span>
          </span>
        );
      })}
    </div>
  );
}

export function EnergyPath({ open = [], compact = false }: { open?: string[]; compact?: boolean }) {
  const W = 680, H = compact ? 64 : 96, bw = 112, gap = (W - 16 - bw * NODES.length) / (NODES.length - 1);
  // index 0 on the right
  const x = (i: number) => W - 8 - bw - i * (bw + gap);
  const y0 = compact ? 8 : 14, bh = compact ? 48 : 64;
  return (
    <svg className={`energy ${compact ? "compact" : ""}`} viewBox={`0 0 ${W} ${H}`} role="img"
         aria-label={`מסלול האנרגיה בעמדה: רשת, ווסת תדר, מנוע, ציר, בלם.${open.length ? " נמדד עכשיו: " + NODES.filter((n) => n.groups.some((g) => open.includes(g))).map((n) => n.name).join(", ") + "." : ""}`}>
      <defs>
        <marker id="ep-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
          <path d="M0 0L10 5L0 10z" fill="#9AA5B1" />
        </marker>
      </defs>
      {NODES.slice(0, -1).map((n, i) => (
        <line key={n.id} x1={x(i)} y1={y0 + bh / 2} x2={x(i + 1) + bw + 2} y2={y0 + bh / 2} stroke="#9AA5B1" strokeWidth={1.5} markerEnd="url(#ep-arrow)" />
      ))}
      {NODES.map((n, i) => {
        const on = n.groups.some((g) => open.includes(g));
        return (
          <g key={n.id}>
            <rect x={x(i)} y={y0} width={bw} height={bh} rx={10} fill={on ? "#E4ECFA" : "#fff"} stroke={on ? "#1E4FA8" : "#B9C3CE"} strokeWidth={on ? 2 : 1} />
            <text x={x(i) + bw / 2} y={y0 + (compact ? 22 : 28)} textAnchor="middle" fontSize={compact ? 15 : 17} fontWeight={700} fill="#15191E">{n.name}</text>
            <text x={x(i) + bw / 2} y={y0 + (compact ? 40 : 50)} textAnchor="middle" fontSize={compact ? 12 : 13} fill="#5A6573">{on ? "● נמדד" : n.sub}</text>
          </g>
        );
      })}
    </svg>
  );
}
