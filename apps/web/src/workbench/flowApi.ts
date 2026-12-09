import type { StationReading } from "../api";
// The inquiry flow API (docs/21, section 12; docs/23, stage 5). Everything the workbench shows comes
// from this view: phases, signals, series, events, records and the actions of the current step.
// Nothing here names a channel, a control or a station.

export type Quality = "ok" | "missing" | "stale";
export type SeriesPoint = [number, number | string | null, Quality];

export type ChannelInfo = {
  key: string; name: string; unit: string; kind: "continuous" | "step" | "categorical";
  instance: string | null; source: string; decimals: number; labels?: Record<string, string>;
};
export type SignalInfo = { role: string; name: string; channels: ChannelInfo[]; required: boolean; suggested: boolean;
  /** REQ-S-04 / E-02: the recording has no such channel; the sentence says so (not recorded, or no command logged) */
  unrecorded?: string };

export type Cell = { channel: string; value: number | string | null; text: string; sd: number | null; diff: number | null; diff_text: string };
export type Row = { label: string; role: string; when: string; cells: Cell[] };
export type CardItem = { kind: "range" | "equals" | "target" | "stable" | "pair" | "station" | "series" | "measure" | "reference" | "expect" | "run" | "direction";
  text: string; role?: string; channel?: string };
export type ReferenceRow = { role: string; name: string; entry: string; doc: string; row: string; measured: string; value: string;
  percent: number; category: string; expect: string; matches: boolean };
export type SeriesView = {
  x: { name: string; unit: string }; y: { name: string; unit: string; decimals: number };
  values: number[]; index: number; done: boolean;
  points: { x: number; y: number; role: string; text: string }[];
  predicted: string | null; shape_names: Record<string, string>;
  fit: { slope: number; intercept: number } | null;
};
export type Instance = { instance: string; channel: string; station_channel: string; name: string; station_name: string };
export type Reveal = { name: string; station_name: string; t: number; instance: string; text: string; station_text: string; prediction: string; recheck: boolean; record?: boolean; categories?: { id: string; name: string }[] };
export type TestAction = {
  ref: string; type: string; label: string; control?: string; kind?: "continuous" | "level";
  values?: string[] | null; labels?: Record<string, string>; range?: [number, number] | null; step?: number | null; unit?: string; role?: string | null;
  instrument?: string; instances?: Instance[];
  reference?: string; entries?: { id: string; name: string; unit: string }[];   // a reference document (nameplate)
  run?: string; text?: string;                                                 // the next run of the exercise
  record?: string; categories?: { id: string; name: string }[];                // the data record (measured then, missing, earlier)
};
export type Verdict = { verdict: "matches" | "not_yet" | "invalid"; text: string; checks: { ok: boolean; text: string; condition: boolean }[] };
export type Hypothesis = { text: string; expect: string; code?: string | null };

export type FlowView = {
  id: string; kind: "flow"; label: string;
  exercise: { id: string; title: string; task: string; source: "sim" | "recording" | "live"; run: string; window_s: number; dt: number };
  station: { title: string };
  /** the station's safety briefing, until the group confirms it (only when the lesson turned it on) */
  briefing?: { icon?: string; text: string; why?: string }[] | null;
  /** the group sets the station up and reads its displays; the teacher approves before the run (lesson module) */
  station_setup?: { sent: boolean; returned: string | null; items: StationReading[] } | null;
  /** REQ-W-01: operator of the screen and recorder, in a group of two or more (names from the class roster) */
  roles?: { operator: string; recorder: string; operator_name?: string; recorder_name?: string; swaps: number; swap_due: boolean } | null;
  /** the teacher turned on the simple display for this group */
  simple?: boolean;
  /** the teacher merged this group into another one: its name */
  merged_into?: string | null;
  phases: { key: string; title: string; state: "done" | "current" | "todo" }[];
  phase: string; steps: string[]; ended: null | "done" | "open";
  /** docs/23, stage 10: the group's personal summary once the exercise ended, from its abilities */
  summary?: { did_well: string; improve: string; reflect_question: string; new: string[] } | null;
  /** plan L10: the numeric question after the exercise; the screen gets only whether the number was right */
  extension?: { question: string; unit: string; answered: { value: number; correct: boolean; tries: number; left: number } | null } | null;
  capture: { kind?: "window" | "snapshot"; role?: string; label?: string; while_running?: boolean } | null;
  needs: { ok: boolean; text: string }[];
  mentor: { text: string; trigger: string | null; move: string; why: string; label: string } | null;
  /** docs/21 section 15: what the lesson turned on (content/modules.yaml) */
  modules?: { read_aloud: boolean; large_text: boolean; ai_why: boolean; free_question: boolean; hand: boolean; glossary?: boolean };
  /** docs/20: the terms taught at the lesson's level, in its words */
  glossary?: { term: string; def: string }[];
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
    series: SeriesView | null;
    references: ReferenceRow[];
    predictions: { text: string; shape?: string }[];
    hypotheses: { items: Hypothesis[]; leading: number | null } | null;
    plan: { action: TestAction; changes: Record<string, unknown>; hold: string[]; prediction: Record<string, unknown>;
            change_mind: string; card: CardItem[]; confirmed: boolean;
            reveal?: { instance: string; t: number; row: string; record?: string } | null;
            series?: { values: number[]; index: number } | null;
            reference?: { row: string; role: string; entry: string } | null;
            runs?: { run: string; label: string } | null } | null;
    verdict: Verdict | null;
    conclusion: { text: string; rows: string[]; ok: boolean } | null;
    transfer: { text: string; accepted: boolean; good: boolean } | null;
  };
  actions: { tests: TestAction[]; loops: string[]; transfer_question: string };
  shapes: Record<string, string> | null;      // the shapes of a relation a group may predict (characterization)
  reference_names: Record<string, string> | null;   // below / near / above a reference value
  directions: Record<string, string> | null;        // up / down / same between two runs
};

export class FlowRefused extends Error {
  reasons: string[]; trigger: string | null; view: FlowView | null;
  constructor(reasons: string[], trigger: string | null, view: FlowView | null) {
    super(reasons.join(" · ")); this.reasons = reasons; this.trigger = trigger; this.view = view;
  }
}

async function call(method: string, path: string, body?: unknown, base = "/api/flows"): Promise<FlowView> {
  const res = await fetch(`${base}${path}`, {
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
  /** REQ-R-02: the teacher's read-only mirror of the group's screen (no tablet token needed) */
  mirror: (id: string, since = -1) => call("GET", `/${id}/mirror?since=${since}`, undefined, "/api/teacher/flows"),
};
