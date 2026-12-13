/** Planificación kinésica — cliente (backend kine_plan/api.py, /api/kine). */
import { api, getToken } from "@/lib/api";

export type ActivityKind = "series" | "tiempo" | "tarea";

export interface KineArea {
  id: string;
  name: string;
  color: string;
  department: string | null;
  responsables: { id: number; name: string }[];
  is_active: boolean;
}

export interface KineMeta {
  club_id: string;
  areas: KineArea[];
  kinds: { value: ActivityKind; label: string }[];
  load_units: string[];
  /** Categorías en uso en el club, en el orden del maestro. */
  categories: string[];
  /** Las sugeridas para elegir (la categoría es texto libre). */
  category_suggestions: string[];
  /** Motivos de "no realizada". */
  reasons: string[];
  can_coordinate: boolean;
  editable_area_ids: string[];
  /** Quiénes ven todas las áreas (solo viene para la coordinación). */
  coordinators: { id: number; name: string }[];
}

export interface KineActivity {
  id: string;
  name: string;
  kind: ActivityKind;
  areas: { id: string; name: string; color: string }[];
  /** Agrupa el maestro ("Pliometría"); "" = sin categoría. */
  category: string;
  region: string;
  tags: string[];
  sets: number | null;
  reps: string;
  duration_min: number | null;
  load: number | null;
  load_unit: string;
  /** Carga en texto ("Banda morada"); se muestra en vez de `load`. */
  load_text: string;
  rest_sec: number | null;
  equipment: string;
  instructions: string;
  media_url: string;
  easier: string;
  harder: string;
  notes: string;
  is_active: boolean;
}

export type KineActivityIn = Omit<KineActivity, "id" | "areas"> & { area_ids: string[] };

export interface ImportPreview {
  rows: { line: number; name: string; action: "crear" | "actualizar"; errors: string[] }[];
  create: number;
  update: number;
  errors: number;
  committed: boolean;
}

export const fetchKineMeta = () => api<KineMeta>("/kine/meta");

export const fetchActivities = (params: {
  q?: string; area?: string; kind?: string; category?: string; includeInactive?: boolean;
}) => {
  const sp = new URLSearchParams();
  if (params.category) sp.set("category", params.category);
  if (params.q) sp.set("q", params.q);
  if (params.area) sp.set("area", params.area);
  if (params.kind) sp.set("kind", params.kind);
  if (params.includeInactive) sp.set("include_inactive", "true");
  return api<{ activities: KineActivity[] }>(`/kine/activities?${sp}`);
};

export const saveActivity = (body: KineActivityIn, id?: string) =>
  api<KineActivity>(id ? `/kine/activities/${id}` : "/kine/activities", {
    method: id ? "PATCH" : "POST",
    body: JSON.stringify(body),
  });

export function importActivities(file: File, commit: boolean): Promise<ImportPreview> {
  const fd = new FormData();
  fd.append("file", file);
  return api<ImportPreview>(`/kine/activities/import${commit ? "?commit=true" : ""}`, { method: "POST", body: fd });
}

export async function downloadActivitiesTemplate(): Promise<void> {
  const base = process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "") ?? "http://localhost:8000/api";
  const token = getToken();
  const res = await fetch(`${base}/kine/activities/template.xlsx`, {
    headers: token ? { Authorization: `Bearer ${token}` } : undefined,
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = "maestro-ejercicios.xlsx";
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

/** "3 × 6 · 20 kg" / "20 min" / "Tarea". */
export function prescriptionLabel(p: {
  kind: ActivityKind; sets: number | null; reps: string; duration_min: number | null;
  load: number | null; load_unit: string; load_text?: string;
}): string {
  if (p.kind === "tarea") return "Tarea";
  if (p.kind === "tiempo") return p.duration_min != null ? `${p.duration_min} min` : "Tiempo";
  const sr = p.sets && p.reps ? `${p.sets} × ${p.reps}` : p.sets ? `${p.sets} series` : p.reps || "";
  const load = p.load_text || (p.load != null ? `${p.load} ${p.load_unit}`.trim() : p.load_unit);
  return [sr, load].filter(Boolean).join(" · ") || "Series";
}

// ── áreas ────────────────────────────────────────────────────────────────────

export interface AreaIn {
  name: string;
  color: string;
  department_id: string | null;
  responsable_ids: number[];
  is_active: boolean;
}

export const fetchStaff = () => api<{ staff: { id: number; name: string }[] }>("/kine/staff");
export const fetchDepartments = () => api<{ departments: { id: string; name: string }[] }>("/kine/departments");
export const saveArea = (body: AreaIn, id?: string) =>
  api<KineArea>(id ? `/kine/areas/${id}` : "/kine/areas", { method: id ? "PATCH" : "POST", body: JSON.stringify(body) });

// ── protocolos ───────────────────────────────────────────────────────────────

export interface PrescriptionFields {
  sets: number | null;
  reps: string;
  duration_min: number | null;
  load: number | null;
  load_unit: string;
  rest_sec: number | null;
  instructions: string;
  /** Carga en texto: "Banda morada", "40-50-60-70", "RPE 8". */
  load_text: string;
  /** Bloque / superserie: "A1", "B2". */
  block: string;
}

export interface ProtocolItem extends PrescriptionFields {
  id?: string;
  activity_id: string;
  activity_name: string;
  kind: ActivityKind;
  activity_active?: boolean;
}

export interface KineProtocol {
  id: string;
  name: string;
  objective: string;
  when: string;
  audience: string;
  progression: string;
  is_active: boolean;
  area: { id: string; name: string; color: string };
  items: ProtocolItem[];
}

export interface ProtocolIn {
  name: string;
  area_id: string;
  objective: string;
  when: string;
  audience: string;
  progression: string;
  is_active: boolean;
  items: (PrescriptionFields & { activity_id: string })[];
}

export const fetchProtocols = (params: { area?: string; includeInactive?: boolean } = {}) => {
  const sp = new URLSearchParams();
  if (params.area) sp.set("area", params.area);
  if (params.includeInactive) sp.set("include_inactive", "true");
  return api<{ protocols: KineProtocol[] }>(`/kine/protocols?${sp}`);
};

export const saveProtocol = (body: ProtocolIn, id?: string) =>
  api<KineProtocol>(id ? `/kine/protocols/${id}` : "/kine/protocols", {
    method: id ? "PATCH" : "POST", body: JSON.stringify(body),
  });

/** Prescripción por defecto de una actividad del maestro. */
export const NO_CATEGORY = "Sin categoría";

/** Ejercicios agrupados por categoría: primero en el orden dado (el del
 *  maestro, `meta.categories`), luego las demás alfabéticas y al final los sin
 *  categoría. Dentro de cada grupo se respeta el orden recibido. */
export function groupByCategory<T extends { category: string }>(items: T[], order: string[] = []): [string, T[]][] {
  const groups = new Map<string, T[]>();
  for (const it of items) {
    const k = it.category || NO_CATEGORY;
    const g = groups.get(k);
    if (g) g.push(it); else groups.set(k, [it]);
  }
  const rank = (k: string) => (k === NO_CATEGORY ? Infinity : order.includes(k) ? order.indexOf(k) : order.length);
  return [...groups.entries()].sort(([a], [b]) => rank(a) - rank(b) || a.localeCompare(b));
}

export function defaultsFrom(a: KineActivity): PrescriptionFields {
  return {
    sets: a.sets, reps: a.reps, duration_min: a.duration_min, load: a.load, load_unit: a.load_unit,
    rest_sec: a.rest_sec, instructions: a.instructions ?? "", load_text: a.load_text ?? "", block: "",
  };
}

// ── semana y tareas ─────────────────────────────────────────────────────────

export type TaskStatus = "planned" | "done" | "partial" | "not_done";

export interface TaskItem extends ProtocolItem {
  done_reps: number[] | null;
  done: boolean | null;
  done_load: number | null;
  done_duration_min: number | null;
  done_comment: string;
}

export interface KineTask {
  id: string;
  date: string;
  player_id: string;
  area: { id: string; name: string; color: string };
  objective: string;
  status: TaskStatus;
  reason: string;
  comment: string;
  protocol: { id: string; name: string } | null;
  responsable: { id: number; name: string } | null;
  /** "pre" | "post" | "" — momento dentro de la sesión. */
  stage: string;
  /** "Clínica (Pre-Sesión)", "Gimnasio"… */
  stage_label: string;
  /** Sesión (hoja) a la que pertenece, si se planificó como sesión. */
  session_id: string | null;
  items: TaskItem[];
  /** 0–1; null = sin registro (no es 0 %). */
  progress: number | null;
}

export interface WeekDay { date: string; md: string; match: string | null; is_today: boolean }
export interface WeekPlayer { id: string; name: string; position: string; status: string; call_up: boolean }

export interface KineWeekData {
  category: { id: string; name: string };
  start: string;
  days: WeekDay[];
  players: WeekPlayer[];
  tasks: KineTask[];
  editable_area_ids: string[];
  flags: Record<string, PlayerFlag>;
  /** Objetivo de la semana de la categoría. */
  objective: string;
  /** Plan de la semana de cada jugador = su microciclo que cae en la semana. */
  cycles: Record<string, WeekCycle>;
  /** Plan por día de ese microciclo: {player_id: {fecha: día}}. */
  cycle_days: Record<string, Record<string, WeekCycleDay>>;
}

export interface WeekCycle {
  id: string; title: string; start_date: string; end_date: string; central_objective: string; phase: string;
}
export interface WeekCycleDay {
  label: string; load_level: string; objective: string; location: string; target_rpe: number | null;
}

/** El objetivo de la semana de la categoría. Texto vacío = borrar. */
export const saveWeekObjective = (body: { category_id: string; start: string; text: string }) =>
  api<{ objective: string }>("/kine/week/objective", {
    method: "PUT", body: JSON.stringify(body),
  });

type ItemBody = PrescriptionFields & { activity_id: string };

export const fetchWeek = (categoryId: string, start: string) =>
  api<KineWeekData>(`/kine/week?category_id=${categoryId}${start ? `&start=${start}` : ""}`);

export const createTasks = (body: {
  category_id: string; player_ids: string[]; dates: string[]; area_id: string; objective: string;
  protocol_id?: string | null; items: ItemBody[];
}) => api<{ created: number }>("/kine/tasks", { method: "POST", body: JSON.stringify(body) });

export const updateTask = (id: string, body: { objective: string; items: ItemBody[] }) =>
  api<KineTask>(`/kine/tasks/${id}`, { method: "PATCH", body: JSON.stringify(body) });

export const deleteTask = (id: string) => api<{ deleted: boolean }>(`/kine/tasks/${id}`, { method: "DELETE" });

export const copyWeek = (categoryId: string, fromStart: string, toStart: string) =>
  api<{ created: number; skipped: number }>("/kine/week/copy", {
    method: "POST", body: JSON.stringify({ category_id: categoryId, from_start: fromStart, to_start: toStart }),
  });

export function toItemBody(it: ProtocolItem): ItemBody {
  const { activity_id, sets, reps, duration_min, load, load_unit, rest_sec, instructions, load_text, block } = it;
  return { activity_id, sets, reps, duration_min, load, load_unit, rest_sec, instructions,
    load_text: load_text ?? "", block: block ?? "" };
}

// ── ejecución ───────────────────────────────────────────────────────────────

export interface ItemRecord {
  id: string;
  done_reps: number[] | null;
  done: boolean | null;
  done_load: number | null;
  done_duration_min: number | null;
  done_comment: string;
}

export const recordTask = (id: string, body: {
  action: "record" | "complete" | "not_done" | "reset"; items?: ItemRecord[]; reason?: string; comment?: string;
}) => api<KineTask>(`/kine/tasks/${id}/record`, { method: "POST", body: JSON.stringify(body) });

/** «Mi día». `mine` (por defecto): mis tareas y las sin responsable de mis
 *  áreas; false = todo lo de las áreas que marco. */
export const fetchDay = (categoryId: string, date: string, mine = true) =>
  api<{ date: string; mine: boolean; reasons: string[]; flags: Record<string, PlayerFlag>; tasks: (KineTask & { player_name: string })[] }>(
    `/kine/day?category_id=${categoryId}${date ? `&date=${date}` : ""}${mine ? "" : "&mine=false"}`);

/** Reps objetivo por serie ("8-10" → 8; "30″" → null = isométrico/tiempo). */
export function repsTarget(reps: string): number | null {
  if (/[″'"]/.test(reps)) return null;
  const m = reps.match(/^\s*(\d+)/);
  return m ? Number(m[1]) : null;
}

/** Alertas activas y estado médico de un jugador (backend `player_flags`). */
export interface PlayerFlag {
  alerts: number;
  severity: "critical" | "warning" | "info" | null;
  messages: string[];
  status?: string;
  status_label?: string;
  /** Lesiones abiertas (exams/injury_metrics). */
  injuries?: {
    title: string; stage: string; since: string | null; days: number | null;
    expected_return: string | null; severity: string | null; stale_days?: number | null;
  }[];
}

export interface DailyKinePlan {
  today: { date: string; tasks: (KineTask & { player_name: string })[] };
  yesterday: { date: string; tasks: (KineTask & { player_name: string })[] };
  players: { id: string; name: string }[];
  flags: Record<string, PlayerFlag>;
  editable_area_ids: string[];
}

export const fetchDailyKine = (categoryId: string, date: string) =>
  api<DailyKinePlan>(`/kine/daily?category_id=${categoryId}${date ? `&date=${date}` : ""}`);

export interface PlayerKinePlan {
  player: { id: string; name: string; category_id: string };
  this_week: { start: string; tasks: KineTask[] };
  weeks: {
    start: string;
    total: number;
    areas: { area: { id: string; name: string; color: string }; total: number; planned: number; done: number;
      partial: number; not_done: number; compliance: number | null }[];
  }[];
}

export const fetchPlayerKine = (playerId: string, weeks = 4) =>
  api<PlayerKinePlan>(`/kine/player/${playerId}?weeks=${weeks}`);

export interface ComplianceBucket {
  total: number; due: number; recorded: number; pending: number;
  done: number; partial: number; not_done: number;
  compliance: number | null; record_rate: number | null;
}

export interface KineCompliance {
  desde: string;
  hasta: string;
  total: ComplianceBucket;
  areas: ({ area: { id: string; name: string; color: string } } & ComplianceBucket)[];
  responsables: ({ name: string } & ComplianceBucket)[];
  players: ({ player_id: string; name: string; tasks: KineTask[] } & ComplianceBucket)[];
  weeks: ({ start: string } & ComplianceBucket)[];
  reasons: { reason: string; count: number }[];
  activities: { name: string; count: number }[];
}

export const fetchCompliance = (categoryId: string, p: { desde?: string; hasta?: string; area?: string }) => {
  const sp = new URLSearchParams({ category_id: categoryId });
  if (p.desde) sp.set("desde", p.desde);
  if (p.hasta) sp.set("hasta", p.hasta);
  if (p.area) sp.set("area", p.area);
  return api<KineCompliance>(`/kine/compliance?${sp}`);
};

// ── sesiones y microciclos por jugador ──────────────────────────────────────

export interface InjuryRef {
  episode_id: string; title: string; inicio: string; alta: string | null; stage: string; open: boolean;
}
export interface InjuryDay { episode_id: string; day: number; week: number }

export interface GpsDay {
  match: boolean; sessions: number;
  tot_dur?: number; tot_dist?: number; hsr?: number; sprint_dist?: number; acc_dec?: number;
  player_load?: number; max_vel?: number;
}

export type LoadLevel = "alta" | "media_alta" | "moderada" | "baja" | "recuperacion" | "evaluacion" | "descanso" | "";

export interface CycleDay {
  date: string; label: string; load_level: LoadLevel; load_label: string; objective: string;
  location: string; target_rpe: number | null;
}

export interface SessionStage extends KineTask { editable: boolean }

export interface KineSessionFull {
  id: string; date: string; player_id: string; objective: string; target_rpe: number | null;
  progression_criteria: string; post_response: string; created_by: string | null;
  stages: SessionStage[];
  player: { id: string; name: string; category_id: string };
  injuries: InjuryRef[]; injury_day: InjuryDay | null;
  cycle: { id: string; title: string; start_date: string; end_date: string; number_in_cycle: number;
    day: CycleDay | null } | null;
  gps: GpsDay | null;
  other_sessions_same_day: string[];
  can_edit: boolean;
}

export interface KineSessionSummary {
  id: string; date: string; player_id: string; objective: string; target_rpe: number | null;
  progression_criteria: string; post_response: string; created_by: string | null;
  stages: { id: string; label: string; color: string; status: TaskStatus; items: number }[];
  /** Solo en la bitácora: día de la lesión. */
  day?: number;
}

export interface StageBody { area_id: string; stage: string; objective: string; items: ItemBody[] }
export interface SessionBody {
  player_id: string; date: string; objective: string; target_rpe: number | null;
  progression_criteria: string; post_response: string; stages: StageBody[];
}

export const fetchSession = (id: string) => api<KineSessionFull>(`/kine/sessions/${id}`);
export const fetchPlayerSessions = (playerId: string, desde = "", hasta = "") => {
  const sp = new URLSearchParams();
  if (desde) sp.set("desde", desde);
  if (hasta) sp.set("hasta", hasta);
  return api<{ sessions: KineSessionSummary[]; can_edit: boolean }>(`/kine/player/${playerId}/sessions?${sp}`);
};
export const saveSession = (body: SessionBody, id?: string) =>
  api<KineSessionFull>(id ? `/kine/sessions/${id}` : "/kine/sessions", {
    method: id ? "PUT" : "POST", body: JSON.stringify(body),
  });
export const deleteSession = (id: string) => api<{ deleted: boolean }>(`/kine/sessions/${id}`, { method: "DELETE" });

export interface KineCycleSummary {
  id: string; player_id: string; title: string; start_date: string; end_date: string; length: number;
  central_objective: string; rpe_avg: number | null; active_days: number;
  /** Solo en la bitácora: día de la lesión en que empieza. */
  day_from?: number;
}

export interface KineCycleFull extends KineCycleSummary {
  player: { id: string; name: string; category_id: string };
  phase: string; rtp_status: string; responsible: string; availability: string;
  progression_criterion: string; next_projection: string;
  days: (CycleDay & { sessions: { id: string; objective: string; target_rpe: number | null; statuses: TaskStatus[] }[] })[];
  injuries: InjuryRef[]; injury_day: InjuryDay | null;
  gps: Record<string, GpsDay>;
  can_edit: boolean;
  created_by: string | null;
}

export interface CycleBody {
  player_id: string; start_date: string; end_date: string; title: string; phase: string; rtp_status: string;
  responsible: string; central_objective: string; availability: string; progression_criterion: string;
  next_projection: string;
  days: { date: string; label: string; load_level: string; objective: string; location: string; target_rpe: number | null }[];
}

export interface CyclesMeta {
  load_levels: { value: LoadLevel; label: string }[];
  days: { date: string; md: string; match: string | null }[];
  injuries: InjuryRef[]; injury_day: InjuryDay | null;
}

export const fetchCycle = (id: string) => api<KineCycleFull>(`/kine/cycles/${id}`);
export const fetchPlayerCycles = (playerId: string) =>
  api<{ cycles: KineCycleSummary[]; can_edit: boolean }>(`/kine/player/${playerId}/cycles`);
export const fetchCyclesMeta = (playerId: string, start: string, end: string) =>
  api<CyclesMeta>(`/kine/cycles/meta?player_id=${playerId}&start=${start}&end=${end}`);
export const saveCycle = (body: CycleBody, id?: string) =>
  api<KineCycleFull>(id ? `/kine/cycles/${id}` : "/kine/cycles", {
    method: id ? "PUT" : "POST", body: JSON.stringify(body),
  });
export const deleteCycle = (id: string) => api<{ deleted: boolean }>(`/kine/cycles/${id}`, { method: "DELETE" });

export const fetchEpisodeKine = (episodeId: string) =>
  api<{ from: string; to: string; cycles: KineCycleSummary[]; sessions: KineSessionSummary[];
    gps: Record<string, GpsDay> }>(`/kine/episode/${episodeId}/kine`);

/** Colores de carga del microciclo (los de la planilla del club). */
export const LOAD_COLORS: Record<string, string> = {
  alta: "#dc2626", media_alta: "#ea580c", moderada: "#1d4ed8", baja: "#0ea5e9",
  recuperacion: "#16a34a", evaluacion: "#7c3aed", descanso: "#94a3b8",
};

/** "02/11" */
export function ddmm(iso: string): string {
  return `${iso.slice(8, 10)}/${iso.slice(5, 7)}`;
}

export function addDaysIso(iso: string, n: number): string {
  const [y, m, d] = iso.split("-").map(Number);
  const dt = new Date(y, m - 1, d + n);
  return `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, "0")}-${String(dt.getDate()).padStart(2, "0")}`;
}

const DOW_LONG = ["Domingo", "Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado"];
export function dowLong(iso: string): string {
  const [y, m, d] = iso.split("-").map(Number);
  return DOW_LONG[new Date(y, m - 1, d).getDay()];
}

// ── vista del jugador en Planificación kinésica ─────────────────────────────

export interface PlayerWeek {
  player: { id: string; name: string; category_id: string; position: string };
  flags: PlayerFlag | null;
  start: string; end: string;
  days: {
    date: string; is_today: boolean; md: string; match: string | null;
    plan: (CycleDay & { cycle_id: string }) | null;
    sessions: { id: string; objective: string; target_rpe: number | null }[];
    tasks: KineTask[];
    compliance: ComplianceBucket | null;
    gps: GpsDay | null;
    injury_day: InjuryDay | null;
  }[];
  total: ComplianceBucket;
  trend: ({ start: string } & ComplianceBucket)[];
  cycles: KineCycleSummary[];
  injuries: InjuryRef[];
  /** Objetivo de la semana de su categoría (el suyo es su microciclo). */
  team_objective: string;
  can_edit: boolean;
}

export const fetchPlayerWeek = (playerId: string, start: string) =>
  api<PlayerWeek>(`/kine/player/${playerId}/week${start ? `?start=${start}` : ""}`);
