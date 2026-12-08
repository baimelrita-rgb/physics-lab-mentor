export type Point = { t: number; value: number | null; quality: string; age_s: number };
export type Reading = {
  id: string; channel: string; t: number; value: number | null; unit: string;
  quality: string; age_s: number; name: string;
};
export type Proposal = {
  id: string; label: string; ok: boolean; provider: string; created: string; title: string; subtitle: string;
  checks: { id: string; title: string; ok: boolean; detail: string }[];
  student: { goal: string; check: { question: string; choices: string[] }; predict: string; observe: string; hints: string[]; recheck: string; exit: string };
  structure: { stop_s: number; windows: Record<string, [number, number]>; initial: string[]; hypotheses: string[] };
  teacher: { cause: string; conclusion: string; evidence: string[] };
};
export type GeneratorHome = {
  provider: string; provider_label: string; proposals: Proposal[];
  labels: { id: string; cause: string; cause_label: string; station: string; used_by: string[]; labeled_by: string; labeled_at: string }[];
};
export type StationType = { id: string; title: string; short: string; path: { id: string; name: string; sub: string; groups: string[] }[] };
/** Why the mentor said it (content/brains/moves.yaml) and who phrased it. */
export type WhyInfo = { move: string; why: string; label: string; source: string; source_label: string };
/** Items 3 and 5 (docs/15): a report written by Claude, or the deterministic draft from the same facts. */
export type AssistReport<T> = { report: T; source: "llm" | "draft"; source_label: string; failures?: string[] };
export type GroupAssessment = {
  summary: string; strengths: string[]; gaps: string[];
  aspect_notes: { aspect: string; suggested_score: number; agree_with_rubric: boolean; note: string }[];
  comment_for_grade: string; parent_explanation: string; question_to_ask: string };
export type StudentReport = { summary: string; trend: string; strengths: string[]; focus: string[]; next_step: string; parent_explanation: string };
export type Reflection = { did_well: string; improve: string; reflect_question: string };
export type View = {
  id: string; state: string; state_rev: number; paused: boolean; step: number; steps: string[];
  exercise: {
    id: string; number: string; status: string; stop_s: number;
    duration: number; windows: Record<string, [number, number]>;
    cards: { id: string; title: string; body: string; formula?: string; formula_note?: string; formula_mode?: "card" | "tip" }[];
    check: { question: string; choices: string[]; highlight_card: string; explain?: string | null };
    predict_channels: { key: string; name: string; gender: "m" | "f" | "fpl" }[];
    hypotheses: { code: string; label: string; explain: string; kind?: "change" | "fault" | "none" }[];
  };
  recording: { alias: string; origin: string; runs: { from: number; label: string }[] };
  visible_t: number;
  groups: { id: string; title: string; channels: { key: string; name: string; unit: string; info: string; open: boolean }[] }[];
  series: Record<string, { name: string; unit: string; points: Point[] }>;
  readings: Reading[];
  hints: { used: number; quota: number; left?: number; wait?: number; given: string[]; sources: string[]; why?: WhyInfo[] };
  ui?: Record<string, unknown>; theory_tries?: number; chat?: { q: string; a: string }[];
  messages?: string[]; from_teacher?: { note: string; total: number | null } | null;
  lesson_closed?: boolean; stopped?: boolean; merged_into?: { id: string; label: string } | null;
  note_from_teacher: string | null;
  mentor_reply: ({ text: string; chips: string[] } & Partial<WhyInfo>) | null;
  can_ask: boolean;
  simple?: boolean;
  extension?: { question: string; unit: string; answered: { value: number; correct: boolean; left?: number } | null } | null;
  practice: boolean;        // practice without a lesson: the screen may offer a way back home
  label: string;
  mentor: string;
  feedback: ({ outcome: string; message: string; passed: boolean } & Partial<WhyInfo>) | null;
  theory_answer: { choice: number; correct: boolean } | null;
  prediction: { directions: Record<string, string>; text: string; sketch?: Record<string, [number, number][]> } | null;
  hypothesis: string | null;
  exit_answer: string | null;
  hand: boolean;
  hold: boolean;
  contradiction: { text: string; channel: string } | null;
  min_readings: number;
  safety: { required: boolean; acked: boolean; briefing: { icon: string; text: string; why?: string }[] };
  station_check: { required: boolean; done: boolean;
    items: { key: string; what: string; display: string; expect: string; info: string; result: "ok" | "bad" | null }[] };
  held: boolean;
  glossary: { term: string; def: string }[];
  station: StationType;
  reflection?: AssistReport<Reflection> | null;
  summary: { cause: string; right?: boolean; decisive: string[]; prediction_checks: { channel: string; predicted: string; actual: string; match: boolean }[];
             attempts: number; hints: number; teacher_hints?: number; tip: string } | null;
};
export type ExerciseItem = { id: string; number: string; status: string; available: boolean };
export type TeacherExercise = ExerciseItem & { title: string; subtitle: string; goal?: string; meta_minutes?: number | string; meta_grades?: string; meta_prior?: string; levels_ok?: string[];
  kind?: "inquiry"; source?: "sim" | "recording" | "live"; archetype?: string; archetype_title?: string; station_title?: string; generated?: boolean;
  scaffold_keys?: string[]; scaffolds_by_level?: Record<string, string[]> };
export type Level = { id: string; grade: string; units: number | null; label: string; simple_default: boolean };
export type LessonModule = { id: string; title: string; what: string; group: string; group_title: string; default: boolean; locked: boolean };
export type LessonSettings = {
  exercise_id: string; class_name: string; date: string; stations: number;
  hint_quota: number; allow_ask: boolean; deduction: "none" | "per_hint"; planned: boolean; setup_ack: boolean;
  safety_briefing?: boolean;
  station_check?: boolean;
  simple_view?: boolean;
  level?: string;
  modules?: Record<string, boolean>;
  run_speed?: number;                 // inquiry exercises: 1, 2 or 4 times real time
  scaffolds?: Record<string, boolean>; // inquiry exercises: the teacher's scaffold override
};
export type LessonItem = {
  has_note?: boolean;
  id: string; code: string; exercise_id: string; number: string; title: string; joined: number; stations: number;
  class_name: string; date: string; planned: boolean; closed: boolean; attention?: number; safety?: number;
  level?: string; level_label?: string;
};
export type PrepStation = { id: string; name: string; mode: string; status: string; components: string[]; usable: boolean; reason?: string };
/** The prep page of an inquiry exercise (docs/23, stage 8). */
export type InquiryPreview = {
  kind: "inquiry"; id: string; number: string; title: string; subtitle: string; status: string; station: string;
  source: "sim" | "recording" | "live"; task: string; phases: { title: string; prompt: string }[]; hints: string[];
  events: { when: string; text: string; teacher: boolean }[]; abilities: string[];
  scaffolds_by_level: Record<string, string[]>; scaffold_keys: string[];
  key: { cause: string; control: string; conclusion: string };
};
export type Preview = {
  kind?: undefined;
  id: string; number: string; title: string; subtitle: string; status: string;
  student: { goal: string; cards: string[]; check: string; predict: string; observe: string; stop_s: number;
    hypotheses: string[]; channels: string[]; hints: string[]; recheck: string | null; exit: string };
  key: { check_answer: string; cause: string; evidence: string[]; conclusion: string };
  timeline: { duration: number; stop_s: number; windows: Record<string, [number, number]>; runs: number };
  setup: {
    mode: string; note: string; point: string;
    components: SetupComponent[];
    expect: { channel: string; name: string; unit: string; value: number }[];
    scenario: { t: [number, number]; component: string; component_name: string; how: "physical" | "software"; action: string; note?: string }[];
    live: { ok: boolean; note: string };
    envelope: { id: string; title: string; status: string; level: "ok" | "warn" | "stop"; value: number | null; limit: number | null }[];
  };
};
export type ContentItem = { id: string; number: string; title: string; subtitle: string; status: string; errors: number; edited: boolean };
export type ContentField = { path: string; label: string; kind: "text" | "list" | "index"; audience: "student" | "teacher";
  source: string; value: unknown; changed: boolean };
export type ContentDoc = {
  id: string; number: number; status: string; base_status: string; version: string; approved_by: string | null; approved_at: string | null;
  fields: ContentField[]; errors: { path: string; message: string }[];
  fixed: { recording: string; stop_s: number; cause: string; evidence: string[] };
  history: { exercise: string; at: string; by: string; field: string; old?: unknown; new?: unknown; pending?: boolean }[];
  review?: boolean; pending?: { path: string; label: string; value: unknown }[];
};
export type RosterStudent = { id: string; name: string; active: boolean };
export type Mis = { id: string; label: string };
export type StudentsOverview = {
  class_name: string; aspects: string[]; sessions: number; unassigned_sessions: number;
  students: { id: string; name: string; active: boolean; lessons: number; aspects: (number | null)[]; finished: number;
    hints: number | null; misconceptions: Mis[]; trend: (number | null)[]; last: string | null; last_level?: string | null; abilities?: Record<string, number | null> }[];
  abilities?: { id: string; title: string }[];
};
export type StudentDetail = {
  student: RosterStudent; aspects: string[]; averages: (number | null)[];
  sessions: { lesson: string; session: string; date: string; number: number; title: string; group: string; partners: string[];
    level?: string; level_label?: string;
    stage: string; finished: boolean; scores: (number | null)[]; confirmed: boolean; total: number; hints: number;
    misconceptions: Mis[]; teacher_note: string }[];
  mastery: { id: string; title: string; value: number | null; sessions: number }[];
  inquiry?: { lesson: string; session: string; date: string; level?: string; level_label?: string; title: string; group: string;
    partners: string[]; finished: boolean; confirmed: boolean; abilities: { id: string; title: string; value: number | null }[];
    total: number | null; out_of: number; misconceptions?: Mis[] }[];
  ability_mastery?: { id: string; title: string; value: number | null; sessions: number }[];
};
/** docs/23, stage 10: the abilities of inquiry lessons, an average 0–2 per ability and a row per student. */
export type AbilityTable = {
  items: { id: string; title: string; levels: string[]; class: number | null; groups: number }[];
  rows: { label: string; sessions: number; values: Record<string, number | null> }[];
};
export type ClassData = {
  class_name: string; days: number | null; threshold_s: number; aspects: string[];
  lessons: { id: string; date: string; exercise: string; number: string; groups: number; level?: string; level_label?: string }[];
  level?: string; level_label?: string; mixed_levels?: string[];
  abilities?: AbilityTable;
  heatmap: { label: string; sessions: number; finished: number; aspects: (number | null)[]; hints: number | null; confirmed: number }[];
  misconceptions: { id: string; label: string; groups: number; group_names: string[]; sessions: number;
    trend: { lesson: string; date: string; share: number | null }[]; direction: "up" | "down" | "flat" | null }[];
  stages: { state: string; label: string; sessions: number; median_s: number | null; max_s: number | null; stuck: number; hints: number }[];
  mastery: { id: string; title: string; class: number | null; sessions: number; groups: Record<string, number | null> }[];
};
export type SetupItem = { param: string; value: string | number; unit?: string; note?: string; status?: string; channel?: string; tolerance?: number };
export type SetupComponent = { id: string; name: string; model: string; needed: boolean; channels: string[]; settings: SetupItem[] };

export type Alert = { kind: string; title: string; text: string; suggest: string; station?: string; session?: string; event?: string };
export type Card = {
  kind?: "flow";
  id: string; label: string; members: string[]; member_names?: string[]; index: number; state: string; stage: string; step: number;
  seconds_in_state: number; paused: boolean; hypothesis: string | null; hypothesis_label: string | null;
  questions?: { definition: number; confusion: number };
  phase?: number; phase_label?: string; locked?: boolean; finished?: boolean; simple?: boolean;
  hints_used: number; quota: number; flag: string | null; urgency: number; alerts: Alert[]; hand_since: number | null;
  rubric: (number | null)[]; total: number; confirmed: boolean;
  rubric_why: string[]; total_formula: string; deduction: number;
  hints_total: number; can_hint: boolean; next_hint: string | null;
};
/** An inquiry group on the teacher's screens (docs/23, stage 8). */
export type FlowCard = {
  kind: "flow"; id: string; label: string; members: string[]; member_names?: string[]; index: number;
  phase: string; phase_label: string; phase_n: number; phases_total: number; step: number; stage: string; seconds_in_state: number;
  paused: boolean; ended: null | "done" | "open"; finished: boolean; hand_since: number | null;
  problem: { kind: string; text: string } | null; hypothesis_label: string | null; unmapped: string[]; early_marks: number;
  misconceptions?: Mis[];
  verdict: null | "matches" | "not_yet" | "invalid"; hints_used: number; quota: number; hints_total: number; can_hint: boolean;
  next_hint: string | null; gates: string[]; mentor: string | null; alerts: Alert[]; urgency: number; flag: string | null;
  abilities_total: number | null; abilities_out_of: number; confirmed: boolean; locked: boolean; scaffolds: Record<string, boolean>;
};
export type FlowAbility = { id: string; title: string; score: number | null; why: string; meaning: string; confirmed: number | null; levels: string[] };
export type FlowTimelineItem = { at_s: number; t_run: number | null; type: string; stream: "student" | "mentor" | "teacher" | "run";
  stream_label: string; phase: string; text: string; mark: null | "early" | "correction" };
export type FlowDetail = FlowCard & {
  exercise: string; title: string; now: number; key: { cause?: string; control?: string; conclusion?: string }; key_label: string;
  timeline: FlowTimelineItem[]; rubric: { items: FlowAbility[]; out_of: number; total: number | null; confirmed: boolean; note: string; locked: boolean };
  teacher_events: { id: string; log: string }[]; open_missing: string | null; scaffold_keys: string[];
  discussion?: { kind: string; title: string; text: string }[];
  scenarios: { id: string; title: string; note: string; can: boolean; why: string }[];
  conclusion: { text: string } | null; transfer: { text: string } | null;
};
export type FlowAct = { text?: string; hold?: boolean; gate?: string; scenario?: string; scores?: Record<string, number>; scaffolds?: Record<string, boolean>; locked?: boolean };

export type Live = {
  working?: number;
  closes_in_s?: number | null;
  lesson: { kind?: "inquiry" | "classic"; id: string; code: string; exercise_id: string; number?: string; title: string; subtitle: string; status: string; stop_s: number; elapsed: number; closed: boolean; class_name?: string; level?: string; level_label?: string; note?: string; warned?: boolean; note_by?: string; share?: "note" | "grade" | "none" };
  cards: Card[]; attention: string[]; alerts: Alert[]; rubric_aspects: string[];
  misconceptions: { id: string; label: string; count: number }[]; steps: string[];
  pace_limit: number; snapshots: { id: string; session_id: string; text: string; hypothesis?: string; readings?: { name: string; t: number; value: number | null; unit: string }[] }[]; rubric_help: Record<string, string>;
  confirm_result?: { confirmed: string[]; review: { id: string; label: string; reason: string }[] };
};
export type Detail = {
  id: string; label: string; state: string; stage: string;
  members: string[]; roster: { id: string; name: string }[]; other_groups?: { id: string; label: string }[];
  expected: { cause: string; cause_label: string; conclusion: string } | null;
  prediction: { directions: Record<string, string>; text: string } | null;
  theory_answer: { choice: number; correct: boolean } | null;
  hypothesis_label: string | null; readings: Reading[];
  attempts: { text: string; outcome: string; message: string; passed: boolean; misconception: string | null; missing: string[];
    outcome_label?: string; misconception_label?: string | null; hypothesis_label?: string | null }[];
  total?: { sum: number; deduction: number; total: number; formula: string };
  substitute?: boolean;
  exit_answer: string | null; exit_check?: { ok: boolean; concepts: string[]; wrong: string[] } | null; rubric: (number | null)[]; rubric_aspects: string[]; rubric_why?: string[];
  asks: { q: string; a: string; intent: string; source: string; state: string }[];
  confirmed_scores: number[] | null; teacher_note: string; locked?: boolean; finished?: boolean; simple?: boolean;
  hints: { level: number; text: string; by: string }[];
  timeline: { t?: number; at_s?: number; state?: string; type: string; [k: string]: unknown }[];
};

export class ApiError extends Error {
  status = 0;
  detail: Record<string, string> | null = null;      // the server's structured detail (e.g. which group already exists)
  constructor(message: string, status = 0, detail: Record<string, string> | null = null) { super(message); this.status = status; this.detail = detail; }
}

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(`/api${path}`, {
    method,
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  if (res.status === 401 && path.startsWith("/teacher")) {
    location.href = `/teacher/login?next=${encodeURIComponent(location.pathname)}`;
    return new Promise<T>(() => {});   // the page is leaving; keep callers waiting instead of erroring
  }
  if (!res.ok) {
    const j = await res.json().catch(() => ({}));
    throw new ApiError(j?.detail?.detail ?? j?.detail ?? res.statusText, res.status, typeof j?.detail === "object" ? j.detail : null);
  }
  return res.json();
}

export const api = {
  hand: (id: string, raised: boolean) => call<View>("POST", `/sessions/${id}/hand`, { raised }),
  keepHypothesis: (id: string) => call<View>("POST", `/sessions/${id}/contradiction/keep`),
  safetyAck: (id: string) => call<View>("POST", `/sessions/${id}/safety_ack`),
  stationCheck: (id: string, key: string, result: "ok" | "bad" | null) => call<View>("POST", `/sessions/${id}/station_check`, { key, result }),
  problem: (id: string, text = "", kind: "danger" | "tablet" | "other" = "danger") => call<View>("POST", `/sessions/${id}/problem`, { text, kind }),
  exercises: () => call<ExerciseItem[]>("GET", "/exercises"),
  create: (exercise_id: string, label = "עמדה 1") => call<View>("POST", "/sessions", { exercise_id, label }),
  join: (code: string, label: string, members: string[] = [], resume = false) => call<View>("POST", "/join", { code, label, members, resume }),
  joinInfo: (code: string) => call<{ class_name: string; roster: { id: string; name: string; taken: boolean }[] }>("GET", `/join/${code}`),
  get: (id: string) => call<View>("GET", `/sessions/${id}`),
  advance: (id: string) => call<View>("POST", `/sessions/${id}/advance`),
  theory: (id: string, choice: number) => call<View>("POST", `/sessions/${id}/theory`, { choice }),
  predict: (id: string, directions: Record<string, string>, text: string, sketch: Record<string, [number, number][]> = {}) =>
    call<View>("POST", `/sessions/${id}/prediction`, { directions, text, sketch }),
  hypothesis: (id: string, code: string) => call<View>("POST", `/sessions/${id}/hypothesis`, { code }),
  open: (id: string, key: string, expectation: string) =>
    call<View>("POST", `/sessions/${id}/channels/${key}/open`, { expectation }),
  close: (id: string, key: string) => call<View>("POST", `/sessions/${id}/channels/${key}/close`),
  reading: (id: string, channel: string, t: number) => call<View>("POST", `/sessions/${id}/readings`, { channel, t }),
  removeReading: (id: string, rid: string) => call<View>("DELETE", `/sessions/${id}/readings/${rid}`),
  hint: (id: string) => call<View>("POST", `/sessions/${id}/hints`),
  back: (id: string) => call<View>("POST", `/sessions/${id}/back`),
  ask: (id: string, text: string) => call<View>("POST", `/sessions/${id}/ask`, { text }),
  reflection: (id: string) => call<View>("POST", `/sessions/${id}/reflection`),
  /** Round 2, 5.1: screen state kept on the server, so a refresh does not lose it. Fire and forget. */
  ui: (id: string, key: string, value: unknown) => { call<{ ok: boolean }>("POST", `/sessions/${id}/ui`, { key, value }).catch(() => {}); },
  status: () => call<{ llm: boolean; llm_configured: boolean; model_phrase: string; demo: boolean; teacher_accounts: boolean; ai_provider: string; ai_label: string }>("GET", "/status"),
  reason: (id: string, text: string, cited: string[]) => call<View>("POST", `/sessions/${id}/reason`, { text, cited }),
  extension: (id: string, value: number) => call<View>("POST", `/sessions/${id}/extension`, { value }),
  exit: (id: string, text: string) => call<View>("POST", `/sessions/${id}/exit`, { text }),
};

export type Me = { user: string; name: string; demo: boolean; tenant?: string; role?: string; role_label?: string; can_approve?: boolean };
export const authApi = {
  me: () => call<Me>("GET", "/auth/me"),
  login: (username: string, password: string) => call<{ user: string; name: string }>("POST", "/auth/login", { username, password }),
  logout: () => call<{ ok: boolean }>("POST", "/auth/logout"),
};

export const teacherApi = {
  flow: (fid: string) => call<FlowDetail>("GET", `/teacher/flows/${fid}`),
  flowAct: (fid: string, name: string, body: FlowAct = {}) => call<FlowDetail>("POST", `/teacher/flows/${fid}/act/${name}`, body),
  flowTrigger: (fid: string, event_id: string) => call<FlowDetail>("POST", `/teacher/flows/${fid}/trigger`, { event_id }),
  exercises: () => call<TeacherExercise[]>("GET", "/teacher/exercises"),
  createLesson: (body: Partial<LessonSettings> & { exercise_id: string }) => call<Live>("POST", "/teacher/lessons", body),
  lessons: () => call<LessonItem[]>("GET", "/teacher/lessons"),
  openLesson: (lid: string) => call<Live>("POST", `/teacher/lessons/${lid}/open`),
  contentList: () => call<ContentItem[]>("GET", "/teacher/content"),
  content: (id: string) => call<ContentDoc>("GET", `/teacher/content/${id}`),
  contentSave: (id: string, changes: Record<string, unknown>, version?: string) =>
    call<{ saved: boolean; pending?: boolean; changed: string[]; errors: { path: string; message: string }[]; exercise: ContentDoc }>("PUT", `/teacher/content/${id}`, { changes, version }),
  generator: () => call<GeneratorHome>("GET", "/teacher/generator"),
  generate: (rid: string) => call<Proposal>("POST", `/teacher/generator/${encodeURIComponent(rid)}`),
  addProposal: (pid: string) => call<{ exercise_id: string }>("POST", `/teacher/generator/proposals/${pid}/add`),
  dropProposal: (pid: string) => call<{ ok: boolean }>("DELETE", `/teacher/generator/proposals/${pid}`),
  contentAction: (id: string, action: "approve" | "revert") => call<ContentDoc>("POST", `/teacher/content/${id}/${action}`),
  roster: (class_name: string) => call<RosterStudent[]>("GET", `/teacher/roster?class_name=${encodeURIComponent(class_name)}`),
  levels: () => call<{ levels: Level[]; default: string }>("GET", "/teacher/levels"),
  modules: (exercise_id: string, level: string) => call<{ groups: Record<string, string>; modules: LessonModule[] }>("GET",
    `/teacher/modules?exercise_id=${encodeURIComponent(exercise_id)}&level=${encodeURIComponent(level)}`),
  demoClass: () => call<{ class_name: string; students: number; lessons: number }>("POST", "/teacher/demo-class"),
  rosterAdd: (class_name: string, names: string[]) =>
    call<{ students: RosterStudent[]; skipped: string[] }>("POST", "/teacher/roster", { class_name, names }),
  rosterEdit: (id: string, class_name: string, patch: { name?: string; active?: boolean }) =>
    call<RosterStudent>("PATCH", `/teacher/roster/${id}`, { class_name, ...patch }),
  setMembers: (sid: string, members: string[]) => call<{ members: string[] }>("POST", `/teacher/sessions/${sid}/members`, { members }),
  students: (class_name: string) => call<StudentsOverview>("GET", `/teacher/students?class_name=${encodeURIComponent(class_name)}`),
  studentAssist: (id: string, class_name: string) =>
    call<AssistReport<StudentReport>>("GET", `/teacher/students/${id}/assist?class_name=${encodeURIComponent(class_name)}`),
  student: (id: string, class_name: string) =>
    call<StudentDetail>("GET", `/teacher/students/${id}?class_name=${encodeURIComponent(class_name)}`),
  classes: () => call<{ name: string; lessons: number; years?: string[]; level?: string; level_label?: string }[]>("GET", "/teacher/classes"),
  users: () => call<UserRow[]>("GET", "/teacher/users"),
  limits: () => call<LimitRow[]>("GET", "/teacher/safety-limits"),
  approveLimit: (id: string, note: string) => call<LimitRow[]>("POST", `/teacher/safety-limits/${id}/approve`, { note }),
  review: () => call<{ review: boolean; can_set?: boolean }>("GET", "/teacher/content-review"),
  setReview: (on: boolean) => call<{ review: boolean }>("POST", "/teacher/content-review", { on }),
  userAdd: (username: string, name: string, role: string) => call<{ username: string; password: string }>("POST", "/teacher/users", { username, name, role }),
  userPatch: (username: string, patch: { role?: string; active?: boolean }) => call<UserRow[]>("PATCH", `/teacher/users/${username}`, patch),
  trend: (year?: string) => call<TrendRow[]>("GET", `/teacher/trend${year ? `?year=${encodeURIComponent(year)}` : ""}`),
  classView: (name: string, days: number | null, year?: string | null) =>
    call<ClassData>("GET", `/teacher/class?name=${encodeURIComponent(name)}${days ? `&days=${days}` : ""}${year ? `&year=${encodeURIComponent(year)}` : ""}`),
  prepStations: () => call<PrepStation[]>("GET", "/teacher/prep/stations"),
  preview: (id: string) => call<Preview | InquiryPreview>("GET", `/teacher/prep/${id}`),
  live: (lid: string) => call<Live>("GET", `/teacher/lessons/${lid}`),
  share: (lid: string, share: "note" | "grade" | "none") => call<Live>("POST", `/teacher/lessons/${lid}/share`, { share }),
  lessonAction: (lid: string, action: "pause" | "resume" | "close" | "close_all" | "warn5") => call<Live>("POST", `/teacher/lessons/${lid}/${action}`),
  pace: (lid: string, step: number) => call<Live>("POST", `/teacher/lessons/${lid}/pace`, { step }),
  lessonLevel: (lid: string, level: string) => call<Live>("POST", `/teacher/lessons/${lid}/level`, { level }),
  addSnapshot: (lid: string, session_id: string, text: string, attempt?: number) => call<Live>("POST", `/teacher/lessons/${lid}/snapshots`, { session_id, text, attempt }),
  removeSnapshot: (lid: string, id: string) => call<Live>("DELETE", `/teacher/lessons/${lid}/snapshots/${id}`),
  confirmAll: (lid: string) => call<Live>("POST", `/teacher/lessons/${lid}/confirm_all`),
  detail: (sid: string) => call<Detail>("GET", `/teacher/sessions/${sid}`),
  rename: (sid: string, label: string) => call<Detail>("POST", `/teacher/sessions/${sid}/rename`, { label }),
  assist: (sid: string) => call<AssistReport<GroupAssessment>>("GET", `/teacher/sessions/${sid}/assist`),
  flowAssist: (fid: string) => call<AssistReport<GroupAssessment>>("GET", `/teacher/flows/${fid}/assist`),
  note: (sid: string, note: string) => call<Detail>("POST", `/teacher/sessions/${sid}/note`, { note }),
  scores: (sid: string, scores: number[], note: string) => call<Detail>("POST", `/teacher/sessions/${sid}/scores`, { scores, note }),
  lock: (sid: string, locked: boolean) => call<Detail>("POST", `/teacher/sessions/${sid}/lock`, { locked }),
  extend: (lid: string) => call<Live>("POST", `/teacher/lessons/${lid}/extend`),
  lessonNote: (lid: string, text: string) => call<Live>("POST", `/teacher/lessons/${lid}/note`, { text }),
  merge: (sid: string, into: string) => call<Live>("POST", `/teacher/sessions/${sid}/merge`, { into }),
  action: (sid: string, action: "pause" | "resume" | "hint" | "message" | "release" | "hand_done" | "concern_done" | "hold_release" | "simple" | "offtopic_done", text?: string, expect?: string) =>
    call<Detail>("POST", `/teacher/sessions/${sid}/${action}`,
      text !== undefined || expect !== undefined ? { text: text ?? "", expect: expect ?? "" } : undefined),
};

export type LimitRow = { id: string; title: string; min: number | null; max: number | null; source: string; status: string;
  approved_by: string | null; approved_at: string | null; note: string };
export type UserRow = { username: string; name: string; role: string; role_label: string; active: boolean; me: boolean };
export type TrendRow = { teacher?: string; class_name: string; year: string; level?: string; level_label?: string; change: number | null; aspects?: number[] | null;
  abilities?: { id: string; title: string; average: number | null }[];
  lessons: { date: string; exercise: string; groups: number; joined?: number; average: number; aspects?: number[] | null }[] };
