// The inquiry flow API (docs/21, section 12; docs/23, stage 5). Everything the workbench shows comes
// from this view: phases, signals, series, events, records and the actions of the current step.
// Nothing here names a channel, a control or a station.

export type Quality = "ok" | "missing" | "stale";
export type SeriesPoint = [number, number | string | null, Quality];

export type ChannelInfo = {
  key: string; name: string; unit: string; kind: "continuous" | "step" | "categorical";
  instance: string | null; source: string; decimals: number; labels?: Record<string, string>;
};
export type SignalInfo = { role: string; name: string; channels: ChannelInfo[]; required: boolean; suggested: boolean };

export type Cell = { channel: string; value: number | string | null; text: string; sd: number | null; diff: number | null; diff_text: string };
export type Row = { label: string; role: string; when: string; cells: Cell[] };
export type CardItem = { kind: "range" | "equals" | "target" | "stable" | "pair" | "station"; text: string; role?: string; channel?: string };
export type Instance = { instance: string; channel: string; station_channel: string; name: string; station_name: string };
export type Reveal = { name: string; station_name: string; t: number; instance: string; text: string; station_text: string; prediction: string; recheck: boolean };
export type TestAction = {
  ref: string; type: string; label: string; control?: string; kind?: "continuous" | "level";
  values?: string[] | null; range?: [number, number] | null; step?: number | null; unit?: string; role?: string | null;
  instrument?: string; instances?: Instance[];
};
export type Verdict = { verdict: "matches" | "not_yet" | "invalid"; text: string; checks: { ok: boolean; text: string; condition: boolean }[] };
export type Hypothesis = { text: string; expect: string; code?: string | null };

export type FlowView = {
  id: string; kind: "flow"; label: string;
  exercise: { id: string; title: string; task: string; source: "sim" | "recording" | "live"; run: string; window_s: number; dt: number };
  station: { title: string };
  phases: { key: string; title: string; state: "done" | "current" | "todo" }[];
  phase: string; steps: string[]; ended: null | "done" | "open";
  capture: { kind?: "window" | "snapshot"; role?: string; label?: string; while_running?: boolean } | null;
  needs: { ok: boolean; text: string }[];
  mentor: { text: string; trigger: string | null; move: string; why: string; label: string } | null;
  now: number; holding: boolean;
  hand: { raised: boolean; reason: string } | null;
  paused: boolean;
  hints: { used: number; left: number; wait: number };
  chat: { q: string; a: string; move: string }[];
  scaffolds: { window_hint?: boolean; hypothesis_bank?: boolean; starters?: boolean; prefill_range?: boolean;
               data: { hypothesis_bank?: string[]; starters?: Record<string, string[]>; prefill_range?: Record<string, number> } };
  problem: { kind: "danger" | "tablet" | "other"; text: string } | null;
  stable: { stable: boolean; label: string; reasons: string[] } | null;
  signals: { available: SignalInfo[]; chosen: string[] };
  series: Record<string, SeriesPoint[]>;
  events: { t: number; text: string; origin: string; kind: string }[];
  records: {
    table: Row[]; table_channels: { key: string; name: string; unit: string }[];
    refused: { role: string; t0: number; t1: number; reasons: string[] }[];
    windows: { role: string; label: string; t0: number; t1: number }[];
    moments: { t: number; role: string; label: string }[];
    reveals: Reveal[];
    predictions: { text: string }[];
    hypotheses: { items: Hypothesis[]; leading: number | null } | null;
    plan: { action: TestAction; changes: Record<string, unknown>; hold: string[]; prediction: Record<string, unknown>;
            change_mind: string; card: CardItem[]; confirmed: boolean;
            reveal?: { instance: string; t: number; row: string } | null } | null;
    verdict: Verdict | null;
    conclusion: { text: string; rows: string[]; ok: boolean } | null;
    transfer: { text: string; accepted: boolean; good: boolean } | null;
  };
  actions: { tests: TestAction[]; loops: string[]; transfer_question: string };
};

export class FlowRefused extends Error {
  reasons: string[]; trigger: string | null; view: FlowView | null;
  constructor(reasons: string[], trigger: string | null, view: FlowView | null) {
    super(reasons.join(" · ")); this.reasons = reasons; this.trigger = trigger; this.view = view;
  }
}

async function call(method: string, path: string, body?: unknown): Promise<FlowView> {
  const res = await fetch(`/api/flows${path}`, {
    method, headers: body ? { "Content-Type": "application/json" } : undefined, body: body ? JSON.stringify(body) : undefined,
  });
  const j = await res.json().catch(() => ({}));
  if (res.status === 409) throw new FlowRefused(j?.detail?.reasons ?? [String(j?.detail?.detail ?? "")], j?.detail?.trigger ?? null, j?.view ?? null);
  if (!res.ok) { const e = new FlowRefused([String(j?.detail ?? res.statusText)], null, null); (e as any).status = res.status; throw e; }
  return j as FlowView;
}

export const flowApi = {
  get: (id: string, since = -1) => call("GET", `/${id}?since=${since}`),
  act: (id: string, action: string, body: Record<string, unknown> = {}) => call("POST", `/${id}/${action}`, body),
};
