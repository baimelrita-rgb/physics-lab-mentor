/** Items 3 and 5 (docs/15): a report written by Claude, or the deterministic draft from the same facts. */
export type AssistReport<T> = { report: T; source: "llm" | "draft"; source_label: string; failures?: string[] };
export type GroupAssessment = {
  summary: string; strengths: string[]; gaps: string[];
  aspect_notes: { aspect: string; suggested_score: number; agree_with_rubric: boolean; note: string }[];
  comment_for_grade: string; parent_explanation: string; question_to_ask: string };
export type StudentReport = { summary: string; trend: string; strengths: string[]; focus: string[]; next_step: string; parent_explanation: string };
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
  /** REQ-R-07: checks on a fresh group of this exercise, before the lesson */
  ready?: { ok: boolean; text: string }[];
  scaffolds_by_level: Record<string, string[]>; scaffold_keys: string[];
  key: { cause: string; control: string; conclusion: string };
};
export type RosterStudent = { id: string; name: string; active: boolean };
export type Mis = { id: string; label: string };
export type StudentsOverview = {
  class_name: string; sessions: number; unassigned_sessions: number;
  students: { id: string; name: string; active: boolean; lessons: number; finished: number;
    hints: number | null; misconceptions: Mis[]; last: string | null; last_level?: string | null; abilities: Record<string, number | null> }[];
  abilities: { id: string; title: string }[];
};
export type StudentDetail = {
  student: RosterStudent;
  inquiry: { lesson: string; session: string; date: string; level?: string; level_label?: string; title: string; group: string;
    partners: string[]; finished: boolean; confirmed: boolean; abilities: { id: string; title: string; value: number | null }[];
    total: number | null; out_of: number; teacher_note?: string; misconceptions?: Mis[] }[];
  ability_mastery: { id: string; title: string; value: number | null; sessions: number }[];
};
/** docs/23, stage 10: the abilities of inquiry lessons, an average 0–2 per ability and a row per student. */
export type AbilityTable = {
  items: { id: string; title: string; levels: string[]; class: number | null; groups: number }[];
  rows: { label: string; sessions: number; values: Record<string, number | null> }[];
};
export type ClassData = {
  class_name: string; days: number | null; threshold_s: number;
  lessons: { id: string; date: string; exercise: string; number: string; groups: number; level?: string; level_label?: string }[];
  level?: string; level_label?: string; mixed_levels?: string[];
  abilities?: AbilityTable;
  misconceptions: { id: string; label: string; groups: number; group_names: string[]; sessions: number;
    trend: { lesson: string; date: string; share: number | null }[]; direction: "up" | "down" | "flat" | null }[];
  stages: { state: string; label: string; sessions: number; median_s: number | null; max_s: number | null; stuck: number; hints: number }[];
};

export type Alert = { kind: string; title: string; text: string; suggest: string; station?: string; session?: string; event?: string };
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
  simple: boolean; note: string; briefing: null | "pending" | "done";
  roles: null | { operator: string; recorder: string; swapped: boolean };
  station: null | { state: "todo" | "sent" | "approved"; returned: string | null; readings: StationReading[] };
};
export type StationReading = { id: string; display: string; name: string; unit: string; expected: number; tolerance: number;
  approx: boolean; what: string; info: string; value: number | null; match: boolean };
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
export type FlowAct = { text?: string; hold?: boolean; gate?: string; scenario?: string; scores?: Record<string, number>; scaffolds?: Record<string, boolean>; locked?: boolean; on?: boolean };

export type Live = {
  working?: number;
  closes_in_s?: number | null;
  lesson: { kind?: "inquiry"; id: string; code: string; exercise_id: string; number?: string; title: string; subtitle: string; status: string; elapsed: number; closed: boolean; class_name?: string; level?: string; level_label?: string; note?: string; warned?: boolean; note_by?: string; share?: "note" | "grade" | "none" };
  cards: FlowCard[]; attention: string[]; alerts: Alert[];
  misconceptions: { id: string; label: string; count: number }[]; steps: string[];
  snapshots: { id: string; session_id: string; text: string; hypothesis?: string; readings?: { name: string; t: number; value: number | null; unit: string }[] }[];
  confirm_result?: { confirmed: string[]; review: { id: string; label: string; reason: string }[] };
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
  exercises: () => call<ExerciseItem[]>("GET", "/exercises"),
  create: (exercise_id: string, label = "עמדה 1") => call<{ id: string }>("POST", "/sessions", { exercise_id, label }),
  join: (code: string, label: string, members: string[] = [], resume = false) => call<{ id: string }>("POST", "/join", { code, label, members, resume }),
  joinInfo: (code: string) => call<{ class_name: string; roster: { id: string; name: string; taken: boolean }[] }>("GET", `/join/${code}`),
  status: () => call<{ llm: boolean; llm_configured: boolean; model_phrase: string; demo: boolean; teacher_accounts: boolean; ai_provider: string; ai_label: string }>("GET", "/status"),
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
  flowRename: (fid: string, label: string) => call<FlowDetail>("POST", `/teacher/flows/${fid}/rename`, { label }),
  flowMembers: (fid: string, members: string[]) => call<FlowDetail>("POST", `/teacher/flows/${fid}/members`, { members }),
  flowMerge: (fid: string, into: string) => call<FlowDetail>("POST", `/teacher/flows/${fid}/merge`, { into }),
  flowTrigger: (fid: string, event_id: string) => call<FlowDetail>("POST", `/teacher/flows/${fid}/trigger`, { event_id }),
  exercises: () => call<TeacherExercise[]>("GET", "/teacher/exercises"),
  createLesson: (body: Partial<LessonSettings> & { exercise_id: string }) => call<Live>("POST", "/teacher/lessons", body),
  lessons: () => call<LessonItem[]>("GET", "/teacher/lessons"),
  openLesson: (lid: string) => call<Live>("POST", `/teacher/lessons/${lid}/open`),
  roster: (class_name: string) => call<RosterStudent[]>("GET", `/teacher/roster?class_name=${encodeURIComponent(class_name)}`),
  levels: () => call<{ levels: Level[]; default: string }>("GET", "/teacher/levels"),
  modules: (exercise_id: string, level: string) => call<{ groups: Record<string, string>; modules: LessonModule[] }>("GET",
    `/teacher/modules?exercise_id=${encodeURIComponent(exercise_id)}&level=${encodeURIComponent(level)}`),
  demoClass: () => call<{ class_name: string; students: number; lessons: number }>("POST", "/teacher/demo-class"),
  rosterAdd: (class_name: string, names: string[]) =>
    call<{ students: RosterStudent[]; skipped: string[] }>("POST", "/teacher/roster", { class_name, names }),
  rosterEdit: (id: string, class_name: string, patch: { name?: string; active?: boolean }) =>
    call<RosterStudent>("PATCH", `/teacher/roster/${id}`, { class_name, ...patch }),
  students: (class_name: string) => call<StudentsOverview>("GET", `/teacher/students?class_name=${encodeURIComponent(class_name)}`),
  studentAssist: (id: string, class_name: string) =>
    call<AssistReport<StudentReport>>("GET", `/teacher/students/${id}/assist?class_name=${encodeURIComponent(class_name)}`),
  student: (id: string, class_name: string) =>
    call<StudentDetail>("GET", `/teacher/students/${id}?class_name=${encodeURIComponent(class_name)}`),
  classes: () => call<{ name: string; lessons: number; years?: string[]; level?: string; level_label?: string }[]>("GET", "/teacher/classes"),
  users: () => call<UserRow[]>("GET", "/teacher/users"),
  limits: () => call<LimitRow[]>("GET", "/teacher/safety-limits"),
  approveLimit: (id: string, note: string) => call<LimitRow[]>("POST", `/teacher/safety-limits/${id}/approve`, { note }),
  userAdd: (username: string, name: string, role: string) => call<{ username: string; password: string }>("POST", "/teacher/users", { username, name, role }),
  userPatch: (username: string, patch: { role?: string; active?: boolean }) => call<UserRow[]>("PATCH", `/teacher/users/${username}`, patch),
  trend: (year?: string) => call<TrendRow[]>("GET", `/teacher/trend${year ? `?year=${encodeURIComponent(year)}` : ""}`),
  classView: (name: string, days: number | null, year?: string | null) =>
    call<ClassData>("GET", `/teacher/class?name=${encodeURIComponent(name)}${days ? `&days=${days}` : ""}${year ? `&year=${encodeURIComponent(year)}` : ""}`),
  prepStations: () => call<PrepStation[]>("GET", "/teacher/prep/stations"),
  preview: (id: string) => call<InquiryPreview>("GET", `/teacher/prep/${id}`),
  live: (lid: string) => call<Live>("GET", `/teacher/lessons/${lid}`),
  share: (lid: string, share: "note" | "grade" | "none") => call<Live>("POST", `/teacher/lessons/${lid}/share`, { share }),
  lessonAction: (lid: string, action: "pause" | "resume" | "close" | "close_all" | "warn5") => call<Live>("POST", `/teacher/lessons/${lid}/${action}`),
  lessonLevel: (lid: string, level: string) => call<Live>("POST", `/teacher/lessons/${lid}/level`, { level }),
  addSnapshot: (lid: string, session_id: string, text: string) => call<Live>("POST", `/teacher/lessons/${lid}/snapshots`, { session_id, text }),
  removeSnapshot: (lid: string, id: string) => call<Live>("DELETE", `/teacher/lessons/${lid}/snapshots/${id}`),
  confirmAll: (lid: string) => call<Live>("POST", `/teacher/lessons/${lid}/confirm_all`),
  flowAssist: (fid: string) => call<AssistReport<GroupAssessment>>("GET", `/teacher/flows/${fid}/assist`),
  extend: (lid: string) => call<Live>("POST", `/teacher/lessons/${lid}/extend`),
  lessonNote: (lid: string, text: string) => call<Live>("POST", `/teacher/lessons/${lid}/note`, { text }),
  action: (sid: string, action: "pause" | "resume" | "hint" | "message" | "hand_done" | "concern_done" | "hold_release" | "offtopic_done", text?: string, expect?: string) =>
    call<FlowDetail>("POST", `/teacher/sessions/${sid}/${action}`,
      text !== undefined || expect !== undefined ? { text: text ?? "", expect: expect ?? "" } : undefined),
};

export type LimitRow = { id: string; title: string; min: number | null; max: number | null; source: string; status: string;
  approved_by: string | null; approved_at: string | null; note: string };
export type UserRow = { username: string; name: string; role: string; role_label: string; active: boolean; me: boolean };
export type TrendRow = { teacher?: string; class_name: string; year: string; level?: string; level_label?: string; change: number | null; aspects?: number[] | null;
  abilities?: { id: string; title: string; average: number | null }[];
  lessons: { date: string; exercise: string; groups: number; joined?: number; average: number; aspects?: number[] | null }[] };
