"""Player-scoped objectives + alerts.

`Goal` is a first-class, mutable record (NOT an ExamResult): "for player X,
the value of (template T, field K) should satisfy operator OP target T by
due_date D". The evaluator (see `evaluator.py`) walks active goals and
flips status to met / missed, optionally creating an `Alert`.

`Alert` is intentionally generic: today only `source_type='goal'` is fired,
but threshold-based alerts (PRD §6.1) plug into the same table later.
"""

from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models

from core.models import Player
from exams.models import ExamTemplate


class GoalOperator(models.TextChoices):
    LTE = "<=", "≤"
    LT = "<", "<"
    EQ = "==", "="
    GTE = ">=", "≥"
    GT = ">", ">"


class GoalStatus(models.TextChoices):
    ACTIVE = "active", "Activo"
    MET = "met", "Cumplido"
    MISSED = "missed", "No cumplido"
    CANCELLED = "cancelled", "Cancelado"


class Goal(models.Model):
    """An objective to be evaluated against a player's exam reading."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    player = models.ForeignKey(Player, on_delete=models.CASCADE, related_name="goals")
    # Two kinds of goal (§7.3): a METRIC goal (template+field_key+operator+
    # target_value, auto-evaluated) or a FREE goal (just `title` + due_date,
    # closed manually). The metric fields are nullable so a free goal needs none.
    title = models.CharField(
        max_length=200, blank=True, default="",
        help_text="Free-text objective (required for a goal without a metric).",
    )
    template = models.ForeignKey(
        ExamTemplate, on_delete=models.PROTECT, related_name="goals",
        null=True, blank=True,
    )
    field_key = models.CharField(
        max_length=80, blank=True, default="",
        help_text="The key from template.config_schema['fields'][].key to evaluate.",
    )
    operator = models.CharField(max_length=2, choices=GoalOperator.choices, blank=True, default="")
    target_value = models.FloatField(null=True, blank=True)
    due_date = models.DateField()
    notes = models.TextField(blank=True)

    status = models.CharField(
        max_length=12,
        choices=GoalStatus.choices,
        default=GoalStatus.ACTIVE,
    )
    last_value = models.FloatField(
        null=True, blank=True,
        help_text="The player's value at the last evaluation. Null if no reading existed.",
    )
    evaluated_at = models.DateTimeField(null=True, blank=True)
    warn_days_before = models.PositiveIntegerField(
        null=True, blank=True, default=7,
        help_text=(
            "Fire a pre-deadline warning alert when due_date is within this "
            "many days AND the goal isn't currently met. Leave blank / 0 "
            "to disable warnings for this goal. Default: 7."
        ),
    )

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="created_goals",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-due_date", "-created_at")
        indexes = [
            models.Index(fields=["status", "due_date"]),
            models.Index(fields=["player", "status"]),
        ]

    @property
    def is_metric_goal(self) -> bool:
        """A metric goal has the full (template, field_key, operator,
        target_value) set and is auto-evaluated; otherwise it's a free goal
        (title + due_date, closed manually)."""
        return bool(
            self.template_id and self.field_key and self.operator
            and self.target_value is not None
        )

    def clean(self):
        from django.core.exceptions import ValidationError
        if self.is_metric_goal:
            return  # complete metric goal — fine
        # Not a complete metric goal → must be a valid free goal.
        partial = any([self.template_id, self.field_key, self.operator,
                       self.target_value is not None])
        if partial:
            raise ValidationError(
                "Un objetivo con métrica requiere examen, campo, operador y "
                "valor objetivo completos; uno libre no debe tener ninguno."
            )
        if not (self.title or "").strip():
            raise ValidationError(
                "Un objetivo libre (sin métrica) requiere un título."
            )

    def __str__(self) -> str:
        if self.is_metric_goal:
            return (
                f"{self.player} · {self.field_key} {self.operator} "
                f"{self.target_value} by {self.due_date} ({self.get_status_display()})"
            )
        return f"{self.player} · {self.title} by {self.due_date} ({self.get_status_display()})"


class AlertSeverity(models.TextChoices):
    INFO = "info", "Info"
    WARNING = "warning", "Advertencia"
    CRITICAL = "critical", "Crítico"


class AlertStatus(models.TextChoices):
    ACTIVE = "active", "Activa"
    DISMISSED = "dismissed", "Descartada"
    RESOLVED = "resolved", "Resuelta"


class AlertSource(models.TextChoices):
    GOAL = "goal", "Objetivo (vencimiento)"
    GOAL_WARNING = "goal_warning", "Objetivo (aviso pre-vencimiento)"
    GOAL_OVERDUE = "goal_overdue", "Objetivo libre vencido (cierre manual)"
    THRESHOLD = "threshold", "Umbral"  # reserved for the alarms engine
    MEDICATION = "medication", "Medicación (WADA)"
    TRAINING_LOAD = "training_load", "Carga de entrenamiento"
    MOLESTIA = "molestia", "Molestia (check-in)"
    ACWR = "acwr", "ACWR (agudo:crónico)"
    MANUAL = "manual", "Manual (creada por el staff)"


class Alert(models.Model):
    """A per-player notification raised by the evaluator engine.

    `source_type` + `source_id` is a polymorphic pointer back to whatever
    raised the alert (a Goal today; a Threshold rule tomorrow).
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    player = models.ForeignKey(Player, on_delete=models.CASCADE, related_name="alerts")
    source_type = models.CharField(max_length=20, choices=AlertSource.choices)
    source_id = models.UUIDField(
        null=True, blank=True,
        help_text=(
            "UUID of the source row (Goal.id, Threshold.id, …). Null for "
            "manually-created alerts, which have no source row."
        ),
    )
    severity = models.CharField(
        max_length=10, choices=AlertSeverity.choices, default=AlertSeverity.WARNING
    )
    status = models.CharField(
        max_length=10, choices=AlertStatus.choices, default=AlertStatus.ACTIVE
    )
    message = models.TextField()
    fired_at = models.DateTimeField(auto_now_add=True)
    last_fired_at = models.DateTimeField(
        null=True, blank=True,
        help_text=(
            "Most-recent firing of the source rule. Equal to `fired_at` for "
            "single-fire alerts (goals); refreshed each time a threshold rule "
            "re-triggers while the alert is still active."
        ),
    )
    source_recorded_at = models.DateTimeField(
        null=True, blank=True,
        help_text=(
            "recorded_at of the reading that fired this alert (the structured "
            "'dato del …' date, not just embedded in the message). Null for "
            "goal-lifecycle alerts. Drives the freshness badge + GPS 72h sweep."
        ),
    )
    trigger_count = models.PositiveIntegerField(
        default=1,
        help_text=(
            "How many times the source rule has triggered since this alert was "
            "raised. Resets to 1 when a new alert is created (after dismissal)."
        ),
    )
    dismissed_at = models.DateTimeField(null=True, blank=True)
    dismissed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="dismissed_alerts",
    )

    class Meta:
        ordering = ("-fired_at",)
        indexes = [
            models.Index(fields=["player", "status"]),
            models.Index(fields=["source_type", "source_id"]),
        ]

    def __str__(self) -> str:
        return f"[{self.severity}] {self.player} · {self.message[:60]}"


class AlertRuleKind(models.TextChoices):
    BOUND = "bound", "Límite (umbral fijo)"
    VARIATION = "variation", "Variación (% vs. ventana)"
    ZSCORE = "zscore", "Z-score (vs. basal móvil)"
    PCT_MATCH = "pct_match", "% de la demanda de partido"
    BAND = "band", "Banda de referencia (clínica)"


def _validate_alert_window(window: dict) -> None:
    """Shared window validation for the variation / zscore kinds."""
    from django.core.exceptions import ValidationError

    wkind = (window or {}).get("kind")
    if wkind == "last_n":
        n = window.get("n")
        if not isinstance(n, int) or n < 1:
            raise ValidationError({"config": "window.n must be an integer ≥ 1."})
    elif wkind == "timedelta":
        days = window.get("days")
        if not isinstance(days, int) or days < 1:
            raise ValidationError({"config": "window.days must be an integer ≥ 1."})
    else:
        raise ValidationError({"config": "window.kind must be 'last_n' or 'timedelta'."})


class AlertRule(models.Model):
    """A configured rule that raises a threshold-driven Alert when a new
    ExamResult satisfies it.

    Three kinds:
      * `bound` — `config = {"upper": <num>?, "lower": <num>?}`. Either side
        optional; the engine fires when `value > upper` OR `value < lower`.
      * `variation` — `config = {"window": {"kind": "last_n", "n": int} | {"kind": "timedelta", "days": int},
                                 "threshold_pct": <num>?, "threshold_units": <num>?,
                                 "direction": "any"|"increase"|"decrease"}`.
        Engine fetches the matching window of prior readings, computes mean,
        fires when **either** |(value - mean) / mean * 100| ≥ threshold_pct
        OR |value - mean| ≥ threshold_units (respecting the direction
        filter). At least one threshold must be set; both can be set
        together (logical OR).
      * `band` — `config = {}` (empty) or `{"trigger_labels": [str, ...]}`.
        The engine resolves the field's `reference_ranges` to find the
        alert band(s) via `exams.bands.alert_bands()` (reddest-band
        heuristic with explicit overrides). When `trigger_labels` is set,
        only bands whose label appears in the list trigger — overrides
        the heuristic entirely. The rule auto-resolves a previously-fired
        Alert when a newer reading lands outside the alert band(s).

    `category` (nullable) lets you scope a rule to one category — e.g. CK
    threshold of 1500 for adults vs 1000 for U-21. Null means "applies to
    every category that uses this template".

    Field references match the existing pattern (`Goal.field_key`,
    `WidgetDataSource.field_keys`): a string validated against the
    template's `config_schema['fields']` in `clean()`. NOT an FK to
    `TemplateField` because those rows get regenerated on every admin save.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    template = models.ForeignKey(
        "exams.ExamTemplate", on_delete=models.CASCADE, related_name="alert_rules",
    )
    field_key = models.CharField(
        max_length=80,
        help_text="Key from the template's config_schema fields. Must be numeric or calculated.",
    )
    category = models.ForeignKey(
        "core.Category", on_delete=models.CASCADE, null=True, blank=True,
        related_name="alert_rules",
        help_text="Restrict to one category. Empty = applies to every category that uses this template.",
    )
    scope = models.JSONField(
        default=dict, blank=True,
        help_text=(
            'Optional context filters (all lists; empty = no filter): '
            '{"session_types": ["entrenamiento", ...], "roles": ["Lateral", ...], '
            '"microcycle_days": ["MD-1", "MD", ...]}. roles match Position.role; '
            'session_types match the GPS tipo_sesion / event type; microcycle_days '
            'match the result md_label.'
        ),
    )
    kind = models.CharField(max_length=12, choices=AlertRuleKind.choices)
    config = models.JSONField(
        default=dict,
        blank=True,
        help_text=(
            'bound: {"upper": float?, "lower": float?}. '
            'variation: {"window": {"kind":"last_n","n":int} or {"kind":"timedelta","days":int}, '
            '"threshold_pct": float?, "threshold_units": float?, '
            '"direction": "any"|"increase"|"decrease"} — at least one threshold required. '
            'band: {} (auto-detect alert band via color heuristic) or '
            '{"trigger_labels": ["Elevado", ...]} to fire on specific bands. '
            'Optional "ranges": same shape as the field\'s reference_ranges, '
            'carrying the RULE\'s own thresholds. Es lo que hace posible tener '
            'umbrales por categoria: el club mide el mismo test con bandas '
            'distintas por edad. Sin "ranges" se usan las del campo, asi que '
            'las reglas existentes no cambian.'
        ),
    )
    severity = models.CharField(
        max_length=10, choices=AlertSeverity.choices, default=AlertSeverity.WARNING,
    )
    message_template = models.CharField(
        max_length=300, blank=True,
        help_text=(
            "Plantilla del mensaje. Placeholders: {value}, {field_label}, "
            "{upper}, {lower}, {baseline}, {pct_change}, {direction}, "
            "{window_desc}. Si está vacío, se autogenera."
        ),
    )
    expires_after_days = models.PositiveSmallIntegerField(
        null=True, blank=True,
        help_text=(
            "Días que la alerta sigue visible desde que (re)disparó: con 2, una "
            "alerta de hoy aparece hoy y mañana, y pasado mañana se resuelve sola. "
            "Vacío = 2 (por defecto). 0 = no caduca. Si la condición vuelve a "
            "cumplirse mientras está activa, el plazo se reinicia."
        ),
    )
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="created_alert_rules",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("template__name", "field_key", "kind")
        indexes = [
            models.Index(fields=["template", "is_active"]),
        ]

    def clean(self) -> None:
        from django.core.exceptions import ValidationError

        # field_key must exist in the template's config_schema.
        if self.template_id and self.field_key:
            schema = self.template.config_schema or {}
            fields = schema.get("fields") or []
            target = next(
                (f for f in fields
                 if isinstance(f, dict) and f.get("key") == self.field_key),
                None,
            )
            if target is None:
                valid = sorted(
                    f.get("key") for f in fields
                    if isinstance(f, dict) and f.get("key")
                )
                raise ValidationError({
                    "field_key": (
                        f"Unknown field on template '{self.template.name}'. "
                        f"Available: {', '.join(valid) or '(none)'}"
                    )
                })
            if target.get("type") not in {"number", "calculated"}:
                raise ValidationError({
                    "field_key": (
                        f"Alert rules only apply to numeric/calculated fields; "
                        f"'{self.field_key}' is type '{target.get('type')}'."
                    )
                })

        # Category and template must share a club; the category should opt in.
        if self.category_id and self.template_id:
            if self.category.club_id != self.template.department.club_id:
                raise ValidationError({
                    "category": "Category and template must belong to the same club."
                })
            if not self.template.applicable_categories.filter(pk=self.category_id).exists():
                raise ValidationError({
                    "category": (
                        f"Template '{self.template.name}' is not applicable to "
                        f"category '{self.category.name}'."
                    )
                })

        # Per-kind config validation.
        cfg = self.config or {}
        if self.kind == AlertRuleKind.BOUND:
            # Optional per-línea band map (§1.2): {rol: {upper?, lower?}}.
            by_role = cfg.get("by_role")
            if by_role is not None:
                if not isinstance(by_role, dict) or not by_role:
                    raise ValidationError({"config": "bound.by_role must be a non-empty object {rol: {upper?, lower?}}."})
                for role, band in by_role.items():
                    if not isinstance(band, dict):
                        raise ValidationError({"config": f"bound.by_role['{role}'] must be an object with 'upper'/'lower'."})
                    bu, bl = band.get("upper"), band.get("lower")
                    if bu is None and bl is None:
                        raise ValidationError({"config": f"bound.by_role['{role}'] needs at least one of 'upper'/'lower'."})
                    for k in ("upper", "lower"):
                        v = band.get(k)
                        if v is not None:
                            try:
                                float(v)
                            except (TypeError, ValueError):
                                raise ValidationError({"config": f"bound.by_role['{role}'].{k} must be numeric."})
                    if bu is not None and bl is not None and float(bu) <= float(bl):
                        raise ValidationError({"config": f"bound.by_role['{role}']: 'upper' must be greater than 'lower'."})
            upper = cfg.get("upper")
            lower = cfg.get("lower")
            if upper is None and lower is None and not by_role:
                raise ValidationError({"config": "bound rule requires at least one of 'upper', 'lower', or a 'by_role' map."})
            for k in ("upper", "lower"):
                v = cfg.get(k)
                if v is not None:
                    try:
                        float(v)
                    except (TypeError, ValueError):
                        raise ValidationError({"config": f"'{k}' must be numeric."})
            if upper is not None and lower is not None and float(upper) <= float(lower):
                raise ValidationError({"config": "'upper' must be greater than 'lower'."})

        elif self.kind in (AlertRuleKind.VARIATION, AlertRuleKind.ZSCORE):
            _validate_alert_window(cfg.get("window") or {})
            method = cfg.get("method", "moving_avg")
            if method not in {"moving_avg", "ewma"}:
                raise ValidationError({"config": "method must be 'moving_avg' or 'ewma'."})
            direction = cfg.get("direction", "any")
            if direction not in {"any", "increase", "decrease"}:
                raise ValidationError({"config": "direction must be 'any', 'increase', or 'decrease'."})
            if self.kind == AlertRuleKind.VARIATION:
                pct = cfg.get("threshold_pct")
                units = cfg.get("threshold_units")
                if pct is None and units is None:
                    raise ValidationError({"config": "variation requires at least one of 'threshold_pct' or 'threshold_units'."})
                for label, raw in (("threshold_pct", pct), ("threshold_units", units)):
                    if raw is None:
                        continue
                    try:
                        n = float(raw)
                    except (TypeError, ValueError):
                        raise ValidationError({"config": f"variation.{label} must be numeric."})
                    if n <= 0:
                        raise ValidationError({"config": f"variation.{label} must be > 0."})
            else:  # ZSCORE — deviation vs. the player's own rolling basal
                tz = cfg.get("threshold_z")
                if tz is None:
                    raise ValidationError({"config": "zscore requires 'threshold_z'."})
                try:
                    tzf = float(tz)
                except (TypeError, ValueError):
                    raise ValidationError({"config": "zscore.threshold_z must be numeric."})
                if tzf <= 0:
                    raise ValidationError({"config": "zscore.threshold_z must be > 0."})

        elif self.kind == AlertRuleKind.PCT_MATCH:
            # value as a % of the player's own match-demand reference (§1.2).
            ru = cfg.get("ratio_upper")
            rl = cfg.get("ratio_lower")
            if ru is None and rl is None:
                raise ValidationError({"config": "pct_match requires 'ratio_upper' and/or 'ratio_lower'."})
            for label, raw in (("ratio_upper", ru), ("ratio_lower", rl)):
                if raw is None:
                    continue
                try:
                    rf = float(raw)
                except (TypeError, ValueError):
                    raise ValidationError({"config": f"pct_match.{label} must be numeric."})
                if rf <= 0:
                    raise ValidationError({"config": f"pct_match.{label} must be > 0."})

        elif self.kind == AlertRuleKind.BAND:
            # The only configurable knob is an optional list of band labels
            # that override the reddest-band heuristic. Empty config = use
            # heuristic, which is the common case.
            labels = cfg.get("trigger_labels")
            if labels is not None:
                if not isinstance(labels, list) or not all(
                    isinstance(x, str) and x for x in labels
                ):
                    raise ValidationError({
                        "config": (
                            "band.trigger_labels must be a list of non-empty "
                            "band labels (e.g. [\"Elevado\"])."
                        )
                    })
            # Bandas propias de la regla: mismo shape que
            # `TemplateField.reference_ranges`, validado con el MISMO código —
            # si divergieran, una banda válida en un lado sería inválida en el
            # otro y nadie sabría cuál manda.
            own = cfg.get("ranges")
            if own is not None:
                from exams.models import TemplateField

                probe = TemplateField(
                    key=self.field_key or "x", label="x",
                    type=TemplateField.TYPE_NUMBER, reference_ranges=own,
                )
                probe._validate_reference_ranges()

            # Also surface the upfront error if the bound field has no
            # reference_ranges configured — otherwise the rule would silently
            # never fire and confuse the admin. Con `ranges` propias no aplica:
            # la regla trae sus umbrales y no depende del campo.
            if self.template_id and self.field_key and not own:
                schema = self.template.config_schema or {}
                for f in schema.get("fields", []) or []:
                    if isinstance(f, dict) and f.get("key") == self.field_key:
                        if not (f.get("reference_ranges") or []):
                            raise ValidationError({
                                "field_key": (
                                    f"Field '{self.field_key}' has no "
                                    "reference_ranges configured — band "
                                    "rules require them. Add ranges on the "
                                    "template, or use a bound rule instead."
                                )
                            })
                        break

        # Scope (optional, all kinds): restrict which results the rule sees.
        scope = self.scope or {}
        for key in ("session_types", "roles", "microcycle_days"):
            v = scope.get(key)
            if v is not None and (
                not isinstance(v, list) or not all(isinstance(x, str) and x for x in v)
            ):
                raise ValidationError({"scope": f"scope.{key} must be a list of non-empty strings."})

    def __str__(self) -> str:
        scope = self.category.name if self.category_id else "(all categories)"
        return f"{self.template.name}.{self.field_key} · {self.get_kind_display()} · {scope}"
