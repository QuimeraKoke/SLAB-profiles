"""Sesiones y microciclos por jugador (montado en /api/kine).

Lo que el staff de U. de Chile armaba fuera de SLAB y subía como PDF a la
bitácora de la lesión:

* **Sesión** — "Planificación de sesión integral": un jugador, un día, en
  etapas (Clínica Pre-Sesión · Gimnasio · Cancha · Clínica Post-Sesión). Cada
  etapa es una `KineTask` del área, así que aparece también en la semana, se
  registra igual y cuenta en el cumplimiento.
* **Microciclo** — "Planificación ejecutiva de microciclo": un jugador, un
  rango de fechas libre, con un plan por día (etiqueta, carga, objetivo, RPE).

Ninguno exige una lesión. Si cae dentro de una, la bitácora de esa lesión lo
muestra junto al GPS de esos días (`/episode/{id}/kine`), calculado por fechas.

Permisos: LEER lo puede cualquiera que vea al jugador (el médico que abre la
lesión tiene que verlo). PLANIFICAR, quien planifica el área de cada etapa
(`editable_area_ids`); el microciclo y los campos de la sesión, quien planifica
alguna área.
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID

from django.db import transaction
from django.utils import timezone
from ninja import Router, Schema
from ninja.errors import HttpError

from api.scoping import get_membership

from .api import (TaskItemIn, _check_items, _club, _parse_day, _responsable, _week, editable_area_ids,
                  stage_label, task_out)
from .models import KineArea, KineCycle, KineCycleDay, KineSession, KineTask, KineTaskItem

router = Router(tags=["planificacion-kine"])

GPS_SLUGS = ("gps_sesion", "gps_partido")
# Lo que se muestra por día; se suma si hay más de una sesión ese día.
GPS_SUM = ("tot_dur", "tot_dist", "hsr", "sprint_dist", "acc_dec", "player_load")
GPS_MAX = ("max_vel",)
MAX_CYCLE_DAYS = 21


# ── contexto ────────────────────────────────────────────────────────────────

def _player(request, club, player_id):
    from api.scoping import scope_players
    from core.models import Player

    p = (scope_players(Player.objects.filter(category__club=club), get_membership(request.user))
         .select_related("category").filter(pk=player_id).first())
    if p is None:
        raise HttpError(404, "Jugador no encontrado.")
    return p


def _pname(p) -> str:
    return f"{p.first_name} {p.last_name}".strip()


def _today() -> date:
    from core.localtime import local_tz

    return timezone.now().astimezone(local_tz()).date()


def _episode_span(ep) -> tuple[date | None, date | None]:
    """Inicio y alta en el DÍA DE CHILE — como los muestra la ficha de la
    lesión (una lesión cargada a las 22:51 del 17/10 es del 17, no del 18)."""
    from core.localtime import local_date
    from exams.models import Episode

    inicio = local_date(ep.started_at) if ep.started_at else None
    alta = local_date(ep.ended_at) if ep.ended_at and ep.status == Episode.STATUS_CLOSED else None
    return inicio, alta


def _injuries(player, lo: date, hi: date) -> list[dict]:
    """Lesiones del jugador que se cruzan con [lo, hi]: diagnóstico, inicio,
    etapa. El "día N" se calcula desde `inicio` para cada fecha."""
    from exams.episode_lifecycle import stage_label as ep_stage
    from exams.models import Episode

    eps = list(Episode.objects.filter(player=player, template__slug="lesiones")
               .select_related("template", "player").order_by("started_at"))
    out = []
    for ep in eps:
        inicio, alta = _episode_span(ep)
        fin = alta or _today()
        if inicio is None or inicio > hi or fin < lo:
            continue
        out.append({"episode_id": str(ep.id), "title": ep.title or "Lesión", "inicio": inicio.isoformat(),
                    "alta": alta.isoformat() if alta else None,
                    "stage": ep_stage(ep.template, ep.stage) if ep.stage else "", "open": ep.status == Episode.STATUS_OPEN})
    return out


def _day_n(injuries: list[dict], d: date) -> dict | None:
    """"Día 24 (Sem. 4)" de la lesión vigente en `d` (la más reciente)."""
    for inj in reversed(injuries):
        inicio = date.fromisoformat(inj["inicio"])
        if inicio <= d and (not inj["alta"] or d <= date.fromisoformat(inj["alta"])):
            n = (d - inicio).days
            return {"episode_id": inj["episode_id"], "day": n, "week": n // 7 + 1}
    return None


def _gps_by_day(player, lo: date, hi: date) -> dict[str, dict]:
    from core.localtime import local_date
    from exams.models import ExamResult

    out: dict[str, dict] = {}
    rows = (ExamResult.objects.filter(player=player, template__slug__in=GPS_SLUGS,
                                      recorded_at__date__gte=lo - timedelta(days=1),
                                      recorded_at__date__lte=hi + timedelta(days=1))
            .values_list("recorded_at", "template__slug", "result_data"))
    for at, slug, data in rows:
        d = local_date(at)
        if d < lo or d > hi:
            continue
        g = out.setdefault(d.isoformat(), {"match": False, "sessions": 0})
        g["sessions"] += 1
        g["match"] = g["match"] or slug == "gps_partido"
        data = data or {}
        for k in GPS_SUM:
            v = data.get(k)
            if isinstance(v, (int, float)):
                g[k] = round((g.get(k) or 0) + v, 1)
        for k in GPS_MAX:
            v = data.get(k)
            if isinstance(v, (int, float)):
                g[k] = max(g.get(k) or 0, v)
    return out


def _can_plan(request, club) -> set:
    areas = editable_area_ids(request.user, club)
    if not areas:
        raise HttpError(403, "No planificas ninguna área kinésica.")
    return areas


# ── sesiones ────────────────────────────────────────────────────────────────

class StageIn(Schema):
    area_id: UUID
    stage: str = ""
    objective: str = ""
    responsable_id: int | None = None
    items: list[TaskItemIn] = []


class SessionIn(Schema):
    player_id: UUID
    date: str
    objective: str = ""
    target_rpe: int | None = None
    progression_criteria: str = ""
    post_response: str = ""
    stages: list[StageIn] = []


def _stage_key(t) -> tuple:
    """Orden de la hoja: Pre-Sesión primero, Post-Sesión al final y el resto
    por el orden de las áreas."""
    return ({"pre": 0, "post": 2}.get(t.stage, 1), t.area.sort_order, t.area.name)


def session_out(s: KineSession, request, club, *, full: bool = True) -> dict:
    tasks = sorted(s.tasks.select_related("area", "protocol", "responsable").all(), key=_stage_key)
    editable = editable_area_ids(request.user, club)
    out = {
        "id": str(s.id), "date": s.date.isoformat(), "player_id": str(s.player_id),
        "objective": s.objective, "target_rpe": s.target_rpe,
        "progression_criteria": s.progression_criteria, "post_response": s.post_response,
        "created_by": (s.created_by.get_full_name() or s.created_by.username) if s.created_by_id else None,
        "stages": [{**task_out(t), "editable": t.area_id in editable} for t in tasks] if full else
                  [{"id": str(t.id), "label": stage_label(t.area.name, t.stage), "color": t.area.color,
                    "status": t.status, "items": t.items.count()} for t in tasks],
    }
    if full:
        p = s.player
        injuries = _injuries(p, s.date, s.date)
        cycle = (KineCycle.objects.filter(player=p, start_date__lte=s.date, end_date__gte=s.date)
                 .order_by("-start_date").first())
        day = cycle.days.filter(date=s.date).first() if cycle else None
        same_day = (KineSession.objects.filter(player=p, date=s.date).exclude(pk=s.pk).values_list("id", flat=True))
        out.update({
            "player": {"id": str(p.id), "name": _pname(p), "category_id": str(p.category_id)},
            "injuries": injuries, "injury_day": _day_n(injuries, s.date),
            "cycle": ({"id": str(cycle.id), "title": cycle.title, "start_date": cycle.start_date.isoformat(),
                       "end_date": cycle.end_date.isoformat(),
                       "number_in_cycle": KineSession.objects.filter(
                           player=p, date__gte=cycle.start_date, date__lte=s.date).count(),
                       "day": _cycle_day_out(day) if day else None} if cycle else None),
            "gps": _gps_by_day(p, s.date, s.date).get(s.date.isoformat()),
            "other_sessions_same_day": [str(x) for x in same_day],
            "can_edit": bool(editable),
        })
    return out


def _session(request, club, session_id) -> KineSession:
    s = KineSession.objects.filter(pk=session_id, player__category__club=club).select_related(
        "player__category", "created_by").first()
    if s is None:
        raise HttpError(404, "Sesión no encontrada.")
    _player(request, club, s.player_id)  # alcance del usuario
    return s


def _save_stages(request, club, s: KineSession, stages: list[StageIn], areas_ok: set) -> None:
    """Reemplaza las etapas que el usuario planifica; las de otras áreas
    quedan como están. Lo ya registrado se conserva por ejercicio."""
    by_key = {(t.area_id, t.stage): t for t in s.tasks.all()}
    seen = set()
    week = _week(s.player.category, s.date - timedelta(days=s.date.weekday()), request.user)
    areas = {a.id: a for a in KineArea.objects.filter(club=club, pk__in=[x.area_id for x in stages])}
    for st in stages:
        stage = st.stage if st.stage in ("pre", "post") else ""
        key = (st.area_id, stage)
        if key in seen:
            raise HttpError(400, "Hay dos etapas iguales en la sesión.")
        seen.add(key)
        area = areas.get(st.area_id)
        if area is None:
            raise HttpError(400, "Área inválida.")
        t = by_key.get(key)
        if st.area_id not in areas_ok:
            if t is None:
                raise HttpError(403, f"No planificas {area.name}.")
            continue  # etapa de otra área: no se toca
        if not st.items:
            raise HttpError(400, f"{stage_label(area.name, stage)}: agrega al menos un ejercicio o quita la etapa.")
        acts = _check_items(club, st.items)
        resp = _responsable(club, st.responsable_id) if st.responsable_id else (t.responsable if t else request.user)
        done = {}
        if t is None:
            t = KineTask.objects.create(week=week, date=s.date, player=s.player, area=area, stage=stage,
                                        session=s, objective=st.objective[:300], responsable=resp,
                                        created_by=request.user)
        else:
            done = {it.activity_id: it for it in t.items.all()}
            t.objective, t.responsable = st.objective[:300], resp
            t.save()
            t.items.all().delete()
        for n, it in enumerate(st.items):
            prev = done.get(it.activity_id)
            KineTaskItem.objects.create(
                task=t, activity=acts[it.activity_id], order=n, **it.dict(exclude={"activity_id"}),
                done_reps=prev.done_reps if prev else None, done=prev.done if prev else None,
                done_load=prev.done_load if prev else None,
                done_duration_min=prev.done_duration_min if prev else None,
                done_comment=prev.done_comment if prev else "")
    for key, t in by_key.items():
        if key not in seen and t.area_id in areas_ok:
            t.delete()


def _session_fields(s: KineSession, p: SessionIn) -> None:
    if p.target_rpe is not None and not 0 <= p.target_rpe <= 10:
        raise HttpError(400, "El RPE objetivo va de 0 a 10.")
    s.objective = p.objective.strip()[:300]
    s.target_rpe = p.target_rpe
    s.progression_criteria = p.progression_criteria.strip()
    s.post_response = p.post_response.strip()


@router.get("/player/{uuid:player_id}/sessions")
def player_sessions(request, player_id: UUID, desde: str = "", hasta: str = "", club_id: UUID | None = None):
    club = _club(request, club_id)
    p = _player(request, club, player_id)
    today = _today()
    lo = _parse_day(desde) if desde else today - timedelta(days=60)
    hi = _parse_day(hasta) if hasta else today + timedelta(days=30)
    qs = KineSession.objects.filter(player=p, date__gte=lo, date__lte=hi).select_related("player", "created_by")
    return {"sessions": [session_out(s, request, club, full=False) for s in qs.order_by("-date", "-created_at")],
            "can_edit": bool(editable_area_ids(request.user, club))}


@router.get("/sessions/{uuid:session_id}")
def get_session(request, session_id: UUID, club_id: UUID | None = None):
    club = _club(request, club_id)
    return session_out(_session(request, club, session_id), request, club)


@router.post("/sessions")
def create_session(request, payload: SessionIn, club_id: UUID | None = None):
    club = _club(request, club_id)
    areas_ok = _can_plan(request, club)
    p = _player(request, club, payload.player_id)
    if not payload.stages:
        raise HttpError(400, "Agrega al menos una etapa.")
    with transaction.atomic():
        s = KineSession(player=p, date=_parse_day(payload.date), created_by=request.user)
        _session_fields(s, payload)
        s.save()
        _save_stages(request, club, s, payload.stages, areas_ok)
    return session_out(s, request, club)


@router.put("/sessions/{uuid:session_id}")
def update_session(request, session_id: UUID, payload: SessionIn, club_id: UUID | None = None):
    club = _club(request, club_id)
    areas_ok = _can_plan(request, club)
    s = _session(request, club, session_id)
    new_date = _parse_day(payload.date)
    with transaction.atomic():
        if new_date != s.date:
            if s.tasks.exclude(area_id__in=areas_ok).exists():
                raise HttpError(403, "La sesión tiene etapas de áreas que no planificas: no puedes cambiarle la fecha.")
            s.date = new_date
            week = _week(s.player.category, new_date - timedelta(days=new_date.weekday()), request.user)
            s.tasks.update(date=new_date, week=week)
        _session_fields(s, payload)
        s.save()
        _save_stages(request, club, s, payload.stages, areas_ok)
        if not s.tasks.exists():
            raise HttpError(400, "La sesión necesita al menos una etapa (o elimínala).")
    s.refresh_from_db()
    return session_out(s, request, club)


@router.delete("/sessions/{uuid:session_id}")
def delete_session(request, session_id: UUID, club_id: UUID | None = None):
    club = _club(request, club_id)
    areas_ok = _can_plan(request, club)
    s = _session(request, club, session_id)
    if s.tasks.exclude(area_id__in=areas_ok).exists():
        raise HttpError(403, "La sesión tiene etapas de áreas que no planificas: pídele a la coordinación que la elimine.")
    s.delete()  # arrastra sus tareas (CASCADE)
    return {"deleted": True}


# ── microciclos ─────────────────────────────────────────────────────────────

class CycleDayIn(Schema):
    date: str
    label: str = ""
    load_level: str = ""
    objective: str = ""
    location: str = ""
    target_rpe: int | None = None


class CycleIn(Schema):
    player_id: UUID
    start_date: str
    end_date: str
    title: str = ""
    phase: str = ""
    rtp_status: str = ""
    responsible: str = ""
    central_objective: str = ""
    availability: str = ""
    progression_criterion: str = ""
    next_projection: str = ""
    days: list[CycleDayIn] = []


LOAD_LABELS = dict(KineCycleDay.LOAD_LEVELS)


def _cycle_day_out(d: KineCycleDay) -> dict:
    return {"date": d.date.isoformat(), "label": d.label, "load_level": d.load_level,
            "load_label": LOAD_LABELS.get(d.load_level, ""), "objective": d.objective,
            "location": d.location, "target_rpe": d.target_rpe}


def cycle_out(c: KineCycle, request, club, *, full: bool = True) -> dict:
    days = list(c.days.all())
    rpes = [d.target_rpe for d in days if d.target_rpe is not None]
    active = [d for d in days if d.load_level != "descanso"]
    out = {
        "id": str(c.id), "player_id": str(c.player_id), "title": c.title,
        "start_date": c.start_date.isoformat(), "end_date": c.end_date.isoformat(),
        "length": (c.end_date - c.start_date).days + 1,
        "central_objective": c.central_objective, "rpe_avg": round(sum(rpes) / len(rpes), 1) if rpes else None,
        "active_days": len(active),
    }
    if not full:
        return out
    p = c.player
    injuries = _injuries(p, c.start_date, c.end_date)
    sessions = (KineSession.objects.filter(player=p, date__gte=c.start_date, date__lte=c.end_date)
                .prefetch_related("tasks__area").order_by("date", "created_at"))
    by_day: dict[str, list] = {}
    for s in sessions:
        by_day.setdefault(s.date.isoformat(), []).append(
            {"id": str(s.id), "objective": s.objective, "target_rpe": s.target_rpe,
             "statuses": [t.status for t in s.tasks.all()]})
    out.update({
        "player": {"id": str(p.id), "name": _pname(p), "category_id": str(p.category_id)},
        "phase": c.phase, "rtp_status": c.rtp_status, "responsible": c.responsible,
        "availability": c.availability, "progression_criterion": c.progression_criterion,
        "next_projection": c.next_projection,
        "days": [{**_cycle_day_out(d), "sessions": by_day.get(d.date.isoformat(), [])} for d in days],
        "injuries": injuries, "injury_day": _day_n(injuries, c.start_date),
        "gps": _gps_by_day(p, c.start_date, c.end_date),
        "can_edit": bool(editable_area_ids(request.user, club)),
        "created_by": (c.created_by.get_full_name() or c.created_by.username) if c.created_by_id else None,
    })
    return out


def _cycle(request, club, cycle_id) -> KineCycle:
    c = KineCycle.objects.filter(pk=cycle_id, player__category__club=club).select_related(
        "player__category", "created_by").first()
    if c is None:
        raise HttpError(404, "Microciclo no encontrado.")
    _player(request, club, c.player_id)
    return c


def _save_cycle(c: KineCycle, p: CycleIn) -> None:
    start, end = _parse_day(p.start_date), _parse_day(p.end_date)
    if end < start:
        raise HttpError(400, "El término no puede ser antes del inicio.")
    if (end - start).days + 1 > MAX_CYCLE_DAYS:
        raise HttpError(400, f"Un microciclo dura como máximo {MAX_CYCLE_DAYS} días.")
    c.start_date, c.end_date = start, end
    for f in ("title", "phase", "rtp_status", "responsible"):
        setattr(c, f, getattr(p, f).strip()[:c._meta.get_field(f).max_length])
    for f in ("central_objective", "availability", "progression_criterion", "next_projection"):
        setattr(c, f, getattr(p, f).strip())
    c.save()
    c.days.all().delete()
    seen = set()
    for d in p.days:
        day = _parse_day(d.date)
        if not start <= day <= end:
            raise HttpError(400, f"El día {day:%d/%m} está fuera del microciclo.")
        if day in seen:
            raise HttpError(400, f"El día {day:%d/%m} está repetido.")
        seen.add(day)
        if d.load_level and d.load_level not in LOAD_LABELS:
            raise HttpError(400, "Nivel de carga inválido.")
        if d.target_rpe is not None and not 0 <= d.target_rpe <= 10:
            raise HttpError(400, "El RPE objetivo va de 0 a 10.")
        KineCycleDay.objects.create(cycle=c, date=day, label=d.label.strip()[:20], load_level=d.load_level,
                                    objective=d.objective.strip(), location=d.location.strip()[:120],
                                    target_rpe=d.target_rpe)


@router.get("/cycles/meta")
def cycles_meta(request, player_id: UUID, start: str, end: str, club_id: UUID | None = None):
    """Para armar un microciclo: niveles de carga, etiqueta MD sugerida por
    día (desde los partidos) y la lesión vigente."""
    from .week import md_labels

    club = _club(request, club_id)
    p = _player(request, club, player_id)
    lo, hi = _parse_day(start), _parse_day(end)
    if hi < lo or (hi - lo).days + 1 > MAX_CYCLE_DAYS:
        raise HttpError(400, "Rango de fechas inválido.")
    days = [lo + timedelta(days=i) for i in range((hi - lo).days + 1)]
    md = md_labels(p.category, days)
    injuries = _injuries(p, lo, hi)
    return {"load_levels": [{"value": v, "label": lbl} for v, lbl in KineCycleDay.LOAD_LEVELS],
            "days": [{"date": d.isoformat(), **md[d]} for d in days],
            "injuries": injuries, "injury_day": _day_n(injuries, lo)}


@router.get("/player/{uuid:player_id}/cycles")
def player_cycles(request, player_id: UUID, club_id: UUID | None = None):
    club = _club(request, club_id)
    p = _player(request, club, player_id)
    qs = KineCycle.objects.filter(player=p).prefetch_related("days").order_by("-start_date")[:30]
    return {"cycles": [cycle_out(c, request, club, full=False) for c in qs],
            "can_edit": bool(editable_area_ids(request.user, club))}


@router.get("/cycles/{uuid:cycle_id}")
def get_cycle(request, cycle_id: UUID, club_id: UUID | None = None):
    club = _club(request, club_id)
    return cycle_out(_cycle(request, club, cycle_id), request, club)


@router.post("/cycles")
def create_cycle(request, payload: CycleIn, club_id: UUID | None = None):
    club = _club(request, club_id)
    _can_plan(request, club)
    p = _player(request, club, payload.player_id)
    with transaction.atomic():
        c = KineCycle(player=p, created_by=request.user, start_date=_today(), end_date=_today())
        _save_cycle(c, payload)
    return cycle_out(c, request, club)


@router.put("/cycles/{uuid:cycle_id}")
def update_cycle(request, cycle_id: UUID, payload: CycleIn, club_id: UUID | None = None):
    club = _club(request, club_id)
    _can_plan(request, club)
    c = _cycle(request, club, cycle_id)
    with transaction.atomic():
        _save_cycle(c, payload)
    return cycle_out(c, request, club)


@router.delete("/cycles/{uuid:cycle_id}")
def delete_cycle(request, cycle_id: UUID, club_id: UUID | None = None):
    club = _club(request, club_id)
    _can_plan(request, club)
    _cycle(request, club, cycle_id).delete()  # las sesiones del rango quedan: son registros propios
    return {"deleted": True}


# ── bitácora de la lesión ───────────────────────────────────────────────────

@router.get("/episode/{uuid:episode_id}/kine")
def episode_kine(request, episode_id: UUID, club_id: UUID | None = None):
    """Microciclos, sesiones y GPS por día dentro de la lesión (de su inicio
    al alta, o a hoy). Se calcula por fechas: no hay vínculo que mantener."""
    from exams.models import Episode

    club = _club(request, club_id)
    ep = Episode.objects.filter(pk=episode_id, player__category__club=club).select_related(
        "template", "player__category").first()
    if ep is None:
        raise HttpError(404, "Lesión no encontrada.")
    p = _player(request, club, ep.player_id)
    inicio, alta = _episode_span(ep)
    lo = inicio or _today()
    hi = alta or _today()
    cycles = KineCycle.objects.filter(player=p, start_date__lte=hi, end_date__gte=lo).prefetch_related("days")
    sessions = (KineSession.objects.filter(player=p, date__gte=lo, date__lte=hi)
                .prefetch_related("tasks__area", "tasks__items").order_by("-date"))

    def day_n(d: date) -> int:
        return (d - lo).days

    return {
        "from": lo.isoformat(), "to": hi.isoformat(),
        "cycles": [{**cycle_out(c, request, club, full=False), "day_from": day_n(c.start_date)}
                   for c in cycles.order_by("-start_date")],
        "sessions": [{**session_out(s, request, club, full=False), "day": day_n(s.date)} for s in sessions],
        "gps": _gps_by_day(p, lo, hi),
    }


# ── vista del jugador en Planificación kinésica (modal) ─────────────────────

TREND_WEEKS = 8


@router.get("/player/{uuid:player_id}/week")
def player_week(request, player_id: UUID, start: str = "", club_id: UUID | None = None):
    """La semana (lunes–domingo) de un jugador: por día, la etiqueta MD, el día
    de su microciclo (plan), sus tareas/sesiones (lo hecho) y su GPS; el
    cumplimiento de la semana y la tendencia de las últimas 8 semanas."""
    from collections import defaultdict

    from .api import player_flags, visible_area_ids
    from .progress import bucket, bucket_add, bucket_close, task_progress
    from .week import md_labels, monday_of

    club = _club(request, club_id)
    p = _player(request, club, player_id)
    today = _today()
    monday = monday_of(_parse_day(start) if start else today)
    sunday = monday + timedelta(days=6)
    days = [monday + timedelta(days=i) for i in range(7)]
    visible = visible_area_ids(request.user, club)
    trend_from = monday - timedelta(weeks=TREND_WEEKS - 1)

    tasks = list(KineTask.objects.filter(player=p, date__gte=trend_from, date__lte=sunday, area_id__in=visible)
                 .select_related("area", "protocol", "responsable").prefetch_related("items__activity")
                 .order_by("date", "area__sort_order"))
    week_tasks = [t for t in tasks if t.date >= monday]

    # Cumplimiento: la semana (total y por día) y la tendencia por semana.
    total, by_day, by_week = bucket(), defaultdict(bucket), defaultdict(bucket)
    for t in tasks:
        prog = task_progress(t)
        wk = t.date - timedelta(days=t.date.weekday())
        bucket_add(by_week[wk], t, prog, today)
        if t.date >= monday:
            bucket_add(total, t, prog, today)
            bucket_add(by_day[t.date], t, prog, today)

    cycles = list(KineCycle.objects.filter(player=p, start_date__lte=sunday, end_date__gte=monday)
                  .prefetch_related("days").order_by("start_date"))
    plan = {}
    for c in cycles:
        for d in c.days.all():
            plan[d.date] = {**_cycle_day_out(d), "cycle_id": str(c.id)}
    sessions = defaultdict(list)
    for s in KineSession.objects.filter(player=p, date__gte=monday, date__lte=sunday).order_by("created_at"):
        sessions[s.date].append({"id": str(s.id), "objective": s.objective, "target_rpe": s.target_rpe})
    md = md_labels(p.category, days)
    gps = _gps_by_day(p, monday, sunday)
    injuries = _injuries(p, monday, sunday)

    out_days = []
    for d in days:
        out_days.append({
            "date": d.isoformat(), "is_today": d == today, **md.get(d, {"md": "", "match": None}),
            "plan": plan.get(d), "sessions": sessions.get(d, []),
            "tasks": [task_out(t) for t in sorted((t for t in week_tasks if t.date == d), key=_stage_key)],
            "compliance": bucket_close(by_day[d]) if d in by_day else None,
            "gps": gps.get(d.isoformat()), "injury_day": _day_n(injuries, d),
        })
    trend = []
    for i in range(TREND_WEEKS):
        wk = trend_from + timedelta(weeks=i)
        trend.append({"start": wk.isoformat(), **(bucket_close(by_week[wk]) if wk in by_week else bucket_close(bucket()))})
    return {
        "player": {"id": str(p.id), "name": _pname(p), "category_id": str(p.category_id),
                   "position": getattr(p.position, "name", "") if p.position_id else ""},
        "flags": player_flags([p.id]).get(str(p.id)),
        "start": monday.isoformat(), "end": sunday.isoformat(),
        "days": out_days,
        "total": bucket_close(total),
        "trend": trend,
        "cycles": [cycle_out(c, request, club, full=False) for c in cycles],
        "injuries": injuries,
        "team_objective": _team_objective(p, monday),
        "can_edit": bool(editable_area_ids(request.user, club)),
    }


def _team_objective(p, monday) -> str:
    """El objetivo de la semana de su categoría (el suyo es su microciclo)."""
    from .models import KineWeek

    wk = KineWeek.objects.filter(category_id=p.category_id, start_date=monday).first()
    return wk.notes if wk else ""
