"""Planificación kinésica — ver PLAN_PLANIFICACION_KINE.md.

Lo que Control de carga es para la carga física, esto es para el trabajo del
staff kinésico: cada área (gimnasio, clínica, masoterapia, podología…)
planifica la semana de cada jugador con actividades del maestro del club, con
su prescripción (series × reps × carga, o tiempo), y registra cuánto se hizo.

Unidad: la SEMANA (lunes–domingo) de una categoría. Sus días llevan la
etiqueta MD calculada desde los partidos — el Primer Equipo no tiene
microciclos de carga, así que la semana kinésica no depende de ellos.
"""
from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models

from core.models import Category, Club, Department, Player


class KineArea(models.Model):
    """Gimnasio, Clínica, Cancha, Recuperación, Masoterapia, Podología…

    Configurable por club. `responsables` planifican y marcan el área; si no
    hay ninguno, la planifica quien tenga acceso a su `department`. La
    coordinación kinésica (permiso `coordinate`) ve y edita todas."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    club = models.ForeignKey(Club, on_delete=models.CASCADE, related_name="kine_areas")
    name = models.CharField(max_length=60)
    color = models.CharField(max_length=9, default="#4f46e5")
    department = models.ForeignKey(Department, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="kine_areas")
    responsables = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True,
                                          related_name="kine_areas")
    sort_order = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("sort_order", "name")
        constraints = [models.UniqueConstraint(fields=["club", "name"], name="kine_area_unique_name")]

    def __str__(self) -> str:
        return self.name


class KineActivity(models.Model):
    """Una entrada del maestro de ejercicios y tratamientos del club."""

    KIND_SERIES = "series"
    KIND_TIME = "tiempo"
    KIND_TASK = "tarea"
    KIND_CHOICES = [
        (KIND_SERIES, "Series × repeticiones"),
        (KIND_TIME, "Tiempo"),
        (KIND_TASK, "Tarea (hecho / no hecho)"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    club = models.ForeignKey(Club, on_delete=models.CASCADE, related_name="kine_activities")
    name = models.CharField(max_length=120)
    areas = models.ManyToManyField(KineArea, related_name="activities")
    kind = models.CharField(max_length=8, choices=KIND_CHOICES, default=KIND_SERIES)
    category = models.CharField(max_length=60, blank=True,
                                help_text="Agrupa el maestro: «Fuerza tren inferior», «Pliometría»…")
    region = models.CharField(max_length=80, blank=True)
    tags = models.JSONField(default=list, blank=True)
    # Prescripción por defecto (se puede cambiar al planificar).
    sets = models.PositiveSmallIntegerField(null=True, blank=True)
    reps = models.CharField(max_length=20, blank=True, help_text='Número, rango "8-10" o tiempo "30″".')
    duration_min = models.DecimalField(max_digits=6, decimal_places=1, null=True, blank=True)
    load = models.DecimalField(max_digits=7, decimal_places=2, null=True, blank=True)
    load_unit = models.CharField(max_length=24, blank=True)
    load_text = models.CharField(max_length=60, blank=True, help_text='Carga en texto: "Banda morada".')
    rest_sec = models.PositiveSmallIntegerField(null=True, blank=True)
    equipment = models.CharField(max_length=160, blank=True)
    instructions = models.TextField(blank=True)
    media_url = models.URLField(max_length=500, blank=True)
    easier = models.CharField(max_length=160, blank=True)
    harder = models.CharField(max_length=160, blank=True)
    notes = models.TextField(blank=True)
    # Desactivar, no borrar: un ejercicio usado en planes antiguos debe seguir
    # leyéndose en ellos.
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("name",)
        verbose_name_plural = "kine activities"
        constraints = [models.UniqueConstraint(fields=["club", "name"], name="kine_activity_unique_name")]

    def __str__(self) -> str:
        return self.name


class KineProtocol(models.Model):
    """Plantilla: lista ordenada de actividades con su prescripción.
    "Prevención isquios", "Recuperación MD+1"…"""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    club = models.ForeignKey(Club, on_delete=models.CASCADE, related_name="kine_protocols")
    area = models.ForeignKey(KineArea, on_delete=models.PROTECT, related_name="protocols")
    name = models.CharField(max_length=120)
    objective = models.CharField(max_length=300, blank=True)
    when = models.CharField(max_length=200, blank=True, help_text="Cuándo se aplica (MD-3, post-partido…).")
    audience = models.CharField(max_length=200, blank=True, help_text="A quién se aplica.")
    progression = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("name",)
        constraints = [models.UniqueConstraint(fields=["club", "name"], name="kine_protocol_unique_name")]

    def __str__(self) -> str:
        return self.name


class Prescription(models.Model):
    """Campos de prescripción compartidos por el ítem de protocolo y el de tarea."""

    sets = models.PositiveSmallIntegerField(null=True, blank=True)
    reps = models.CharField(max_length=20, blank=True)
    duration_min = models.DecimalField(max_digits=6, decimal_places=1, null=True, blank=True)
    load = models.DecimalField(max_digits=7, decimal_places=2, null=True, blank=True)
    load_unit = models.CharField(max_length=24, blank=True)
    rest_sec = models.PositiveSmallIntegerField(null=True, blank=True)
    instructions = models.CharField(max_length=300, blank=True)
    # Carga como la escribe el staff cuando no es un número: "Banda morada",
    # "40-50-60-70", "RPE 8", "60 cms". Se muestra en vez de `load` si existe.
    load_text = models.CharField(max_length=60, blank=True)
    # Bloque / superserie: "A1", "A2", "B1"… Vacío = sin agrupar.
    block = models.CharField(max_length=8, blank=True)

    class Meta:
        abstract = True


class KineProtocolItem(Prescription):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    protocol = models.ForeignKey(KineProtocol, on_delete=models.CASCADE, related_name="items")
    activity = models.ForeignKey(KineActivity, on_delete=models.PROTECT, related_name="+")
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ("order",)


class KineWeek(models.Model):
    """La semana kinésica de una categoría (lunes a domingo)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    category = models.ForeignKey(Category, on_delete=models.CASCADE, related_name="kine_weeks")
    start_date = models.DateField(help_text="Lunes de la semana.")
    # El objetivo de la semana de la categoría (encabezado de «Plan semana»).
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                   null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-start_date",)
        constraints = [models.UniqueConstraint(fields=["category", "start_date"], name="kine_week_unique")]
        permissions = [
            ("coordinate", "Coordinación kinésica: ver y editar todas las áreas, maestro y protocolos"),
        ]

    def __str__(self) -> str:
        return f"{self.category} · semana {self.start_date}"


class KineTask(models.Model):
    """El trabajo planificado de un jugador, un día, en un área."""

    STATUS_PLANNED = "planned"
    STATUS_DONE = "done"
    STATUS_PARTIAL = "partial"
    STATUS_NOT_DONE = "not_done"
    STATUS_CHOICES = [
        (STATUS_PLANNED, "Planificada"),
        (STATUS_DONE, "Realizada"),
        (STATUS_PARTIAL, "Parcial"),
        (STATUS_NOT_DONE, "No realizada"),
    ]
    REASONS = ["Lesión / molestia", "No se presentó", "Falta de tiempo", "Decisión médica",
               "Decisión del cuerpo técnico", "Otro"]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    week = models.ForeignKey(KineWeek, on_delete=models.CASCADE, related_name="tasks")
    date = models.DateField(db_index=True)
    player = models.ForeignKey(Player, on_delete=models.CASCADE, related_name="kine_tasks")
    area = models.ForeignKey(KineArea, on_delete=models.PROTECT, related_name="tasks")
    # Momento dentro de la sesión, para un área que se repite (U. de Chile:
    # "Clínica (Pre-Sesión)" y "Clínica (Post-Sesión)"). Vacío = el área sola.
    STAGE_PRE = "pre"
    STAGE_POST = "post"
    STAGE_CHOICES = [(STAGE_PRE, "Pre-Sesión"), (STAGE_POST, "Post-Sesión")]
    stage = models.CharField(max_length=4, choices=STAGE_CHOICES, blank=True)
    session = models.ForeignKey("KineSession", on_delete=models.CASCADE, null=True, blank=True,
                                related_name="tasks")
    responsable = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                    null=True, blank=True, related_name="kine_tasks")
    objective = models.CharField(max_length=300, blank=True)
    protocol = models.ForeignKey(KineProtocol, on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name="+")
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=STATUS_PLANNED)
    reason = models.CharField(max_length=60, blank=True)
    comment = models.TextField(blank=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                    null=True, blank=True, related_name="+")
    recorded_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                   null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("date", "area__sort_order")
        indexes = [models.Index(fields=["player", "date"])]


class KineTaskItem(Prescription):
    """Una actividad dentro de la tarea: lo prescrito y lo realizado."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    task = models.ForeignKey(KineTask, on_delete=models.CASCADE, related_name="items")
    activity = models.ForeignKey(KineActivity, on_delete=models.PROTECT, related_name="+")
    order = models.PositiveSmallIntegerField(default=0)
    # Realizado. `done_reps` = reps por serie, p. ej. [6, 6, 4]. None = sin registro.
    done_reps = models.JSONField(null=True, blank=True)
    done_load = models.DecimalField(max_digits=7, decimal_places=2, null=True, blank=True)
    done_duration_min = models.DecimalField(max_digits=6, decimal_places=1, null=True, blank=True)
    done = models.BooleanField(null=True, blank=True, help_text="Para tipo tarea (y resumen).")
    done_comment = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ("order",)


class KineSession(models.Model):
    """La sesión de un jugador un día: su hoja "Planificación de sesión
    integral". Sus etapas son las `KineTask` que cuelgan de ella (una por área
    y momento), así que también aparecen en la semana y en el cumplimiento."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    player = models.ForeignKey(Player, on_delete=models.CASCADE, related_name="kine_sessions")
    date = models.DateField(db_index=True)
    objective = models.CharField(max_length=300, blank=True, help_text="Objetivo principal.")
    target_rpe = models.PositiveSmallIntegerField(null=True, blank=True)
    progression_criteria = models.TextField(blank=True, help_text="Criterios de progresión / alertas clínicas.")
    post_response = models.TextField(blank=True, help_text="Respuesta post-sesión / comentarios finales.")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                   null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-date", "-created_at")
        indexes = [models.Index(fields=["player", "date"])]

    def __str__(self) -> str:
        return f"{self.player} · sesión {self.date}"


class KineCycle(models.Model):
    """Microciclo de un jugador: un rango de fechas libre (4, 6, 7 días…) con
    su objetivo, sus restricciones para el cuerpo técnico y un plan por día.
    No depende de la semana de la categoría ni de una lesión: si cae dentro
    de una lesión, la bitácora lo muestra (por fechas)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    player = models.ForeignKey(Player, on_delete=models.CASCADE, related_name="kine_cycles")
    start_date = models.DateField(db_index=True)
    end_date = models.DateField()
    title = models.CharField(max_length=80, blank=True, help_text='Opcional, p. ej. "Microciclo 4".')
    phase = models.CharField(max_length=80, blank=True, help_text="Fase actual (Fase I…).")
    rtp_status = models.CharField(max_length=80, blank=True, help_text="Estado plantel (RTP).")
    responsible = models.CharField(max_length=120, blank=True, help_text="Kinesiólogo / área responsable.")
    central_objective = models.TextField(blank=True)
    availability = models.TextField(blank=True, help_text="Disponibilidad y restricciones para el cuerpo técnico.")
    progression_criterion = models.TextField(blank=True, help_text="Criterio de progresión / hito de control.")
    next_projection = models.TextField(blank=True, help_text="Proyección próximo ciclo.")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                   null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-start_date",)

    def __str__(self) -> str:
        return f"{self.player} · microciclo {self.start_date}–{self.end_date}"


class KineCycleDay(models.Model):
    """Un día del microciclo: etiqueta (MD-3, OFR 4…), nivel de carga,
    objetivo, lugar y RPE objetivo."""

    LOAD_HIGH = "alta"
    LOAD_LEVELS = [
        ("alta", "Carga Alta / Intensiva"),
        ("media_alta", "Carga Media-Alta"),
        ("moderada", "Carga Moderada"),
        ("baja", "Carga Baja / Técnica"),
        ("recuperacion", "Recuperación / Descarga"),
        ("evaluacion", "Evaluación / Test"),
        ("descanso", "Descanso"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    cycle = models.ForeignKey(KineCycle, on_delete=models.CASCADE, related_name="days")
    date = models.DateField()
    label = models.CharField(max_length=20, blank=True)
    load_level = models.CharField(max_length=14, choices=LOAD_LEVELS, blank=True)
    objective = models.TextField(blank=True)
    location = models.CharField(max_length=120, blank=True)
    target_rpe = models.PositiveSmallIntegerField(null=True, blank=True)

    class Meta:
        ordering = ("date",)
        constraints = [models.UniqueConstraint(fields=["cycle", "date"], name="kine_cycle_day_unique")]
