// Shared types matching backend Pydantic schemas (api/schemas.py).

export interface ApiUser {
  id: number;
  email: string;
  username: string;
  first_name: string;
  last_name: string;
  is_staff: boolean;
  is_superuser: boolean;
  /** Effective Django permission codenames (group + direct user perms).
   *  Superusers receive a single `"*"` sentinel — the frontend's
   *  `hasPermission` helper treats it as "match anything". */
  permissions: string[];
  /** True while the password is a temporary one (welcome email or a
   *  manager's reset): the app shows only the change screen until then. */
  must_change_password?: boolean;
}

export interface Membership {
  club: Club;
  all_categories: boolean;
  categories: Category[];
  all_departments: boolean;
  departments: Department[];
}

export interface MeResponse {
  user: ApiUser;
  membership: Membership | null;
}

export interface LoginResponse {
  access_token: string;
  expires_at: string;
  user: ApiUser;
  membership: Membership | null;
}

export interface Club {
  id: string;
  name: string;
  /** Signed URL to the club logo when uploaded, null otherwise.
   *  Source: `Club.logo` (ImageField) via storage backend. The URL
   *  expires (5 min on the dev MinIO config) so don't cache it
   *  across user-session lifetimes. */
  logo_url?: string | null;
  /** The club allows sending (pseudonymised) data to the AI provider.
   *  Off → assistants are hidden and nothing is sent (backend gate). */
  ai_enabled?: boolean;
  /** <subdomain>.s-lab.cl — club users are sent to their own host. */
  subdomain?: string | null;
}

/** A team report layout as the menu sees it (Dashboard → <dept> → <name>). */
export interface TeamLayoutRef {
  id: string;
  name: string;
  slug: string;
}

export interface Department {
  id: string;
  name: string;
  slug: string;
  club_id: string;
  /** Only from `/clubs/{id}/departments?with_team_layout_for=<category>`:
   *  this department's team layouts for that category, in menu order. */
  team_layouts?: TeamLayoutRef[];
}

export interface Category {
  id: string;
  /** Stored identity. Goes stale every January — don't show it to users. */
  name: string;
  /**
   * What to READ: "Serie 2014", or "Primer Equipo" for the senior team.
   * Vocabulary set by the club: the first team is an *Equipo*, everything else
   * is a *Serie* named by birth year.
   */
  label: string;
  /**
   * Which Sub the serie is THIS year — "Sub 12". Empty for the first team.
   * Render it small and muted next to `label`; a native <option> can't style
   * part of its text, so there it gets joined with a separator instead.
   */
  label_hint: string;
  club_id: string;
  departments: Department[];
}

export interface Position {
  id: string;
  name: string;
  abbreviation: string;
  role: string;
  sort_order: number;
  club_id: string;
}

// ---------- User management (Administración → Usuarios) ----------

export interface AdminUserScopeRef {
  id: string;
  name: string;
}

/** A staff user as returned by the Usuarios admin module (`GET /users`). */
export interface AdminUser {
  id: number;
  email: string;
  first_name: string;
  last_name: string;
  is_active: boolean;
  is_superuser: boolean;
  last_login: string | null;
  /** Managed role group name: "Editor" | "Solo Lectura" | "Administrador" | "". */
  role: string;
  club: Club | null;
  all_categories: boolean;
  categories: AdminUserScopeRef[];
  all_departments: boolean;
  departments: AdminUserScopeRef[];
}

export interface AdminUserCreateIn {
  first_name: string;
  last_name: string;
  email: string;
  role: string;
  all_categories?: boolean;
  category_ids?: string[];
  all_departments?: boolean;
  department_ids?: string[];
  is_active?: boolean;
  /** Superuser-only; ignored for club-scoped managers. */
  club_id?: string | null;
}

export interface AdminUserUpdateIn {
  first_name?: string;
  last_name?: string;
  email?: string;
  role?: string;
  all_categories?: boolean;
  category_ids?: string[];
  all_departments?: boolean;
  department_ids?: string[];
  is_active?: boolean;
}

/** `POST /users` response — AdminUser plus the one-time temp password. */
export interface AdminUserCreateResult extends AdminUser {
  temp_password: string;
}

export interface UsersMeta {
  clubs: Club[];
  assignable_roles: string[];
}

export type Sex = "" | "M" | "F";

export type PlayerStatus = "available" | "injured" | "recovery" | "reintegration";

export interface Episode {
  id: string;
  player_id: string;
  template_id: string;
  template_slug: string;
  template_name: string;
  status: "open" | "closed";
  stage: string;
  /** Human label for `stage`, from the template's option_labels (§3.1). */
  stage_label: string;
  title: string;
  started_at: string;
  ended_at: string | null;
  /** "Disponible para ser citado" — independent of closure (§3.1). */
  available_at: string | null;
  metadata: Record<string, unknown>;
  result_count: number;
  latest_result_data: Record<string, unknown>;
  /** Lesiones: cifras calculadas desde las fechas (backend exams/injury_metrics). */
  metrics?: InjuryMetrics | null;
}

export interface InjuryMetrics {
  inicio: string;
  rtt: string | null;
  rtp: string | null;
  alta: string | null;
  dias_rtt: number | null;
  dias_rtp: number | null;
  dias_alta: number | null;
  dias_perdidos: number;
  partidos_perdidos: number;
  /** Bandas de Fuller; provisoria mientras `en_curso`. */
  severidad: string | null;
  en_curso: boolean;
  /** Sólo lesiones abiertas: días sin actualizar si superan el umbral. */
  stale_days?: number | null;
  last_update?: string | null;
}

export type ContractType = "permanent" | "loan_in" | "loan_out" | "youth";

export interface Contract {
  id: string;
  player_id: string;
  contract_type: ContractType;
  start_date: string;
  end_date: string;
  signing_date: string | null;
  ownership_percentage: number;
  total_gross_amount: number | null;
  salary_currency: string;
  fixed_bonus: string;
  variable_bonus: string;
  salary_increase: string;
  purchase_option: string;
  release_clause: string;
  renewal_option: string;
  agent_name: string;
  notes: string;
  season_label: string;
  /** When false, the API redacted salary fields for the current viewer. */
  salary_visible: boolean;
}

export interface ContractCreateIn {
  player_id: string;
  contract_type?: ContractType;
  start_date: string;
  end_date: string;
  signing_date?: string | null;
  ownership_percentage?: number;
  total_gross_amount?: number | null;
  salary_currency?: string;
  fixed_bonus?: string;
  variable_bonus?: string;
  salary_increase?: string;
  purchase_option?: string;
  release_clause?: string;
  renewal_option?: string;
  agent_name?: string;
  notes?: string;
}

export interface PlayerSummary {
  id: string;
  first_name: string;
  last_name: string;
  date_of_birth: string | null;
  sex: Sex;
  nationality: string;
  is_active: boolean;
  status: PlayerStatus;
  category_id: string;
  position: Position | null;
  current_weight_kg: number | null;
  current_height_cm: number | null;
}

/** Create payload for `POST /api/players`. */
export interface PlayerCreateIn {
  first_name: string;
  last_name: string;
  date_of_birth?: string | null;
  sex?: Sex;
  nationality?: string;
  is_active?: boolean;
  category_id: string;
  position_id?: string | null;
  current_weight_kg?: number | null;
  current_height_cm?: number | null;
}

/** Partial update for `PATCH /api/players/{id}`. */
export interface PlayerPatchIn {
  first_name?: string;
  last_name?: string;
  date_of_birth?: string | null;
  sex?: Sex;
  nationality?: string;
  is_active?: boolean;
  category_id?: string;
  position_id?: string | null;
  current_weight_kg?: number | null;
  current_height_cm?: number | null;
}

export interface PlayerDetail {
  id: string;
  first_name: string;
  last_name: string;
  date_of_birth: string | null;
  sex: Sex;
  nationality: string;
  is_active: boolean;
  status: PlayerStatus;
  club: Club;
  category: Category;
  position: Position | null;
  current_contract: Contract | null;
  current_weight_kg: number | null;
  current_height_cm: number | null;
  age: number | null;
  open_episode_count: number;
  photo_url: string | null;
}

export type ExamFieldType =
  | "number"
  | "text"
  | "categorical"
  | "calculated"
  | "boolean"
  | "date"
  | "file"
  | "bodymap";

export interface ExamField {
  key: string;
  label: string;
  type: ExamFieldType;
  unit?: string;
  group?: string;
  options?: string[];
  /** Optional display labels for categorical options. The dropdown shows
   *  the label; the canonical option string is what's stored. Useful to
   *  keep storage in a stable vocabulary (e.g. English keys for episode
   *  stages) while showing localized strings to the doctor. */
  option_labels?: Record<string, string>;
  /** Categorical only: pick SEVERAL options; the value is a list of them
   *  (e.g. every supplement a player takes). */
  multiple?: boolean;
  /** Optional region map for the body_map_heatmap widget. Maps each option
   *  string to a body region name (e.g. {"Muslo der.": "right_thigh"}). */
  option_regions?: Record<string, string>;
  /** Se guarda en la plantilla pero NO se pide en el formulario: lo calcula
   *  el sistema (p. ej. días perdidos y severidad de una lesión). */
  form_hidden?: boolean;
  /** Categorical: riesgo WADA por opción (PERMITIDO / CONDICIONAL / PROHIBIDO). */
  option_risk?: Record<string, string>;
  /** Optional grouping for long categorical option lists. Maps each option
   *  string to its group label (e.g. {"paracetamol": "Analgésicos"}). When
   *  set, the form renders a two-step cascade: pick group → pick option.
   *  The saved value is still just the option string; the group is a UI
   *  affordance only. Options without a group entry land in "Sin categoría". */
  option_groups?: Record<string, string>;
  formula?: string;
  chart_type?: string;
  /** For `bodymap` fields: which anatomical diagram to render, keyed into the
   *  frontend diagram registry (`lib/bodyDiagrams.ts`), e.g. "foot" | "body".
   *  The value stored is `{zones: string[], pins: {view,x,y}[]}`. */
  diagram?: string;
  required?: boolean;
  /** When true on a `text` field, renders a textarea instead of a single-line input. */
  multiline?: boolean;
  /** Optional row count hint for multiline text fields. */
  rows?: number;
  /** Hint text shown inside empty inputs. */
  placeholder?: string;
  /** Clinical reference bands for numeric/calculated fields. Drives the
   *  form hint shown below the input (compact static + dynamic active
   *  band as the user types) and widget cell-border coloring downstream. */
  reference_ranges?: ReferenceBand[];
  /** Coloring opinion for variation deltas on widgets. */
  direction_of_good?: "up" | "down" | "neutral";
  /** Hard lower / upper bound for `number` inputs. When set:
   *  - rendered as the input's `min` / `max` HTML attributes
   *  - validated at submit time (rejects out-of-range with a message). */
  min?: number;
  max?: number;
}

export interface ExamConfigSchema {
  fields: ExamField[];
}

export type ExamInputMode =
  | "single"
  | "team_table"
  | "quick_list"
  | "bulk_ingest"
  | "multi"
  | "board";

/** Modo tablero (`input_config.board`): jugadores en filas con sus registros
 *  vigentes como fichas. Ver backend `api/board.py`. */
export interface ExamBoardConfig {
  title_field?: string;
  detail_fields?: string[];
  /** Campo categórico con `option_risk` (WADA) para el punto de color. */
  risk_field?: string;
  start_field?: string;
  end_field?: string;
  open_ended_days?: number;
}

export interface ExamInputModifiers {
  prefill_from_last?: boolean;
  /** When true, the single-mode form shows a "Fecha del examen" date input
   *  (defaulting to today) whose value becomes the result's `recorded_at`.
   *  For exams routinely recorded after the fact — anthropometry, lab panels.
   *  Off by default: everything else keeps `recorded_at` = save time. */
  allow_custom_date?: boolean;
}

export interface ExamTeamTableConfig {
  /** Field keys asked once at the top of the form (e.g. fecha). */
  shared_fields?: string[];
  /** Field keys rendered as one column per — defaults to all non-shared,
   *  non-calculated fields in declared order when omitted. */
  row_fields?: string[];
  /** When true, inactive players are included in the roster. Default false. */
  include_inactive?: boolean;
}

export interface ExamInputConfig {
  input_modes: ExamInputMode[];
  default_input_mode?: ExamInputMode;
  modifiers?: ExamInputModifiers;
  /** Optional column-mapping config used by bulk_ingest mode. */
  column_mapping?: Record<string, unknown>;
  /** Opciones del modo bulk_ingest. `help` es la bajada del formulario: cada
   *  plantilla describe SU archivo, porque el texto genérico decía "exportado
   *  por el sistema GPS" y se mostraba igual en plantillas que no tienen nada
   *  que ver con GPS. */
  bulk_ingest?: { help?: string };
  /** Optional team-table config: which fields are shared (asked once)
   *  vs per-row (one column per). */
  team_table?: ExamTeamTableConfig;
  board?: ExamBoardConfig;
  /** When true, the single-mode form shows a match picker so the result
   *  can be linked to a calendar event (and recorded_at derived from it). */
  allow_event_link?: boolean;
}

export interface EpisodeConfig {
  stage_field: string;
  open_stages: string[];
  closed_stage: string;
  title_template?: string;
}

export interface ExamTemplate {
  id: string;
  name: string;
  /** Stable identifier used in formula references like `[<slug>.<field_key>]`. */
  slug: string;
  department: Department;
  version: number;
  config_schema: ExamConfigSchema;
  input_config?: ExamInputConfig;
  /** When true, data-entry forms (single + bulk + team) show a match selector
   *  whose pick overrides recorded_at and is FK-stored on every result. */
  link_to_match: boolean;
  /** When true, results form linked Episodes (e.g. injuries). The registrar
   *  prompts the user to pick a new or existing episode. */
  is_episodic?: boolean;
  episode_config?: EpisodeConfig;
  /** When true, the registrar shows an inline panel with the player's open
   *  injuries plus a "+ Registrar lesión" button (opens the Lesiones form
   *  in a modal). For non-episodic exam templates that benefit from injury
   *  context (daily notes, GPS uploads, etc.). */
  show_injuries?: boolean;
}

export interface ExamResultEventBrief {
  id: string;
  event_type: EventType;
  title: string;
  starts_at: string;
  metadata: Record<string, unknown>;
}

export interface ExamResult {
  id: string;
  player_id: string;
  template_id: string;
  recorded_at: string;
  result_data: Record<string, unknown>;
  /** Audit-of-record: every external value (player.X / <slug>.Y) the formula
   *  engine resolved at calculation time. Empty when no namespace refs were used. */
  inputs_snapshot?: Record<string, unknown>;
  event?: ExamResultEventBrief | null;
}

// ---------- Team-table batch submission ----------

export interface TeamResultRowIn {
  player_id: string;
  result_data: Record<string, unknown>;
}

export interface TeamResultsIn {
  template_id: string;
  category_id: string;
  recorded_at: string;
  /** When set, every saved row is linked to this event and `recorded_at`
   *  is overridden server-side to the event's `starts_at`. */
  event_id?: string;
  shared_data: Record<string, unknown>;
  rows: TeamResultRowIn[];
}

export interface TeamResultsOut {
  created: number;
  /** Number of pre-existing results that were overwritten in-place.
   *  Always 0 when the submission has no `event_id` (we only upsert
   *  match-scoped templates today). */
  updated?: number;
  skipped: number;
  results: ExamResult[];
}

// ---------- Goals & Alerts ----------

export type GoalOperator = "<=" | "<" | "==" | ">=" | ">";
export type GoalStatus = "active" | "met" | "missed" | "cancelled";

export interface GoalProgress {
  /** Whether `current_value` already satisfies `operator target_value`.
   *  Null when no reading exists. */
  achieved: boolean | null;
  /** Signed delta `current_value - target_value`. */
  distance: number | null;
  /** Same delta as a % of `target_value`. Null when target is 0. */
  distance_pct: number | null;
}

export interface Goal {
  id: string;
  player_id: string;
  /** §7.3 — false for a free (title-only) goal, closed manually. */
  is_metric_goal: boolean;
  title: string;
  template_id: string | null;
  template_name: string;
  field_key: string;
  field_label: string;
  field_unit: string;
  operator: GoalOperator | "";
  target_value: number | null;
  due_date: string; // YYYY-MM-DD
  notes: string;
  status: GoalStatus;
  /** Value the scheduled evaluator stored at the last run — may be stale.
   *  Use `current_value` for live displays. */
  last_value: number | null;
  evaluated_at: string | null;
  /** Days before due_date to start firing pre-deadline warnings. null/0 disables. */
  warn_days_before: number | null;
  created_at: string;
  /** Live current value (latest reading on this player+template family+field).
   *  Computed at every list/get; distinct from `last_value`. */
  current_value: number | null;
  current_recorded_at: string | null;
  progress: GoalProgress;
}

/** Per-player goal_card widget payload. */
export interface GoalCardPayload {
  chart_type: "goal_card";
  title: string;
  cards: {
    id: string;
    template_name: string;
    field_key: string;
    field_label: string;
    field_unit: string;
    operator: GoalOperator;
    target_value: number;
    due_date: string;
    days_to_due: number;
    current_value: number | null;
    current_recorded_at: string | null;
    progress: GoalProgress;
    notes: string;
  }[];
  empty?: boolean;
}

export interface GoalCreateIn {
  player_id: string;
  due_date: string;
  // Free goal (§7.3): just `title`. Metric goal: the rest.
  title?: string;
  template_id?: string;
  field_key?: string;
  operator?: GoalOperator;
  target_value?: number;
  notes?: string;
  warn_days_before?: number | null;
}

// ---------- Attachments ----------

export type AttachmentSourceType =
  | "contract"
  | "exam_field"
  | "exam_result"
  | "event"
  | "episode_note";

export interface Attachment {
  id: string;
  source_type: AttachmentSourceType;
  source_id: string;
  field_key: string;
  filename: string;
  mime_type: string;
  size_bytes: number;
  label: string;
  uploaded_at: string;
}

// ---------- Injury progression log ("bitácora") ----------

export interface EpisodeNoteAttachment {
  id: string;
  filename: string;
  mime_type: string;
  size_bytes: number;
  /** Short-lived S3 URL for inline rendering; null for non-renderable types. */
  signed_url: string | null;
}

export interface EpisodeNoteMetrics {
  /** EVA pain scale, 0–10. */
  eva?: number;
  [key: string]: number | undefined;
}

export interface EpisodeNote {
  id: string;
  episode_id: string;
  /** Clinical date of the entry (YYYY-MM-DD). */
  entry_date: string;
  title: string;
  note: string;
  /** Structured registers captured with the entry (e.g. EVA pain). */
  metrics: EpisodeNoteMetrics;
  created_by_name: string;
  created_at: string;
  updated_at: string;
  attachments: EpisodeNoteAttachment[];
}

export type AlertSeverity = "info" | "warning" | "critical";
export type AlertStatus = "active" | "dismissed" | "resolved";
export type AlertSource = "goal" | "goal_warning" | "threshold";

export interface Alert {
  id: string;
  player_id: string;
  source_type: AlertSource;
  source_id: string;
  severity: AlertSeverity;
  status: AlertStatus;
  message: string;
  fired_at: string;
  /** Most-recent trigger time. Equal to fired_at on first fire; refreshes on re-trigger. */
  last_fired_at: string | null;
  /** recorded_at of the reading that fired it — the structured "dato del …" date. */
  source_recorded_at: string | null;
  /** How many times the source rule has triggered since this alert was raised. */
  trigger_count: number;
  dismissed_at: string | null;
}

/** AlertOut + embedded player summary, returned by GET /api/alerts. */
export interface AlertWithPlayer extends Alert {
  player_first_name: string;
  player_last_name: string;
  player_category_label: string;
}

// ---------- Bulk ingest preview/commit response ----------

export interface BulkMatchedPlayer {
  player_id: string;
  player_name: string;
  session_label: string | null;
  contributing_rows: number;
  result_data: Record<string, unknown>;
}

export interface BulkUnmatched {
  raw_player: string;
  rows: number;
  issues: string[];
}

export interface BulkIngestResponse {
  matched: BulkMatchedPlayer[];
  unmatched: BulkUnmatched[];
  total_rows: number;
  matched_players: number;
  created_results: number;
  dry_run: boolean;
}

// ---------- Events ----------

export type EventType =
  | "match"
  | "training"
  | "medical_checkup"
  | "physical_test"
  | "team_speech"
  | "nutrition"
  | "other";

export type EventScope = "individual" | "category" | "custom";

export interface EventParticipant {
  id: string;
  first_name: string;
  last_name: string;
}

export interface CalendarEvent {
  id: string;
  club: Club;
  department: Department;
  event_type: EventType;
  title: string;
  description: string;
  starts_at: string;
  ends_at: string | null;
  location: string;
  scope: EventScope;
  category: Category | null;
  participants: EventParticipant[];
  metadata: Record<string, unknown>;
  /** Number of ExamResult rows linked to this event (e.g. GPS uploads). */
  result_count: number;
  created_at: string;
  updated_at: string;
}

// ---------- Configurable dashboards ----------

/** Resolved chart-ready payload returned by the backend. Shape varies by chart_type. */
/** One row in an activity-log timeline. Each `fields` entry is a raw
 *  key/value pair from the result so the frontend can render arbitrary
 *  schemas without compile-time knowledge of which fields exist. */
export interface ActivityLogField {
  key: string;
  label: string;
  unit: string;
  value: string | number | boolean | null;
}

export interface ActivityLogEntry {
  id: string;
  recorded_at: string;
  template_name: string;
  fields: ActivityLogField[];
}

export interface ActivityLogPayload {
  chart_type: "activity_log";
  title: string;
  entries: ActivityLogEntry[];
  limit: number;
  empty?: boolean;
  error?: string;
}

/** Radar: latest training session's GPS variables as % of chronic match load. */
export interface TrainingRadarAxis {
  key: string;
  label: string;
  unit: string | null;
  training_value: number;
  reference_value: number;
  pct: number;
}
export interface TrainingRadarSession {
  session_date: string;
  /** Session label from the GPS record (e.g. "Sesión 26-06-26"); may be empty. */
  label: string;
  axes: TrainingRadarAxis[];
  /** "ventana_28d" (standard) or "ultimo_partido_completo" (fallback when no
   *  ≥75-min match sits in the 28 days before the session). */
  reference_kind?: "ventana_28d" | "ultimo_partido_completo";
  reference_date?: string;
}

export interface TrainingRadarPayload {
  chart_type: "training_radar";
  /** Mirrors sessions[0] (the newest) for pre-selector payload consumers. */
  axes: TrainingRadarAxis[];
  reference_pct: number;
  session_date?: string;
  reference_kind?: "ventana_28d" | "ultimo_partido_completo";
  reference_date?: string;
  /** Recent sessions, newest first — the widget's selector options. */
  sessions?: TrainingRadarSession[];
  empty?: boolean;
}

export type WidgetData =
  | ComparisonTablePayload
  | LineWithSelectorPayload
  | TrainingRadarPayload
  | DonutPerResultPayload
  | GroupedBarPayload
  | MultiLinePayload
  | DualAxisBarLinePayload
  | KpiCardPayload
  | SessionLogPayload
  | CrossExamLinePayload
  | BodyMapHeatmapPayload
  | GoalCardPayload
  | PlayerAlertsPayload
  | ActivityLogPayload
  | UnsupportedPayload
  | EmptyPayload;

/* ── Comparador de jugadores entre divisiones ──────────────────────────── */

export interface ComparisonMetric {
  /** `<slug de plantilla>:<campo>` — la clave que indexa `values` y `series`. */
  key: string;
  field_key: string;
  template: string;
  template_label: string;
  label: string;
  unit: string;
  direction_of_good: "up" | "down" | "neutral";
}

export interface ComparisonPoint {
  recorded_at: string;
  value: number;
}

export interface ComparisonPlayer {
  id: string;
  name: string;
  category: string | null;
  position: string | null;
  /** Línea normalizada: Arquero / Defensa / Mediocampo / Ataque. */
  line: string | null;
  /** Hoy `null` para los 445 del formativo — la tarjeta necesita fallback. */
  photo_url: string | null;
  /** Habilita el eje "misma edad" del gráfico de evolución. */
  date_of_birth: string | null;
  values: Record<string, ComparisonPoint | null>;
  series: Record<string, ComparisonPoint[]>;
  /** Las bandas de la categoría DE ESTE JUGADOR. Dos jugadores de divisiones
   *  distintas traen escalas distintas para la misma métrica — ese es el punto
   *  de las bandas por categoría. */
  bands: Record<string, ReferenceBand[]>;
  /** Nombre de la banda en la que cae su último valor, ya resuelto contra las
   *  bandas de arriba. `null` si no hay dato o la métrica no tiene bandas. */
  band_labels: Record<string, string | null>;
}

export interface ComparisonBenchmarkLine {
  /** Profesionales en la línea. NO es la n de la media — ver abajo. */
  line_size: number;
  metrics: Record<string, { mean: number | null; n: number }>;
}

export type ComparisonSection = "cards" | "radar" | "table";

/** Percentil del jugador DENTRO de su categoría, ya corregido por dirección:
 *  más alto es siempre mejor, también en métricas donde el valor crudo mejor
 *  es el más bajo. `pct` es null con menos de 3 compañeros con el dato. */
export interface ComparisonPercentile {
  pct: number | null;
  n: number;
  value: number | null;
}

export interface PlayerComparisonPayload {
  metrics: ComparisonMetric[];
  players: ComparisonPlayer[];
  /** Por línea. `n` por métrica puede ser mucho menor que `line_size`: diez
   *  profesionales en Defensa, quizá sólo tres con CMJ. */
  benchmark: Record<string, ComparisonBenchmarkLine>;
  /** `player_id` → `metric_key` → percentil. Sólo con `?percentiles=true`. */
  percentiles?: Record<string, Record<string, ComparisonPercentile>>;
}

/** Clinical reference band: a labeled numeric range with optional color.
 *  Either `min` or `max` (or both) is present — bands are disjoint and
 *  ordered low→high. Server-side validation lives in `TemplateField._validate_reference_ranges`. */
export interface ReferenceBand {
  label: string;
  min?: number;
  max?: number;
  color?: string;
}

export interface FieldMeta {
  key: string;
  label: string;
  unit: string;
  group: string;
  type: string;
  /** When present, drives form hint + cell-border coloring on widgets. */
  reference_ranges?: ReferenceBand[];
  direction_of_good?: "up" | "down" | "neutral";
}

export interface ComparisonTablePayload {
  chart_type: "comparison_table";
  columns: { result_id: string; recorded_at: string }[];
  rows: (FieldMeta & {
    values: (number | string | boolean | null)[];
    deltas: (number | null)[];
  })[];
}

export interface LineWithSelectorOption extends FieldMeta {
  field_key?: string;
  template_id?: string;
  template_label?: string;
}

/** A horizontal reference line on a line chart (acute/chronic match load, or
 *  team / same-position averages). `short` is a compact axis label. */
export interface ChartReferenceLine {
  kind: "acute" | "chronic" | "team" | "position";
  label: string;
  short?: string;
  value: number;
}
export interface LineWithSelectorPayload {
  chart_type: "line_with_selector";
  available_fields: LineWithSelectorOption[];
  series: Record<string, { recorded_at: string; value: number | null }[]>;
  /** Per-field reference lines, keyed by the same composite field key as `series`. */
  reference_lines?: Record<string, ChartReferenceLine[]>;
  /** §4 opt-in mean±SD envelope per field (the player's own "normal range"),
   *  keyed by the composite field key. Present only when `sd_band` is set. */
  bands?: Record<string, { mean: number; sd: number; lower: number; upper: number }>;
  /** Match events linked to plotted results, keyed by match date (YYYY-MM-DD). */
  matches?: Record<string, CrossExamMatchInfo>;
}

/** On-demand same-position peer series for one widget field
 *  (`GET /players/{id}/widgets/{id}/position-comparison?key=`). */
export interface PositionComparison {
  position: string | null;
  /** One entry per ACTIVE same-position teammate with data (viewed player excluded). */
  players: {
    player_id: string;
    name: string;
    points: { recorded_at: string; value: number | null }[];
  }[];
  /** Per-day position average (viewed player included), only days with n ≥ 2. */
  mean: { day: string; value: number; n: number }[];
}

export interface DonutSlice {
  key: string;
  label: string;
  value: number;
  color: string | null;
  percentage: number;
}

export interface DonutPerResultPayload {
  chart_type: "donut_per_result";
  donuts: {
    result_id: string;
    recorded_at: string;
    slices: DonutSlice[];
    total: number;
  }[];
}

export interface GroupedBarPayload {
  chart_type: "grouped_bar";
  groups: {
    result_id: string;
    recorded_at: string;
    bars: { key: string; label: string; value: number | null }[];
  }[];
  fields: (FieldMeta & { color: string | null })[];
}

export interface MultiLinePayload {
  chart_type: "multi_line";
  series: {
    key: string;
    label: string;
    unit: string;
    color: string | null;
    /** Bandas del campo, ya resueltas por categoría. Sólo se dibujan cuando
     *  el gráfico quedó con UNA serie — ver `ReferenceBands`. */
    reference_ranges?: ReferenceBand[];
    points: { recorded_at: string; value: number | null }[];
  }[];
}

/** Bitácora: una fila por sesión. Distinto de `ComparisonTablePayload`, que
 *  está transpuesto (filas = métricas). */
export interface SessionLogPayload {
  chart_type: "session_log" | "team_session_log";
  columns: FieldMeta[];
  rows: {
    result_id: string;
    recorded_at: string;
    md_label: string | null;
    /** Microciclo del club (MICRO), cuando la fila lo trae. */
    micro?: number | null;
    /** OBSERVACIÓN: el rival, o el tipo de sesión. */
    note?: string;
    /** Sólo en la versión de equipo: quién, en qué puesto y en qué equipo. */
    player_id?: string;
    player?: string;
    position?: string;
    team?: string;
    values: Record<string, number | null>;
  }[];
  /** Equipo: filas en el período (la tabla muestra hasta `limit`). */
  total?: number;
  empty?: boolean;
  error?: string;
}

/** Número grande + sparkline. `agg` viaja para que la tarjeta pueda decir QUÉ
 *  está mostrando: suma, promedio, máximo o último. */
export interface KpiCardPayload {
  chart_type: "kpi_card" | "team_kpi_card";
  field: FieldMeta | null;
  agg: string;
  /** Equipo: cómo leer el número ("Promedio por sesión"). */
  agg_label?: string;
  value: number | null;
  /** Equipo, `agg: "last"` sobre un campo de texto: el último rival. */
  text?: string | null;
  /** Equipo, `agg: "max"`: de quién es el máximo. */
  subject?: string | null;
  /** Qué cuenta `n`: "sesión" o "registro". */
  n_label?: string;
  sparkline: { recorded_at: string; value: number }[];
  n: number;
  last_recorded_at?: string | null;
  empty?: boolean;
  error?: string;
}

/** Barras + línea con eje secundario. Una sesión por punto. */
export interface DualAxisBarLinePayload {
  chart_type: "dual_axis_bar_line" | "team_dual_axis_bar_line";
  bars: FieldMeta | null;
  line: FieldMeta | null;
  points: {
    recorded_at: string;
    /** Semana ISO ("2026-W38"), calculada en el backend para que pantalla y
     *  PDF agrupen igual. */
    week: string;
    /** Día de microciclo. `null` a más de una semana de cualquier partido. */
    md_label: string | null;
    /** Microciclo del club (MICRO): agrupa el eje. Sin él, la semana. */
    micro?: number | null;
    bars: number | null;
    line: number | null;
    /** Equipo: jugadores en la sesión (cada punto es su media). */
    n?: number;
  }[];
  empty?: boolean;
  error?: string;
}

export interface CrossExamMatchInfo {
  opponent: string | null;
  home: boolean | null;
  title: string;
}

export interface CrossExamLinePayload {
  chart_type: "cross_exam_line";
  series: {
    label: string;
    color: string | null;
    unit: string;
    template: string;
    field_key: string;
    /** Display-only shift applied server-side to `recorded_at` (e.g. -2
     *  plots CK on the date of the match that caused it). */
    date_shift_days?: number;
    points: {
      recorded_at: string;
      /** Real sample date, present only when the series is date-shifted. */
      actual_recorded_at?: string;
      value: number | null;
    }[];
  }[];
  /** Match events linked to plotted results, keyed by match date (YYYY-MM-DD). */
  matches?: Record<string, CrossExamMatchInfo>;
}

export interface BodyMapStageInfo {
  value: string;
  label: string;
  kind: "open" | "closed";
}

export interface BodyMapHeatmapPayload {
  chart_type: "body_map_heatmap";
  field: FieldMeta;
  /** Region → count map (only regions with non-zero counts are present).
   *  Always reflects ALL stages combined; client-side filter recomputes
   *  from `counts_by_stage` when a stage is selected. */
  counts: Record<string, number>;
  /** When the source template is episodic with a stage_field, this map
   *  pre-buckets counts by the stage value (e.g. injured / recovery). */
  counts_by_stage: Record<string, Record<string, number>>;
  /** Ordered stage list for the chip selector (worst → best, then closed). */
  stages: BodyMapStageInfo[];
  /** Stage field key (empty string when the template isn't episodic). */
  stage_field_key: string;
  max_count: number;
  /** Per-region detail with the contributing options + their labels. Used
   *  for tooltips so the doctor sees "Muslo der. — 3" not "right_thigh — 3". */
  items: {
    region: string;
    count: number;
    options: { value: string; label: string; count: number }[];
  }[];
  total_results: number;
}

export interface UnsupportedPayload {
  chart_type: string;
  unsupported: true;
  reason?: string;
}

export interface EmptyPayload {
  chart_type: string;
  empty: true;
  title?: string;
}

export interface DashboardWidget {
  id: string;
  chart_type: string;
  title: string;
  description: string;
  column_span: number;
  chart_height: number | null;
  sort_order: number;
  display_config: Record<string, unknown>;
  data: WidgetData;
}

export interface DashboardSection {
  id: string;
  title: string;
  is_collapsible: boolean;
  default_collapsed: boolean;
  sort_order: number;
  widgets: DashboardWidget[];
}

/** Los chips "tipo de día" (MD-4, MD…): activos cuando algún widget del
 *  layout los sigue; `options` son los días que hay en los datos. */
export interface MdFilterConfig {
  enabled: boolean;
  options: string[];
  selected: string[];
}

export interface DepartmentLayoutResponse {
  layout: {
    id: string;
    department: Department;
    category_id: string;
    name: string;
    sections: DashboardSection[];
    md_filter?: MdFilterConfig | null;
  } | null;
}

// ---------- Team reports ----------

/** Per-player horizontal bar groups, one bar per recent reading.
 *
 *  `fields` lists every metric the admin configured on the data source —
 *  the widget renders a dropdown to switch between them client-side (no
 *  refetch). `default_field_key` is the one shown on first load. Each row's
 *  `values` is keyed by field_key so the dropdown change is a pure
 *  client-side selector.
 */
/** A position bucket emitted when `grouping === "position"`. */
export interface TeamPositionGroup {
  id: string;
  /** Short label (typically the position abbreviation: POR / DF / MC / DEL). */
  label: string;
  /** Full position name for tooltips. */
  name: string;
  color: string;
}

export interface TeamHorizontalComparisonPayload {
  chart_type: "team_horizontal_comparison";
  title: string;
  /** "none" (default — one row per player) or "position" (rows = positions,
   *  bars = monthly means across players in that position). */
  grouping?: "none" | "position";
  /** Render mode:
   *  - "by_reading" (default): dropdown picks which field, bars within a
   *    row represent recent readings of that field (most-recent → oldest).
   *  - "multi_field": no dropdown; each row shows one bar per field_key
   *    side by side, each field gets its own color. Each value is the
   *    latest reading in the data window. */
  mode?: "by_reading" | "multi_field";
  fields: { key: string; label: string; unit: string }[];
  default_field_key: string;
  limit_per_player: number;
  /** Present only when `grouping === "position"`. */
  groups?: TeamPositionGroup[];
  /** Shape depends on `grouping`:
   *   - "none":     one row per player (with `player_id`, `player_name`).
   *   - "position": one row per position (with `group_id`, `group_label`,
   *                 `group_name`, `color`). */
  rows: (
    | {
        player_id: string;
        player_name: string;
        values: Record<string, { value: number; label: string; iso: string }[]>;
      }
    | {
        group_id: string;
        group_label: string;
        group_name: string;
        color: string;
        values: Record<string, { value: number; label: string; iso: string }[]>;
      }
  )[];
  empty?: boolean;
  error?: string;
}

/** Roster × metrics matrix — rows = players, columns = field keys.
 *
 *  Each cell is the player's *latest* numeric value for that field; cells
 *  for fields the player has no readings on are absent from the dict (the
 *  frontend renders them as "—"). `ranges` carry the team-wide min/max per
 *  field for `vs_team_range` cell coloring.
 */
export interface TeamRosterMatrixPayload {
  chart_type: "team_roster_matrix";
  title: string;
  /** player_ids in `rows` that are called up from another category
   *  (secondary). The frontend badges them; empty when the report is
   *  filtered to home players only. Present on every team widget payload. */
  call_up_player_ids?: string[];
  columns: {
    key: string;
    label: string;
    unit: string;
    /** Drives delta coloring (green/red). When omitted or "neutral"
     *  the frontend keeps the existing blue/orange neutral palette. */
    direction_of_good?: "up" | "down" | "neutral";
    /** Reference bands for cell border coloring. Empty / undefined = no
     *  band-based treatment, cell renders with its current background. */
    reference_ranges?: ReferenceBand[];
  }[];
  ranges: Record<string, { min: number; max: number }>;
  rows: {
    player_id: string;
    player_name: string;
    cells: Record<
      string,
      {
        value: number;
        iso: string;
        /** Set when `variation != "off"` AND a prior numeric reading exists. */
        previous_value?: number;
        previous_iso?: string;
      }
    >;
  }[];
  coloring: "none" | "vs_team_range";
  /** Cell delta vs prior numeric reading on the same field.
   *  - `off`     — hide
   *  - `absolute` — `▲ +1.6`
   *  - `percent`  — `▼ -2.0%`
   */
  variation: "off" | "absolute" | "percent";
  empty?: boolean;
  error?: string;
}

/** Squad availability snapshot. `available_count / total` is the headline.
 *  `stages[0]` is always the `available` bucket (synthetic — players with no
 *  open episode); the remainder follow `episode_config.open_stages` in the
 *  template's declared order (worst → best). */
export interface TeamStatusCountsPayload {
  chart_type: "team_status_counts";
  title: string;
  stages: {
    value: string;
    label: string;
    kind: "available" | "open";
    count: number;
    color: string;
    players: { id: string; name: string }[];
  }[];
  available_count: number;
  total: number;
  empty?: boolean;
  error?: string;
}

/** Multi-series line chart of team averages over time.
 *  When `grouping === "position"`, the team-wide mean splits into one
 *  line per position (POR/DF/MC/DEL). Bucket values are then keyed by
 *  group id, not by field key. */
export interface TeamTrendLinePayload {
  chart_type: "team_trend_line";
  title: string;
  grouping?: "none" | "position";
  fields: { key: string; label: string; unit: string }[];
  default_field_key: string;
  /** "day" = one point per match day (GPS partido). */
  bucket_size: "week" | "month" | "day";
  /** On a match-based layout: the chosen match's day, to mark it. */
  highlight_iso?: string;
  /** Present only when `grouping === "position"`. */
  groups?: TeamPositionGroup[];
  buckets: {
    label: string;
    iso: string;
    /** Day buckets: the match ("vs Deportes Temuco"). */
    detail?: string;
    /** Present when `grouping === "none"` (or omitted = "none"). */
    values?: Record<string, number>;
    /** Present when `grouping === "position"`. Mapping position_id →
     *  field_key → mean. Missing field keys = no data that bucket. */
    values_by_group?: Record<string, Record<string, number>>;
  }[];
  empty?: boolean;
  error?: string;
  /** Rendering options (`_trend_display` in team_aggregation.py). */
  display?: {
    point_labels: "none" | "value" | "value_pct";
    style: "line" | "area";
    series: "select" | "all";
  };
}

/** Histogram of latest values across the roster for one metric. */
/** Per-band count summary emitted when the field has `reference_ranges`
 *  configured AND the widget hasn't opted out via
 *  `display_config.coloring === "none"`. Renders as the chip row under
 *  the stats. Entries with `count: 0` are kept so the row is consistent
 *  across renders. */
export interface TeamDistributionBandCount {
  label: string;
  color?: string;
  /** Inclusive lower bound; null for the lowest band (open-left). */
  min: number | null;
  /** Inclusive upper bound; null for the highest band (open-right). */
  max: number | null;
  count: number;
}

export interface TeamDistributionPayload {
  chart_type: "team_distribution";
  title: string;
  field: { key: string; label: string; unit: string } | null;
  bin_count: number;
  /** "bands" = un bin por banda del club, eje X ORDINAL y `low`/`high` en
   *  `null` en los extremos abiertos. "uniform" (default) = el histograma
   *  numérico de siempre. Ausente en payloads viejos = "uniform". */
  binning?: "bands" | "uniform";
  bins: {
    /** `null` con `binning: "bands"` — la banda más baja no tiene piso. */
    low: number | null;
    /** `null` con `binning: "bands"` — la banda más alta no tiene techo. */
    high: number | null;
    count: number;
    players: { id: string; name: string; value: number }[];
    /** Hex color of the band the bin's midpoint falls into. Present only
     *  when band coloring is active. Frontend falls back to the default
     *  violet when absent. */
    color?: string;
    /** Band label (e.g. "Élite", "Bueno"). Present only when band
     *  coloring is active and the bin midpoint falls inside a band. */
    band_label?: string;
  }[];
  stats: {
    n?: number;
    mean?: number;
    median?: number;
    min?: number;
    max?: number;
  };
  /** Present only when band coloring is active. One entry per declared
   *  band, in declaration order (worst-to-best or vice versa, whichever
   *  the template chose). */
  band_counts?: TeamDistributionBandCount[];
  /** Size of the (filtered) roster the backend resolved against, used by
   *  the frontend to flag "small-N" distributions with a warning badge. */
  roster_size?: number;
  empty?: boolean;
  error?: string;
}

/** One active alert row, shared between the per-player widget and the
 *  team widget (each player card embeds a list of these). */
export interface AlertItem {
  id: string;
  source_type: "goal" | "goal_warning" | "threshold" | "medication" | string;
  source_id?: string;
  severity: "info" | "warning" | "critical" | string;
  message: string;
  fired_at: string;
  last_fired_at?: string | null;
  trigger_count?: number;
  template_name?: string;
  field_key?: string;
}

/** Per-player active-alerts list, scoped to the widget's department. */
export interface PlayerAlertsPayload {
  chart_type: "player_alerts";
  title: string;
  department_id: string;
  department_name: string;
  alerts: AlertItem[];
  total: number;
  empty?: boolean;
  error?: string;
}

/** Team mean per (field × day). One bucket per day in the window,
 *  each carrying the mean of every configured field across the roster.
 *  Optional overlay line for the per-day sum of bar values. */
export interface TeamDailyGroupedBarsPayload {
  chart_type: "team_daily_grouped_bars";
  title: string;
  fields: {
    key: string;
    label: string;
    unit: string;
    color: string;
  }[];
  buckets: {
    iso: string;
    label: string;
    values: Record<string, number | null>;
    total: number | null;
  }[];
  show_total_line: boolean;
  total_label: string;
  total_color: string;
  /** Fixed Y-axis domain for the BARS axis (left). Optional. */
  y_min?: number | null;
  y_max?: number | null;
  /** Fixed Y-axis domain for the TOTAL LINE axis (right). Optional. */
  total_y_min?: number | null;
  total_y_max?: number | null;
  /** Forced decimal precision for tooltip values. Optional. */
  decimals?: number | null;
  empty?: boolean;
  error?: string;
}

/** Compact stat-cards strip aggregating one match across the roster.
 *  Each card = one field with SUM / AVG / STD / MIN / MAX / N. */
export interface TeamMatchSummaryPayload {
  chart_type: "team_match_summary";
  title: string;
  cards: {
    field_key: string;
    label: string;
    unit: string;
    sum: number | null;
    avg: number | null;
    std: number | null;
    min: number | null;
    max: number | null;
    n: number;
    /** With `compare_previous`: the squad's mean over the previous matches. */
    prev_avg?: number | null;
    delta_pct?: number | null;
  }[];
  sample_size: number;
  per_player_aggregator?: "sum" | "avg" | "max" | "latest";
  /** Which number each card leads with. */
  headline?: "sum" | "avg";
  /** `n` previous match days actually found (≤ `requested`). */
  compare?: { n: number; requested: number };
  empty?: boolean;
  error?: string;
}

/** Stacked horizontal bars per player. One bar per row, composed of N
 *  colored segments (one per configured field_key). Sorted by total
 *  across all stacked fields. Use case: Acc + Dec + Acc&Dec breakdown. */
export interface TeamStackedBarsPayload {
  chart_type: "team_stacked_bars";
  title: string;
  fields: {
    key: string;
    label: string;
    unit: string;
    color: string;
  }[];
  aggregator: "sum" | "avg" | "max" | "latest";
  order: "asc" | "desc";
  rows: {
    player_id: string;
    player_name: string;
    /** Per-field value or null when the player has no readings on that
     *  field. The stack drops the segment when null. */
    values: Record<string, number | null>;
    total: number;
  }[];
  empty?: boolean;
  error?: string;
}

/** Team-wide activity-log timeline. Same shape as the per-player
 *  ActivityLogPayload but every entry carries `player_id` / `player_name`. */
export interface TeamActivityLogEntry extends ActivityLogEntry {
  player_id: string;
  player_name: string;
}

export interface TeamActivityLogPayload {
  chart_type: "team_activity_log";
  title: string;
  entries: TeamActivityLogEntry[];
  limit: number;
  empty?: boolean;
  error?: string;
}

/** Team-wide active-alerts ranking, scoped to the widget's department. */
export interface TeamAlertsPayload {
  chart_type: "team_alerts";
  title: string;
  department_id: string;
  department_name: string;
  players: {
    player_id: string;
    player_name: string;
    alert_count: number;
    critical_count: number;
    max_severity: "info" | "warning" | "critical" | string;
    alerts: AlertItem[];
  }[];
  total_alerts: number;
  empty?: boolean;
  error?: string;
}

/** Currently-active records, keyed on date-range fields. */
export interface TeamActiveRecordsPayload {
  chart_type: "team_active_records";
  title: string;
  columns: { key: string; label: string; unit: string }[];
  rows: {
    player_id: string;
    player_name: string;
    started_at: string;
    ends_at: string | null;
    values: Record<string, unknown>;
  }[];
  as_of: string;
  active_count: number;
  total: number;
  start_field?: string;
  end_field?: string;
  empty?: boolean;
  error?: string;
}

/** Top-N ranking. Two modes:
 *  - "single" (default): one metric ranked top-N.
 *  - "multi_field": every roster player gets a value per configured
 *    field. Sorted by the FIRST field's value (move data source's
 *    field_keys order to change the sort key). Frontend renders grouped
 *    vertical bars: one group per player, one bar per field. */
export interface TeamLeaderboardPayload {
  chart_type: "team_leaderboard";
  title: string;
  /** player_ids among `rows` that are called up from another category
   *  (secondary). The frontend badges them; empty when filtered to home
   *  players only. Present on every team widget payload. */
  call_up_player_ids?: string[];
  mode?: "single" | "multi_field";
  /** Single-mode rendering style. `list` = podium-style ordered list
   *  (legacy, default). `vertical_bars` = vertical bar chart with every
   *  roster player visible — required when using `reference_lines`. */
  style?: "list" | "vertical_bars";
  /** Legacy single ref line. New frontends prefer `reference_lines`. */
  reference_line?: {
    value: number;
    label: string;
    color: string;
  } | null;
  /** Array of horizontal lines (target, upper/lower limit, team avg). */
  reference_lines?: {
    value: number;
    label: string;
    color: string;
  }[];
  /** Shaded horizontal zones between two Y values (clinical "safe zone"). */
  reference_bands?: {
    min: number | null;
    max: number | null;
    label: string;
    color: string;
  }[];
  /** Zoom the Y axis to a custom range. Useful when values cluster near
   *  a non-zero number (urine specific gravity 1.000–1.040, etc.) and
   *  the default `0 → max` rendering crushes the differences. Both
   *  optional; missing falls back to auto (y_min=0, y_max=data max). */
  y_min?: number | null;
  y_max?: number | null;
  /** Forced decimal precision for displayed values. When null/undefined
   *  the frontend picks 0-2 dynamically. Bump to 3 for densities, pH. */
  decimals?: number | null;
  /** Present in "single" mode; null otherwise. */
  field?: { key: string; label: string; unit: string } | null;
  /** Present in "multi_field" mode — one entry per configured field. */
  fields?: { key: string; label: string; unit: string }[];
  aggregator: "sum" | "avg" | "max" | "min" | "latest";
  /** Date window the resolver used (from filter / per-page picker).
   *  Both edges optional. ISO "YYYY-MM-DD" when present. */
  window?: { from?: string | null; to?: string | null } | null;
  order: "asc" | "desc";
  limit: number;
  /** §4 recolor state (surfaced in data since the team read endpoint strips
   *  display_config). `deviation` = bar encodes each player's intra-individual
   *  concern (|z| in the bad direction); `value` = raw aggregate (default). */
  height_mode?: "value" | "deviation";
  deviation_metric?: "z" | "cv";
  color_mode?: "none" | "semaforo";
  rows: (
    | {
        rank: number;
        player_id: string;
        player_name: string;
        value: number;
        samples: number;
        /** Per-aggregator values for client-side switching. Empty when
         *  the player had no samples in the window. */
        aggregates?: Partial<Record<"sum" | "avg" | "max" | "min" | "latest", number>>;
        /** Per-aggregator dates — only present for aggregations that map
         *  to a specific recorded_at (`latest`, `max`, `min`). `sum` /
         *  `avg` span the window, so they don't get a date here. */
        dates?: Partial<Record<"latest" | "max" | "min", string>>;
        /** §4 deviation view. `deviation` = latest reading vs the player's
         *  own prior window; `bar` = the concern magnitude the bar plots in
         *  deviation mode (null = no basal); `tone` = semáforo; `latest_value`
         *  = the reading the deviation is measured on (tooltip raw value). */
        deviation?: { z: number | null; cv: number | null; centre: number | null; sd: number | null } | null;
        bar?: number | null;
        tone?: "ok" | "warn" | "crit" | "none";
        latest_value?: number | null;
      }
    | {
        rank: number;
        player_id: string;
        player_name: string;
        values: Record<string, number | null>;
      }
  )[];
  empty?: boolean;
  error?: string;
}

/** Roster × goals matrix. Each column is a distinct (template, field,
 *  operator, target) combo; rows are players. Cells carry current
 *  value + progress vs target + status bucket. */
export interface TeamGoalProgressPayload {
  chart_type: "team_goal_progress";
  title: string;
  columns: {
    key: string;
    template_name: string;
    field_label: string;
    field_unit: string;
    operator: GoalOperator;
    target_value: number;
  }[];
  rows: {
    player_id: string;
    player_name: string;
    cells: Record<
      string,
      {
        goal_id: string;
        current_value: number | null;
        progress: GoalProgress;
        due_date: string;
        days_to_due: number;
        status: "achieved" | "in_progress" | "missed" | "no_data";
      }
    >;
  }[];
  /** Aggregate counts across every cell — useful for a header summary. */
  summary: {
    achieved: number;
    in_progress: number;
    missed: number;
    no_data: number;
    total: number;
  };
  empty?: boolean;
  error?: string;
}

/** Roster × templates matrix tracking days-since-last-result per cell.
 *  Operational "who's overdue for evaluation?" report. */
export interface TeamActivityCoveragePayload {
  chart_type: "team_activity_coverage";
  title: string;
  /** One per template configured on the widget. */
  columns: { key: string; label: string; slug: string }[];
  /** Day thresholds for the green / yellow / red bucket boundaries.
   *  Days-since ≤ green_max ⇒ ok; ≤ yellow_max ⇒ due; otherwise overdue. */
  thresholds: { green_max: number; yellow_max: number };
  rows: {
    player_id: string;
    player_name: string;
    cells: Record<
      string,
      {
        days_since: number | null;
        last_iso: string | null;
        status: "ok" | "due" | "overdue" | "never";
      }
    >;
  }[];
  as_of: string;
  empty?: boolean;
  error?: string;
}

export interface TeamBoxplotPlayer {
  player_id: string;
  name: string;
  n: number;
  min: number;
  max: number;
  q1: number;
  median: number;
  q3: number;
  whisker_low: number;
  whisker_high: number;
  outliers: number[];
  last: { value: number; recorded_at: string };
}

export interface TeamBoxplotPayload {
  chart_type: "team_boxplot";
  title: string;
  field?: { key: string; label: string; unit: string };
  players: TeamBoxplotPlayer[];
  roster_size: number;
  without_data: number;
  empty: boolean;
  error?: string;
}

export type TeamWidgetData =
  | TeamBoxplotPayload
  | TeamHorizontalComparisonPayload
  | TeamRosterMatrixPayload
  | TeamStatusCountsPayload
  | TeamTrendLinePayload
  | TeamDistributionPayload
  | TeamActiveRecordsPayload
  | TeamActivityCoveragePayload
  | TeamLeaderboardPayload
  | TeamGoalProgressPayload
  | TeamAlertsPayload
  | TeamStackedBarsPayload
  | TeamMatchSummaryPayload
  | TeamActivityLogPayload
  | TeamDailyGroupedBarsPayload
  | TeamSeasonStatsPayload
  | TeamInjuryKpisPayload
  | TeamInjuryListPayload
  | TeamInjuryBreakdownPayload
  | TeamGaugePayload
  | UnsupportedPayload
  | EmptyPayload;

export interface TeamReportWidget {
  id: string;
  chart_type: string;
  title: string;
  description: string;
  column_span: number;
  chart_height: number | null;
  sort_order: number;
  data: TeamWidgetData;
}

export interface TeamReportSection {
  id: string;
  title: string;
  is_collapsible: boolean;
  default_collapsed: boolean;
  sort_order: number;
  widgets: TeamReportWidget[];
}

export interface TeamMatchOption {
  id: string;
  title: string;
  starts_at: string;
  location: string;
}

export interface TeamMatchSelectorConfig {
  enabled: boolean;
  /** "single" → MatchSelector dropdown; "multi" → MatchMultiSelector. */
  mode?: "single" | "multi";
  event_type: string;
  required: boolean;
  label: string;
  show_recent: number;
  options: TeamMatchOption[];
  /** The match the backend resolved against. May be set even when the
   *  user didn't pass `?match_id=` — required-mode layouts auto-pick
   *  the most recent match. The frontend should sync its URL to this
   *  value on first load. */
  selected_id: string | null;
  /** Multi-mode counterpart: list of resolved match IDs. Empty in
   *  single-mode (frontend should ignore in that branch). */
  selected_ids?: string[];
  /** "gps_days": options are match DAYS ("2026-09-26") from the GPS data,
   *  and the page keeps its period selector for the non-match widgets. */
  source?: "events" | "gps_days";
}

/** Team injury widgets — `dashboards/team_injuries.py`. `period.from` is null
 *  when the report has no lower date bound (whole history). */
/** `team_gauge`: one metric's latest value against the squad's range. */
export interface TeamGaugeField {
  key: string;
  label: string;
  unit: string;
  direction_of_good?: "up" | "down" | "neutral";
  /** Mean of each player's latest value — or that player's own value when
   *  the report is filtered to exactly one (`subject`). */
  value: number | null;
  n: number;
  min: number | null;
  max: number | null;
  bands: ReferenceBand[];
  subject: string | null;
  /** With `show_top`: the squad's highest value and its owner. */
  top?: number | null;
  top_subject?: string | null;
}

export interface TeamGaugePayload {
  chart_type: "team_gauge";
  title: string;
  description?: string;
  fields: TeamGaugeField[];
  default_field_key: string;
  empty?: boolean;
  error?: string;
}

interface TeamInjuryBase {
  title: string;
  description?: string;
  period: { from: string | null; to: string };
  empty?: boolean;
  error?: string;
}

export interface TeamInjuryKpisPayload extends TeamInjuryBase {
  chart_type: "team_injury_kpis";
  roster_size: number;
  injured_now: number;
  open_injuries: number;
  injuries: number;
  players_injured: number;
  days_lost: number;
  avg_days: number | null;
  severe: number;
  recurrence_pct: number | null;
}

export type TeamInjuryColumn =
  | "player" | "started" | "ended" | "diagnosis" | "lado" | "days" | "tratamiento"
  | "recurrencia" | "body_part" | "type" | "modo" | "severity" | "stage";

export interface TeamInjuryRow {
  id: string;
  player_id: string;
  player: string;
  started: string;
  ended: string | null;
  open: boolean;
  days: number;
  diagnosis: string;
  lado: string;
  tratamiento: string;
  recurrencia: string;
  body_part: string;
  type: string;
  modo: string;
  severity: string;
  stage: string;
}

export interface TeamInjuryListPayload extends TeamInjuryBase {
  chart_type: "team_injury_list";
  status: "open" | "period";
  columns: TeamInjuryColumn[];
  rows: TeamInjuryRow[];
}

export interface TeamInjuryBreakdownPayload extends TeamInjuryBase {
  chart_type: "team_injury_breakdown";
  dimension: string;
  dimension_label: string;
  measure: "count" | "days";
  measure_label: string;
  render: "bar" | "donut" | "table";
  items: { label: string; value: number; n: number; player_id: string | null }[];
  total: number;
}

/** Payload returned by the backend `team_season_stats` resolver.
 *  One row per player; columns are season-level aggregates over the
 *  selected matches (or all in-window matches when nothing selected). */
export interface TeamSeasonStatsPayload {
  chart_type: "team_season_stats";
  title: string;
  /** Number of matches actually rolled up. Becomes the denominator for
   *  the `%min jugados` column and the "Partidos equipo" cell. */
  matches_count: number;
  default_match_duration_min: number;
  order_by?: string;
  rows: {
    player_id: string;
    player_name: string;
    partidos_equipo: number;
    citaciones: number;
    partidos_jugados: number;
    partidos_titular: number;
    minutos: number;
    pct_minutos_jugados: number;
    goles: number;
    amarillas: number;
    rojas: number;
  }[];
  empty?: boolean;
  error?: string;
}

export interface TeamReportResponse {
  layout: {
    id: string;
    department: Department;
    category: Category;
    name: string;
    slug: string;
    /** The period the report opens with (last N days), until the user picks
     *  another. null = the page's usual default. */
    default_period_days?: number | null;
    sections: TeamReportSection[];
    match_selector: TeamMatchSelectorConfig;
    md_filter?: MdFilterConfig;
  } | null;
  /** Every layout of this (department, category), in menu order. */
  layouts: TeamLayoutRef[];
}

/** Combined, cross-department MATCH report shown in the Partidos view.
 *  Same section/widget shape as a team report (so it renders with the
 *  same `<TeamReportDashboard>`), but `department` is null — it spans
 *  departments — and it carries the locked `match` instead of a
 *  `match_selector`. */
export interface MatchReportResponse {
  layout: {
    id: string;
    department: null;
    category: Category;
    name: string;
    sections: TeamReportSection[];
    match: TeamMatchOption;
  } | null;
}


// ─── Player triage (Resumen tab) ──────────────────────────────────────

export interface TriageAlert {
  id: string;
  severity: "info" | "warning" | "critical";
  message: string;
  fired_at: string;
  last_fired_at: string;
  source_type: string;
  source_template_slug: string | null;
}

interface TriageMetricBase {
  field_key: string;
  field_label: string;
  template_slug: string;
  template_label: string;
  unit: string | null;
  direction_of_good: "up" | "down" | null;
  current_value: number | null;
  current_at: string | null;
  previous_value: number | null;
  previous_at: string | null;
  delta: number | null;
  delta_pct: number | null;
}

export interface TriageAlertedMetric extends TriageMetricBase {
  alert_id: string;
}

export interface TriageHistoryPoint {
  value: number;
  recorded_at: string;
}

export interface TriageOtherMetric extends TriageMetricBase {
  history_30d: TriageHistoryPoint[];
}

export interface TriagePerformanceBlock {
  template_slug: string;
  template_label: string;
  result_data: Record<string, unknown>;
}

export interface TriageLastMatch {
  event_id: string;
  event_title: string;
  event_starts_at: string;
  is_past: boolean;
  match_role: string | null;
  match_role_label: string | null;
  minutes_played: number | null;
  goals: number | null;
  performance: TriagePerformanceBlock[];
}

export interface TriageResponse {
  player: {
    id: string;
    first_name: string;
    last_name: string;
    category_name: string | null;
    position_label: string | null;
    photo_url: string | null;
  };
  generated_at: string;
  alerts: TriageAlert[];
  alerted_metrics: TriageAlertedMetric[];
  other_metrics: TriageOtherMetric[];
  last_match: TriageLastMatch | null;
}

// ─── Resumen S-LAB summary (3 stat cards + agent narrative) ──────────────

export interface ResumenSeasonStats {
  partidos_jugados: number;
  minutos_totales: number;
  goles: number;
  asistencias: number | null;
  amarillas: number;
  rojas: number;
}

export interface ResumenGpsCard {
  partidos_con_gps: number;
  distancia_promedio: number | null;
  v_max_promedio: number | null;
  hiaa_promedio: number | null;
  hmld_promedio: number | null;
  aceleraciones_promedio: number | null;
}

export interface ResumenMedicalEpisode {
  id: string;
  title: string;
  stage: string;
  status: string;
  started_at: string | null;
  ended_at: string | null;
}

export interface ResumenMedicalCard {
  player_status: string;
  player_status_label: string;
  episodes: ResumenMedicalEpisode[];
}

/** `GET /players/{id}/resumen-slab` — fast, no LLM. */
export interface ResumenCardsResponse {
  number: string | null;
  cards: {
    estadisticas: ResumenSeasonStats;
    rendimiento_fisico: ResumenGpsCard;
    reporte_medico: ResumenMedicalCard;
  };
}

export interface ResumenNarrativeObjetivo {
  foco: string;
  estado_actual: string;
  estrategia: string;
}

export interface ResumenNarrative {
  resumen: string;
  hallazgos: string[];
  objetivos: ResumenNarrativeObjetivo[];
}

/** `GET /players/{id}/resumen-narrative` — cached LLM (~20s on a miss). */
export interface ResumenNarrativeResponse {
  narrative: ResumenNarrative | null;
}

// ---- SLAB Admin (superusers only) -------------------------------------------

export interface PlatformClubRow {
  id: string;
  name: string;
  logo_url: string | null;
  /** <subdomain>.s-lab.cl, and its full origin (backend core.tenancy). */
  subdomain: string | null;
  url: string;
  created_at: string;
  categories: number;
  departments: number;
  players: number;
  users: number;
}

export interface PlatformExam {
  id: string;
  name: string;
  slug: string;
  categories: number;
  results: number;
}

export interface PlatformDepartment {
  id: string;
  name: string;
  slug: string;
  categories: number;
  exams: PlatformExam[];
}

export interface PlatformCategory {
  id: string;
  name: string;
  label: string;
  cohort_year: number | null;
  is_senior: boolean;
  players: number;
  departments: string[];
}

export interface PlatformCatalogEntry {
  slug: string;
  name: string;
  exams: string[];
}

export interface PlatformClub {
  id: string;
  name: string;
  logo_url: string | null;
  subdomain: string | null;
  url: string;
  created_at: string;
  users: number;
  positions: number;
  departments: PlatformDepartment[];
  categories: PlatformCategory[];
  available_departments: PlatformCatalogEntry[];
  missing: string[];
}

export interface PlatformCategoryIn {
  name: string;
  cohort_year?: number | null;
  is_senior?: boolean;
  like_id?: string | null;
}

export interface PlatformClubCreated {
  club: PlatformClub;
  admin_email: string | null;
  admin_temp_password: string | null;
}
