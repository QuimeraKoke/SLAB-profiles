"""Pydantic schemas for request/response validation (via Django Ninja)."""
from datetime import date, datetime
from typing import Any
from uuid import UUID

from ninja import Schema


class LoginIn(Schema):
    email: str
    password: str


class UserOut(Schema):
    id: int
    email: str
    username: str
    first_name: str = ""
    last_name: str = ""
    is_staff: bool
    is_superuser: bool
    # All Django permission codenames the user effectively has (group +
    # direct user perms; superusers receive a sentinel `["*"]`). The
    # frontend uses this to hide buttons / sections / pages without
    # round-tripping for each check.
    permissions: list[str] = []
    # True while the password is one someone else chose (welcome email,
    # manager reset): the app shows only the change screen until it's replaced.
    must_change_password: bool = False


class MembershipOut(Schema):
    """The current user's club + scoped categories/departments. None for platform admins."""

    club: "ClubOut"
    all_categories: bool
    categories: list["CategoryOut"]
    all_departments: bool
    departments: list["DepartmentOut"]


class ForgotPasswordIn(Schema):
    email: str


class ResetPasswordIn(Schema):
    uid: str
    token: str
    password: str


class ChangePasswordIn(Schema):
    current_password: str
    new_password: str


class OkOut(Schema):
    ok: bool


class MeOut(Schema):
    user: UserOut
    membership: MembershipOut | None = None


class PublicClubOut(Schema):
    """What the login page of <subdomain>.s-lab.cl may show before sign-in."""
    name: str
    logo_url: str | None = None


class HandoffOut(Schema):
    url: str


class HandoffRedeemIn(Schema):
    code: str


class LoginOut(Schema):
    access_token: str
    expires_at: datetime
    user: UserOut
    membership: MembershipOut | None = None


# ---------- User management (Administración → Usuarios) ----------


class ScopeRefOut(Schema):
    """Minimal {id, name} pair for a category/department in a user's scope
    summary — lighter than CategoryOut/DepartmentOut, which the Usuarios
    table doesn't need."""

    id: UUID
    name: str


class AdminUserOut(Schema):
    """A staff user as seen by the Usuarios admin module. `role` is the
    managed group name (Editor / Solo Lectura / Administrador) and the
    scope fields mirror the user's StaffMembership."""

    id: int
    email: str
    first_name: str = ""
    last_name: str = ""
    is_active: bool = True
    is_superuser: bool = False
    last_login: datetime | None = None
    role: str = ""
    club: "ClubOut | None" = None
    all_categories: bool = False
    categories: list[ScopeRefOut] = []
    all_departments: bool = False
    departments: list[ScopeRefOut] = []


class AdminUserCreateIn(Schema):
    first_name: str
    last_name: str
    email: str
    role: str
    all_categories: bool = False
    category_ids: list[UUID] = []
    all_departments: bool = False
    department_ids: list[UUID] = []
    is_active: bool = True
    # Superuser-only: which club the new user belongs to. Ignored for
    # club-scoped managers (they can only create users in their own club).
    club_id: UUID | None = None


class AdminUserUpdateIn(Schema):
    """Partial update — only provided fields are written. Scope fields are
    applied together (omitting them all leaves the membership untouched)."""

    first_name: str | None = None
    last_name: str | None = None
    email: str | None = None
    role: str | None = None
    all_categories: bool | None = None
    category_ids: list[UUID] | None = None
    all_departments: bool | None = None
    department_ids: list[UUID] | None = None
    is_active: bool | None = None


class AdminUserCreateOut(AdminUserOut):
    # Plaintext temp password — returned ONCE so the UI can show it as a
    # fallback (it's also emailed). Never stored/logged in plaintext.
    temp_password: str


class ResetPasswordOut(Schema):
    temp_password: str


class UsersMetaOut(Schema):
    """Form-population data for the Usuarios page: which clubs the requester
    can target (their own for a manager; all for a superuser) and which role
    groups they're allowed to assign."""

    clubs: list["ClubOut"] = []
    assignable_roles: list[str] = []


class ClubOut(Schema):
    id: UUID
    name: str
    logo_url: str | None = None
    ai_enabled: bool = True
    # <subdomain>.s-lab.cl — the frontend sends club users to their own host.
    subdomain: str | None = None

    @staticmethod
    def resolve_logo_url(obj) -> str | None:
        """Return the (signed) storage URL when the club has a logo
        uploaded. Returns None for clubs without one — the frontend
        falls back to the initial-based avatar in that case."""
        if not getattr(obj, "logo", None):
            return None
        try:
            return obj.logo.url
        except (ValueError, AttributeError):
            return None


class TeamLayoutRefOut(Schema):
    """A team report layout as the menu sees it: Dashboard → <dept> → <name>."""
    id: UUID
    name: str
    slug: str


class DepartmentOut(Schema):
    id: UUID
    name: str
    slug: str
    club_id: UUID
    # Only with `?with_team_layout_for=<category>`: the department's layouts
    # for that category, in menu order. One → a plain menu item; several → a
    # submenu.
    team_layouts: list[TeamLayoutRefOut] = []


class CategoryOut(Schema):
    id: UUID
    name: str
    label: str
    label_hint: str = ""
    club_id: UUID
    departments: list[DepartmentOut] = []

    @staticmethod
    def resolve_label(obj) -> str:
        """What to READ: "Serie 2014", or "Primer Equipo" for the senior team.

        `name` stays in the payload because it's the stored identity and the
        admin edits it. Everything user-facing uses `label`.
        """
        if isinstance(obj, dict):
            return obj.get("label") or obj.get("name", "")
        return obj.season_label_parts()[0]

    @staticmethod
    def resolve_label_hint(obj) -> str:
        """Which Sub the serie is THIS year — "Sub 12". Empty for the first team.

        Separate from `label` because only the caller knows if it can be styled:
        a native `<option>` has to join them, a table can set it in small grey.
        """
        if isinstance(obj, dict):
            return obj.get("label_hint", "")
        return obj.season_label_parts()[1]


class PositionOut(Schema):
    id: UUID
    name: str
    abbreviation: str
    role: str = ""
    sort_order: int = 0
    club_id: UUID


class PlayerOut(Schema):
    """Lightweight player payload for list views."""

    id: UUID
    first_name: str
    last_name: str
    date_of_birth: date | None = None
    sex: str = ""
    nationality: str = ""
    is_active: bool
    status: str = "available"
    category_id: UUID
    position: PositionOut | None = None
    current_weight_kg: float | None = None
    current_height_cm: float | None = None


class PlayerIn(Schema):
    """Create payload for `POST /api/players`. `category_id` is required."""

    first_name: str
    last_name: str
    date_of_birth: date | None = None
    sex: str = ""
    nationality: str = ""
    is_active: bool = True
    category_id: UUID
    position_id: UUID | None = None
    current_weight_kg: float | None = None
    current_height_cm: float | None = None


class PlayerPatchIn(Schema):
    """Partial update for `PATCH /api/players/{id}`. All fields optional —
    only the provided ones are written. `status` is **not** writable (it's
    auto-derived from open episodes via signals)."""

    first_name: str | None = None
    last_name: str | None = None
    date_of_birth: date | None = None
    sex: str | None = None
    nationality: str | None = None
    is_active: bool | None = None
    category_id: UUID | None = None
    position_id: UUID | None = None
    current_weight_kg: float | None = None
    current_height_cm: float | None = None


class ContractOut(Schema):
    """Full contract payload — salary fields are nullable so non-staff users can
    receive a redacted version (see `_serialize_contract`)."""

    id: UUID
    player_id: UUID
    contract_type: str
    start_date: date
    end_date: date
    signing_date: date | None = None
    ownership_percentage: float
    total_gross_amount: float | None = None
    salary_currency: str = "CLP"
    fixed_bonus: str = ""
    variable_bonus: str = ""
    salary_increase: str = ""
    purchase_option: str = ""
    release_clause: str = ""
    renewal_option: str = ""
    agent_name: str = ""
    notes: str = ""
    season_label: str = ""
    salary_visible: bool = True


class ContractIn(Schema):
    player_id: UUID
    contract_type: str = "permanent"
    start_date: date
    end_date: date
    signing_date: date | None = None
    ownership_percentage: float = 1.0
    total_gross_amount: float | None = None
    salary_currency: str = "CLP"
    fixed_bonus: str = ""
    variable_bonus: str = ""
    salary_increase: str = ""
    purchase_option: str = ""
    release_clause: str = ""
    renewal_option: str = ""
    agent_name: str = ""
    notes: str = ""


class ContractPatchIn(Schema):
    contract_type: str | None = None
    start_date: date | None = None
    end_date: date | None = None
    signing_date: date | None = None
    ownership_percentage: float | None = None
    total_gross_amount: float | None = None
    salary_currency: str | None = None
    fixed_bonus: str | None = None
    variable_bonus: str | None = None
    salary_increase: str | None = None
    purchase_option: str | None = None
    release_clause: str | None = None
    renewal_option: str | None = None
    agent_name: str | None = None
    notes: str | None = None


class PlayerDetailOut(Schema):
    """Profile-page payload, with category, club, departments, and position embedded."""

    id: UUID
    first_name: str
    last_name: str
    date_of_birth: date | None = None
    sex: str = ""
    nationality: str = ""
    is_active: bool
    status: str = "available"
    club: ClubOut
    category: CategoryOut
    position: PositionOut | None = None
    current_contract: ContractOut | None = None
    current_weight_kg: float | None = None
    current_height_cm: float | None = None
    age: int | None = None
    open_episode_count: int = 0
    photo_url: str | None = None


class TemplateOut(Schema):
    id: UUID
    name: str
    slug: str = ""
    department: DepartmentOut
    version: int
    config_schema: dict[str, Any]
    input_config: dict[str, Any] = {}
    link_to_match: bool = False
    is_episodic: bool = False
    episode_config: dict[str, Any] = {}
    show_injuries: bool = False


class ResultIn(Schema):
    player_id: UUID
    template_id: UUID
    recorded_at: datetime
    raw_data: dict[str, Any]
    event_id: UUID | None = None
    # For episodic templates: pass an existing episode UUID to progress it,
    # or None to open a new one. Ignored for non-episodic templates.
    episode_id: UUID | None = None


class ResultEventBriefOut(Schema):
    """Minimal event info embedded in result responses — no participants list."""

    id: UUID
    event_type: str
    title: str
    starts_at: datetime
    metadata: dict[str, Any] = {}


class ResultOut(Schema):
    id: UUID
    player_id: UUID
    template_id: UUID
    recorded_at: datetime
    result_data: dict[str, Any]
    inputs_snapshot: dict[str, Any] = {}
    event: ResultEventBriefOut | None = None


class ResultPatchIn(Schema):
    """Partial update for an existing ExamResult.

    Only `raw_data` and `recorded_at` are mutable. Episode / event / template
    relationships are immutable — to "move" a result to a different episode,
    delete it and create a new one.
    """

    raw_data: dict[str, Any] | None = None
    recorded_at: datetime | None = None


class TeamResultRowIn(Schema):
    player_id: UUID
    result_data: dict[str, Any]


class TeamResultsIn(Schema):
    """Roster-style submission: shared_data merged into each non-empty row.

    Rows where every row_field is null/missing are skipped server-side so
    the doctor can leave players blank for ones they didn't sample.
    """

    template_id: UUID
    category_id: UUID
    recorded_at: datetime
    # When set, every created ExamResult is linked to this event (and
    # `recorded_at` is overridden server-side from the event's `starts_at`,
    # matching the per-player registrar behavior).
    event_id: UUID | None = None
    shared_data: dict[str, Any] = {}
    rows: list[TeamResultRowIn]


class TeamResultsOut(Schema):
    created: int
    updated: int = 0
    skipped: int
    results: list[ResultOut]


# ---------- Goals & Alerts ----------

class GoalIn(Schema):
    player_id: UUID
    due_date: date
    # Metric goal → template_id+field_key+operator+target_value all set.
    # Free goal → just `title` (the others stay empty/null). §7.3.
    title: str = ""
    template_id: UUID | None = None
    field_key: str = ""
    operator: str = ""
    target_value: float | None = None
    notes: str = ""
    # Days before due_date to start firing pre-deadline warning alerts
    # (metric goals only). null/0 disables warnings for this goal.
    warn_days_before: int | None = 7


class GoalPatchIn(Schema):
    """Partial update — fields a doctor can change post-creation.

    `status` accepts "cancelled" for any goal, plus "met"/"missed" to
    manually close a FREE goal (§7.3); metric goals close via the evaluator.
    """

    title: str | None = None
    operator: str | None = None
    target_value: float | None = None
    due_date: date | None = None
    notes: str | None = None
    status: str | None = None  # "cancelled" | "met" | "missed" (free goals)
    warn_days_before: int | None = None


class GoalProgressOut(Schema):
    """Live computed progress against a goal — see list_player_goals."""

    # True when the latest reading already satisfies the operator.
    # Null when there's no reading yet (current_value is None).
    achieved: bool | None = None
    # Signed delta: current - target. Negative = below target.
    distance: float | None = None
    # Same delta as a % of target. Useful for progress bars; null when
    # target is 0 (division undefined).
    distance_pct: float | None = None


class GoalOut(Schema):
    id: UUID
    player_id: UUID
    is_metric_goal: bool = True
    title: str = ""
    template_id: UUID | None = None
    template_name: str = ""
    field_key: str = ""
    field_label: str = ""
    field_unit: str = ""
    operator: str = ""
    target_value: float | None = None
    due_date: date
    notes: str = ""
    status: str
    last_value: float | None = None
    evaluated_at: datetime | None = None
    warn_days_before: int | None = None
    created_at: datetime
    # Live "current vs target" — re-computed on every list, distinct from
    # last_value which the evaluator stores at scheduled run time.
    current_value: float | None = None
    current_recorded_at: datetime | None = None
    progress: GoalProgressOut = GoalProgressOut()


class AlertOut(Schema):
    id: UUID
    player_id: UUID
    source_type: str
    source_id: UUID
    severity: str
    status: str
    message: str
    fired_at: datetime
    last_fired_at: datetime | None = None
    source_recorded_at: datetime | None = None
    trigger_count: int = 1
    dismissed_at: datetime | None = None


class AlertWithPlayerOut(AlertOut):
    """Alert payload enriched with player + template summary — used by the
    global navbar dropdown so the UI doesn't have to re-fetch each player."""

    player_first_name: str = ""
    player_last_name: str = ""
    player_category_label: str = ""


class AlertPatchIn(Schema):
    status: str  # "dismissed" | "resolved"


# ---------- Episodes ----------

class EpisodeOut(Schema):
    id: UUID
    player_id: UUID
    template_id: UUID
    template_slug: str = ""
    template_name: str = ""
    status: str  # "open" | "closed"
    stage: str = ""
    stage_label: str = ""
    title: str = ""
    started_at: datetime
    ended_at: datetime | None = None
    available_at: datetime | None = None
    metadata: dict[str, Any] = {}
    result_count: int = 0
    latest_result_data: dict[str, Any] = {}
    # Lesiones: cifras calculadas (exams.injury_metrics). None en otras plantillas.
    metrics: dict[str, Any] | None = None


class InjuryRangeOut(Schema):
    """An injury as a date range, for time-axis charts (`exams.injury_ranges`)."""
    id: UUID
    player_id: UUID
    player_name: str = ""
    status: str  # "open" | "closed"
    stage_label: str = ""
    title: str = ""
    started_at: datetime
    ended_at: datetime | None = None
    # body_part, lado, type, diagnosis, severity, dias_perdidos, recurrencia
    summary: dict[str, Any] = {}


class EpisodePatchIn(Schema):
    """Manual episode patch. Two independent things:

    - `status`: force-close an abandoned episode without a final result.
    - `available_at`: mark when the player became available to be selected
      ('disponible para ser citado'), independent of closure. Pass an ISO
      date/datetime to set, or the string "clear" to unset.

    Most other lifecycle fields (stage, title, ended_at) stay auto-derived
    from linked results.
    """

    status: str | None = None  # "closed"
    available_at: str | None = None  # ISO date/datetime, or "clear" to unset
    # Correcciones de fecha (YYYY-MM-DD). `started_at` = día de la lesión;
    # `ended_at` = fecha del alta, sólo en lesiones cerradas.
    started_at: str | None = None
    ended_at: str | None = None


class StageAdvanceIn(Schema):
    """Lightweight injury stage change — the only thing edited on the ficha
    day-to-day. The definition (region, type, prognosis…) is carried forward
    from the last result server-side, so the doctor only picks the new stage.
    """

    stage: str
    effective_date: str | None = None  # ISO date (YYYY-MM-DD); defaults to now


# ---------- Episode notes (injury "bitácora") ----------

class EpisodeNoteAttachmentOut(Schema):
    """An attachment on a note, with an inline-render URL for images/PDFs.

    `signed_url` is a short-lived S3 GET URL, populated only for renderable
    types (image/*, application/pdf). Non-renderable docs leave it null and
    are opened via the /attachments/{id}/download flow instead.
    """

    id: UUID
    filename: str
    mime_type: str = ""
    size_bytes: int = 0
    signed_url: str | None = None


class EpisodeNoteOut(Schema):
    id: UUID
    episode_id: UUID
    entry_date: date
    title: str = ""
    note: str = ""
    # Structured registers, e.g. {"eva": 6} for the EVA pain scale (0–10).
    metrics: dict[str, Any] = {}
    created_by_name: str = ""
    created_at: datetime
    updated_at: datetime
    attachments: list[EpisodeNoteAttachmentOut] = []


class EpisodeNoteIn(Schema):
    entry_date: str  # ISO date (YYYY-MM-DD)
    title: str = ""
    note: str = ""
    metrics: dict[str, Any] = {}


class EpisodeNotePatchIn(Schema):
    entry_date: str | None = None
    title: str | None = None
    note: str | None = None
    metrics: dict[str, Any] | None = None


# ---------- Attachments ----------

class AttachmentOut(Schema):
    id: UUID
    source_type: str
    source_id: UUID
    field_key: str = ""
    filename: str
    mime_type: str = ""
    size_bytes: int = 0
    label: str = ""
    uploaded_at: datetime


# ---------- Configurable dashboards ----------

class WidgetPayloadOut(Schema):
    """A single widget on a player profile dashboard.

    `data` is the resolved chart-ready payload — its shape depends on
    `chart_type` and is documented per resolver in
    `backend/dashboards/aggregation.py`. The frontend dispatches by
    `chart_type` and reads `data` accordingly.
    """

    id: UUID
    chart_type: str
    title: str
    description: str = ""
    column_span: int = 12
    chart_height: int | None = None
    sort_order: int = 0
    display_config: dict[str, Any] = {}
    data: dict[str, Any]


class LayoutSectionOut(Schema):
    id: UUID
    title: str = ""
    is_collapsible: bool = True
    default_collapsed: bool = False
    sort_order: int = 0
    widgets: list[WidgetPayloadOut]


class MdFilterOut(Schema):
    """The "tipo de día" chips of a layout whose GPS widgets opt in."""
    enabled: bool = False
    options: list[str] = []
    selected: list[str] = []


class DepartmentLayoutOut(Schema):
    id: UUID
    department: DepartmentOut
    category_id: UUID
    name: str
    sections: list[LayoutSectionOut]
    md_filter: MdFilterOut | None = None


class LayoutResponseOut(Schema):
    """Wrapper so the frontend can read `data.layout` and treat None as 'no layout'."""

    layout: DepartmentLayoutOut | None = None


# ---------- Team reports (parallel to per-player dashboards) ----------

class TeamWidgetPayloadOut(Schema):
    """A single team-scoped widget on a report layout.

    `data` is the resolved chart-ready payload — its shape depends on
    `chart_type` and is documented per resolver in
    `backend/dashboards/team_aggregation.py`. The frontend dispatches by
    `chart_type` and reads `data` accordingly.
    """

    id: UUID
    chart_type: str
    title: str
    description: str = ""
    column_span: int = 12
    chart_height: int | None = None
    sort_order: int = 0
    data: dict[str, Any]


class TeamReportSectionOut(Schema):
    id: UUID
    title: str = ""
    is_collapsible: bool = True
    default_collapsed: bool = False
    sort_order: int = 0
    widgets: list[TeamWidgetPayloadOut]


class MatchSelectorOptionOut(Schema):
    """One option in the match-selector dropdown — surfaces the data the
    frontend needs to render and identify each pickable match. `id` is the
    Event's UUID — or, with `source="gps_days"`, the match DAY "YYYY-MM-DD"."""
    id: str
    title: str
    starts_at: datetime
    location: str = ""


class MatchSelectorConfigOut(Schema):
    """Effective config for the match selector on this layout. When
    `enabled=False` the frontend must NOT render the selector even if
    the layout's stored config has stale keys.

    `mode` discriminates the selector UX:
      * "single" (default) — one match picked at a time. `selected_id`
        carries the resolved UUID; `selected_ids` is empty.
      * "multi" — checkbox / multi-select picker. `selected_ids` carries
        the UUID list; `selected_id` is null.
    """
    enabled: bool = False
    mode: str = "single"
    event_type: str = "match"
    required: bool = False
    label: str = "Partido"
    show_recent: int = 10
    options: list[MatchSelectorOptionOut] = []
    selected_id: str | None = None
    selected_ids: list[UUID] = []
    # "events" (default) or "gps_days" — see `dashboards.match_days`. With
    # gps_days the page keeps its period selector: only the widgets with
    # `display_config.scope = "match"` read the chosen day.
    source: str = "events"


class TeamReportLayoutOut(Schema):
    id: UUID
    department: DepartmentOut
    category: CategoryOut
    name: str
    slug: str = ""
    default_period_days: int | None = None
    sections: list[TeamReportSectionOut] = []
    match_selector: MatchSelectorConfigOut = MatchSelectorConfigOut()
    md_filter: MdFilterOut = MdFilterOut()


class TeamReportResponseOut(Schema):
    """Wrapper so the frontend treats `layout=None` as 'no report configured'.

    `layouts`: every layout the (department, category) has, in menu order —
    the editor lists them to rename, reorder or delete."""

    layout: TeamReportLayoutOut | None = None
    layouts: list[TeamLayoutRefOut] = []


class MatchInfoOut(Schema):
    """The match a combined match report is locked to (no in-page selector)."""
    id: UUID
    title: str
    starts_at: datetime
    location: str = ""


class MatchReportLayoutOut(Schema):
    """Combined cross-department match report (scope=match). `department` is
    null — it spans departments — and `match` is the locked match instead of
    a `match_selector`. Reuses `TeamReportSectionOut` so the frontend renders
    it with the same team-report widgets."""
    id: UUID
    department: DepartmentOut | None = None
    category: CategoryOut
    name: str
    sections: list[TeamReportSectionOut] = []
    match: MatchInfoOut


class MatchReportResponseOut(Schema):
    """Wrapper so the frontend treats `layout=None` as 'no match report / no
    data for this match'."""

    layout: MatchReportLayoutOut | None = None


# ---------- Events ----------

class EventParticipantOut(Schema):
    """Lightweight player snapshot for event participant lists."""

    id: UUID
    first_name: str
    last_name: str


class RosterEntryOut(Schema):
    """One row in the match-roster panel. Mirrors EventParticipant +
    enough player metadata to render the row without a second lookup."""

    player_id: UUID
    first_name: str
    last_name: str
    category_id: UUID | None = None
    category_name: str = ""
    match_role: str = ""
    absence_reason: str = ""
    position_played_id: UUID | None = None


class RosterEntryIn(Schema):
    player_id: UUID
    match_role: str
    absence_reason: str = ""
    position_played_id: UUID | None = None


class RosterReplaceIn(Schema):
    """Bulk roster save. Replaces every EventParticipant on the match
    with the provided list — any pre-existing rows not in `entries`
    are deleted."""

    entries: list[RosterEntryIn] = []


class EventOut(Schema):
    id: UUID
    club: ClubOut
    department: DepartmentOut
    event_type: str
    title: str
    description: str = ""
    starts_at: datetime
    ends_at: datetime | None = None
    location: str = ""
    scope: str
    category: CategoryOut | None = None
    participants: list[EventParticipantOut]
    metadata: dict[str, Any] = {}
    result_count: int = 0
    created_at: datetime
    updated_at: datetime


class EventIn(Schema):
    """Create or update payload. `club` is derived from department server-side."""

    department_id: UUID
    event_type: str
    title: str
    description: str = ""
    starts_at: datetime
    ends_at: datetime | None = None
    location: str = ""
    scope: str = "individual"   # individual | category | custom
    category_id: UUID | None = None
    participant_ids: list[UUID] = []
    metadata: dict[str, Any] = {}


# ─── Player triage (Resumen tab) ─────────────────────────────────────


class TriagePlayerOut(Schema):
    id: UUID
    first_name: str
    last_name: str
    category_name: str | None
    position_label: str | None
    photo_url: str | None


class TriageAlertOut(Schema):
    id: UUID
    severity: str
    message: str
    fired_at: datetime
    last_fired_at: datetime
    source_type: str
    source_template_slug: str | None


class TriageMetricBase(Schema):
    field_key: str
    field_label: str
    template_slug: str
    template_label: str
    unit: str | None
    direction_of_good: str | None
    current_value: float | None
    current_at: datetime | None
    previous_value: float | None
    previous_at: datetime | None
    delta: float | None
    delta_pct: float | None


class TriageAlertedMetricOut(TriageMetricBase):
    alert_id: UUID


class TriageHistoryPointOut(Schema):
    value: float
    recorded_at: datetime


class TriageOtherMetricOut(TriageMetricBase):
    history_30d: list[TriageHistoryPointOut] = []


class TriagePerformanceBlockOut(Schema):
    template_slug: str
    template_label: str
    result_data: dict[str, Any]


class TriageLastMatchOut(Schema):
    event_id: UUID
    event_title: str
    event_starts_at: datetime
    is_past: bool
    match_role: str | None
    match_role_label: str | None
    minutes_played: int | None
    goals: int | None
    performance: list[TriagePerformanceBlockOut] = []


class TriageOut(Schema):
    player: TriagePlayerOut
    generated_at: datetime
    alerts: list[TriageAlertOut]
    alerted_metrics: list[TriageAlertedMetricOut]
    other_metrics: list[TriageOtherMetricOut]
    last_match: TriageLastMatchOut | None


# ─── Daily (morning meeting) notes ────────────────────────────────────


class DailyNoteDeptOut(Schema):
    id: UUID
    name: str
    slug: str


class DailyNoteIn(Schema):
    player_id: UUID
    department_id: UUID | None = None
    kind: str = "pauta"
    date: date
    text: str


class DailyNotePatchIn(Schema):
    # Full-form edit from the Daily modal: text is required, department_id
    # None = General (clear). Player/kind/date are not editable.
    text: str
    department_id: UUID | None = None


class DailyNoteOut(Schema):
    id: UUID
    player_id: UUID
    player_name: str
    department: DailyNoteDeptOut | None = None
    kind: str = "pauta"
    date: date
    text: str
    author: str = ""
    mine: bool = False
    created_at: datetime


# ---------- Manual alert (created from the Daily view) ----------

class ManualAlertIn(Schema):
    player_id: UUID
    level: str  # "leve" | "agudo"
    message: str
    date: date  # the date the staff assigns to the alert


class ManualAlertOut(Schema):
    id: UUID
    player_id: UUID
    player_name: str
    severity: str
    message: str
    date: date


# ---------- Kinesiology daily table ("Plan kinésico") ----------

class KineEntryOut(Schema):
    id: str
    player_id: str
    player_name: str = ""
    clinica: str = ""
    gimnasio: str = ""
    cancha: str = ""
    objetivo: str = ""
    kinesiologo: str = ""


class KineEntryIn(Schema):
    player_id: UUID
    date: str  # ISO date (YYYY-MM-DD)
    clinica: str = ""
    gimnasio: str = ""
    cancha: str = ""
    objetivo: str = ""
    kinesiologo: str = ""


# ---------- Widget position comparison ----------


class ComparisonPointOut(Schema):
    recorded_at: str
    value: float | None = None


class ComparisonPlayerOut(Schema):
    player_id: str
    name: str
    points: list[ComparisonPointOut]


class ComparisonMeanPointOut(Schema):
    day: str
    value: float
    n: int


class ComparisonSectionIn(Schema):
    """Guardado de una sección del comparador. El orden de `metric_keys` es
    significativo — en el radar decide la posición de cada eje."""

    category_id: str
    metric_keys: list[str]


class PlayerComparisonMetricOut(Schema):
    """Una métrica del comparador. `key` es `<slug de plantilla>:<campo>`."""

    key: str
    field_key: str
    template: str
    template_label: str
    label: str
    unit: str
    direction_of_good: str


class PlayerComparisonPlayerOut(Schema):
    """Un jugador del comparador, con su último valor y su serie por métrica.

    `values` y `series` van tipados flojo (`dict[str, Any]`) porque sus claves
    son las métricas pedidas y cambian en cada request — declararlas exigiría un
    schema por combinación.
    """

    id: str
    name: str
    category: str | None = None
    position: str | None = None
    line: str | None = None
    photo_url: str | None = None
    date_of_birth: str | None = None
    # ⚠️ Todo lo que el payload manda tiene que estar declarado aquí: Ninja
    # serializa contra el schema y DESCARTA en silencio lo que no figura. Un
    # campo agregado en el servicio y olvidado aquí no rompe nada — simplemente
    # nunca llega al navegador, y la pantalla se ve vacía sin ningún error.
    bands: dict[str, Any] = {}
    band_labels: dict[str, Any] = {}
    values: dict[str, Any]
    series: dict[str, Any]


class PlayerComparisonOut(Schema):
    """Comparador entre divisiones (`dashboards.player_comparison.compare`).

    `benchmark` va por LÍNEA (`Arquero` / `Defensa` / `Mediocampo` / `Ataque`),
    no por posición: los vocabularios de Primer Equipo y del formativo no
    coinciden, y cruzar por nombre exacto dejaba sin referencia a 154 de 354
    juveniles. Cada entrada trae su `n` — la línea de arqueros son dos personas
    y eso no se puede dibujar igual que una media de diez.
    """

    metrics: list[PlayerComparisonMetricOut]
    players: list[PlayerComparisonPlayerOut]
    benchmark: dict[str, Any]
    # Sólo con `?percentiles=true`. Ver la advertencia de arriba: sin declararlo
    # el radar recibía un payload sin percentiles y no se dibujaba.
    percentiles: dict[str, Any] | None = None


class PositionComparisonOut(Schema):
    """Same-position peer series for one widget field (see
    `dashboards.aggregation.position_comparison`)."""

    position: str | None = None
    players: list[ComparisonPlayerOut]
    mean: list[ComparisonMeanPointOut]


# --- SLAB Admin (superusers only) -------------------------------------------


class PlatformCategoryIn(Schema):
    name: str
    cohort_year: int | None = None
    is_senior: bool = False
    # Copy departments + exams from this sibling; empty = all of the club's.
    like_id: UUID | None = None


class PlatformAdminIn(Schema):
    first_name: str
    last_name: str
    email: str


class PlatformClubIn(Schema):
    name: str
    # Empty = suggested from the name (core.tenancy.suggest).
    subdomain: str | None = None
    categories: list[PlatformCategoryIn] = []
    # Optional first Administrador of the club (all categories + departments).
    admin: PlatformAdminIn | None = None


class PlatformClubPatchIn(Schema):
    name: str | None = None
    subdomain: str | None = None


class PlatformDepartmentIn(Schema):
    slug: str


class PlatformClubRowOut(Schema):
    id: UUID
    name: str
    logo_url: str | None = None
    subdomain: str | None = None
    url: str
    created_at: datetime
    categories: int
    departments: int
    players: int
    users: int


class PlatformExamOut(Schema):
    id: UUID
    name: str
    slug: str
    categories: int
    results: int


class PlatformDepartmentOut(Schema):
    id: UUID
    name: str
    slug: str
    categories: int
    exams: list[PlatformExamOut]


class PlatformCategoryOut(Schema):
    id: UUID
    name: str
    label: str
    cohort_year: int | None = None
    is_senior: bool
    players: int
    departments: list[str]


class PlatformCatalogOut(Schema):
    slug: str
    name: str
    exams: list[str]


class PlatformClubOut(Schema):
    id: UUID
    name: str
    logo_url: str | None = None
    subdomain: str | None = None
    url: str
    created_at: datetime
    users: int
    positions: int
    departments: list[PlatformDepartmentOut]
    categories: list[PlatformCategoryOut]
    # Catalog departments the club doesn't have yet.
    available_departments: list[PlatformCatalogOut]
    # Base-template pieces still missing (empty = template fully applied).
    missing: list[str]


class PlatformClubCreatedOut(Schema):
    club: PlatformClubOut
    admin_email: str | None = None
    admin_temp_password: str | None = None
