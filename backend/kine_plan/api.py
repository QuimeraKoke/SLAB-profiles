"""API de la planificación kinésica (montada en /api/kine).

Permisos (PLAN_PLANIFICACION_KINE.md §6):
  * Coordinación kinésica (`kine_plan.coordinate`, o superusuario): ve y edita
    todo — maestro, protocolos, áreas, todas las tareas.
  * Responsable de un área: planifica y marca SU área.
  * Quien sólo tiene acceso al club: puede LEER el maestro (para planificar
    hace falta ser responsable o coordinación).
"""
from __future__ import annotations

from decimal import Decimal
from uuid import UUID

from django.db import transaction
from django.http import HttpResponse
from ninja import File, Router, Schema
from ninja.errors import HttpError
from ninja.files import UploadedFile

from api.scoping import get_membership
from core.models import Club

from . import categories, excel
from .models import KineActivity, KineArea, KineTask

router = Router(tags=["planificacion-kine"])

PERM_COORD = "kine_plan.coordinate"


# ── contexto y permisos ─────────────────────────────────────────────────────

def _club(request, club_id: UUID | None = None) -> Club:
    u = request.user
    if not u or not u.is_authenticated:
        raise HttpError(401, "No autenticado.")
    m = get_membership(u)
    if m is not None:
        return m.club
    if not u.is_superuser:
        raise HttpError(403, "Sin club asignado.")
    club = Club.objects.filter(pk=club_id).first() if club_id else None
    if club is None:
        raise HttpError(400, "Elige un club.")
    return club


def is_coordinator(user) -> bool:
    return bool(user.is_superuser or user.has_perm(PERM_COORD))


def editable_area_ids(user, club) -> set:
    """Áreas que el usuario puede planificar y marcar."""
    areas = KineArea.objects.filter(club=club, is_active=True)
    if is_coordinator(user):
        return set(areas.values_list("id", flat=True))
    own = set(areas.filter(responsables=user).values_list("id", flat=True))
    # Áreas sin responsables: las planifica quien tenga su departamento.
    m = get_membership(user)
    if m is not None:
        for a in areas.filter(responsables__isnull=True).select_related("department"):
            if a.department_id and (m.all_departments or m.departments.filter(pk=a.department_id).exists()):
                own.add(a.id)
    return own


def _require_coord(request):
    if not is_coordinator(request.user):
        raise HttpError(403, "Solo la coordinación kinésica puede hacer esto.")


# ── meta ────────────────────────────────────────────────────────────────────

def _area_out(a: KineArea) -> dict:
    return {"id": str(a.id), "name": a.name, "color": a.color,
            "department": a.department.name if a.department_id else None,
            "responsables": [{"id": u.id, "name": u.get_full_name() or u.username} for u in a.responsables.all()],
            "is_active": a.is_active}


@router.get("/meta")
def meta(request, club_id: UUID | None = None):
    club = _club(request, club_id)
    areas = KineArea.objects.filter(club=club).select_related("department").prefetch_related("responsables")
    return {
        "club_id": str(club.id),
        "areas": [_area_out(a) for a in areas],
        "kinds": [{"value": k, "label": l} for k, l in KineActivity.KIND_CHOICES],
        "load_units": excel.UNITS,
        # En uso en el club (orden del maestro) y las sugeridas para elegir.
        "categories": categories.ordered(
            KineActivity.objects.filter(club=club).values_list("category", flat=True).distinct()),
        "category_suggestions": categories.CATEGORIES,
        "reasons": KineTask.REASONS,
        "can_coordinate": is_coordinator(request.user),
        "editable_area_ids": [str(i) for i in editable_area_ids(request.user, club)],
        # Quiénes ven todas las áreas (coordinación): solo para la coordinación.
        "coordinators": _coordinators(club) if is_coordinator(request.user) else [],
    }


def _coordinators(club) -> list[dict]:
    from django.contrib.auth import get_user_model

    users = (get_user_model().objects.with_perm(PERM_COORD, include_superusers=False)
             .filter(is_active=True, staff_membership__club=club).distinct()
             .order_by("first_name", "last_name"))
    return [{"id": u.id, "name": u.get_full_name() or u.username} for u in users]


# ── maestro de ejercicios ───────────────────────────────────────────────────

class ActivityIn(Schema):
    name: str
    area_ids: list[UUID]
    kind: str = KineActivity.KIND_SERIES
    category: str = ""
    region: str = ""
    tags: list[str] = []
    sets: int | None = None
    reps: str = ""
    duration_min: Decimal | None = None
    load: Decimal | None = None
    load_unit: str = ""
    load_text: str = ""
    rest_sec: int | None = None
    equipment: str = ""
    instructions: str = ""
    media_url: str = ""
    easier: str = ""
    harder: str = ""
    notes: str = ""
    is_active: bool = True


def activity_out(a: KineActivity) -> dict:
    return {
        "id": str(a.id), "name": a.name, "kind": a.kind,
        "areas": [{"id": str(x.id), "name": x.name, "color": x.color} for x in a.areas.all()],
        "category": a.category, "region": a.region, "tags": a.tags or [], "sets": a.sets, "reps": a.reps,
        "duration_min": float(a.duration_min) if a.duration_min is not None else None,
        "load": float(a.load) if a.load is not None else None, "load_unit": a.load_unit,
        "load_text": a.load_text, "rest_sec": a.rest_sec, "equipment": a.equipment, "instructions": a.instructions,
        "media_url": a.media_url, "easier": a.easier, "harder": a.harder, "notes": a.notes,
        "is_active": a.is_active,
    }


def _clean(payload: ActivityIn, club) -> dict:
    name = payload.name.strip()
    if not name:
        raise HttpError(400, "El nombre es obligatorio.")
    if payload.kind not in excel.KINDS:
        raise HttpError(400, "Tipo de prescripción inválido.")
    areas = list(KineArea.objects.filter(club=club, pk__in=payload.area_ids))
    if not areas:
        raise HttpError(400, "Elige al menos un área.")
    data = payload.dict(exclude={"area_ids"})
    data["name"] = name[:120]
    data["category"] = " ".join(payload.category.split())[:60]
    data["tags"] = [t.strip() for t in payload.tags if t.strip()]
    url = (payload.media_url or "").strip()
    if url and not url.lower().startswith(("http://", "https://")):
        url = "https://" + url
    data["media_url"] = url
    return {"data": data, "areas": areas}


@router.get("/activities")
def list_activities(request, club_id: UUID | None = None, q: str = "", area: UUID | None = None,
                    kind: str = "", category: str = "", include_inactive: bool = False):
    club = _club(request, club_id)
    qs = KineActivity.objects.filter(club=club).prefetch_related("areas")
    if not include_inactive:
        qs = qs.filter(is_active=True)
    if q:
        qs = qs.filter(name__icontains=q) | qs.filter(region__icontains=q)
    if area:
        qs = qs.filter(areas__id=area)
    if kind:
        qs = qs.filter(kind=kind)
    if category:
        qs = qs.filter(category=category)
    return {"activities": [activity_out(a) for a in qs.distinct().order_by("name")]}


@router.post("/activities")
def create_activity(request, payload: ActivityIn, club_id: UUID | None = None):
    club = _club(request, club_id)
    _require_coord(request)
    c = _clean(payload, club)
    if KineActivity.objects.filter(club=club, name__iexact=c["data"]["name"]).exists():
        raise HttpError(400, "Ya existe un ejercicio con ese nombre.")
    with transaction.atomic():
        a = KineActivity.objects.create(club=club, **c["data"])
        a.areas.set(c["areas"])
    return activity_out(a)


@router.patch("/activities/{uuid:activity_id}")
def update_activity(request, activity_id: UUID, payload: ActivityIn, club_id: UUID | None = None):
    club = _club(request, club_id)
    _require_coord(request)
    a = KineActivity.objects.filter(club=club, pk=activity_id).first()
    if a is None:
        raise HttpError(404, "Ejercicio no encontrado.")
    c = _clean(payload, club)
    if KineActivity.objects.filter(club=club, name__iexact=c["data"]["name"]).exclude(pk=a.pk).exists():
        raise HttpError(400, "Ya existe un ejercicio con ese nombre.")
    with transaction.atomic():
        for k, v in c["data"].items():
            setattr(a, k, v)
        a.save()
        a.areas.set(c["areas"])
    return activity_out(a)


@router.get("/activities/template.xlsx")
def activities_template(request, club_id: UUID | None = None):
    club = _club(request, club_id)
    names = list(KineArea.objects.filter(club=club, is_active=True).values_list("name", flat=True))
    resp = HttpResponse(excel.template_bytes(names),
                        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    resp["Content-Disposition"] = 'attachment; filename="maestro-ejercicios.xlsx"'
    return resp


@router.post("/activities/import")
def import_activities(request, file: UploadedFile = File(...), commit: bool = False,
                      club_id: UUID | None = None):
    """Sin `commit`: vista previa (qué se crea, qué se actualiza, errores por
    fila). Con `commit`: aplica — todo o nada, y sólo si no hay errores. Un
    ejercicio que ya existe (mismo nombre) se ACTUALIZA, no se duplica."""
    club = _club(request, club_id)
    _require_coord(request)
    areas = {excel.norm(a.name): a.id for a in KineArea.objects.filter(club=club)}
    try:
        rows = excel.parse(file.read(), areas)
    except ValueError as e:
        raise HttpError(400, str(e))
    except Exception:  # noqa: BLE001 — archivo que no es un Excel válido
        raise HttpError(400, "No pude leer el archivo. Sube la planilla en formato .xlsx.")
    existing = {excel.norm(n): pk for pk, n in KineActivity.objects.filter(club=club).values_list("pk", "name")}
    seen: set = set()
    preview = []
    for r in rows:
        key = excel.norm(r.data["name"])
        if key in seen:
            r.errors.append("nombre repetido en la planilla")
        seen.add(key)
        preview.append({"line": r.line, "name": r.data["name"],
                        "action": "actualizar" if key in existing else "crear", "errors": r.errors})
    errors = sum(1 for p in preview if p["errors"])
    out = {"rows": preview, "create": sum(1 for p in preview if p["action"] == "crear" and not p["errors"]),
           "update": sum(1 for p in preview if p["action"] == "actualizar" and not p["errors"]),
           "errors": errors, "committed": False}
    if not commit:
        return out
    if errors:
        raise HttpError(400, f"La planilla tiene {errors} fila(s) con errores: corrígelas y vuelve a subirla.")
    with transaction.atomic():
        for r in rows:
            data = {k: v for k, v in r.data.items() if k != "areas"}
            pk = existing.get(excel.norm(r.data["name"]))
            if pk:
                a = KineActivity.objects.get(pk=pk)
                for k, v in data.items():
                    setattr(a, k, v)
                a.save()
            else:
                a = KineActivity.objects.create(club=club, **data)
            a.areas.set(r.data["areas"])
    out["committed"] = True
    return out


# ── áreas (responsables) ────────────────────────────────────────────────────

class AreaIn(Schema):
    name: str
    color: str = "#4f46e5"
    department_id: UUID | None = None
    responsable_ids: list[int] = []
    is_active: bool = True


@router.get("/staff")
def staff(request, club_id: UUID | None = None):
    """Usuarios del club que pueden ser responsables de un área."""
    from core.models import StaffMembership

    club = _club(request, club_id)
    _require_coord(request)
    users = (StaffMembership.objects.filter(club=club, user__is_active=True)
             .select_related("user").order_by("user__first_name", "user__last_name"))
    return {"staff": [{"id": m.user_id, "name": m.user.get_full_name() or m.user.username}
                      for m in users]}


def _save_area(club, area: KineArea | None, payload: AreaIn) -> KineArea:
    from core.models import Department, StaffMembership

    name = payload.name.strip()
    if not name:
        raise HttpError(400, "El nombre es obligatorio.")
    clash = KineArea.objects.filter(club=club, name__iexact=name)
    if area is not None:
        clash = clash.exclude(pk=area.pk)
    if clash.exists():
        raise HttpError(400, "Ya existe un área con ese nombre.")
    dept = None
    if payload.department_id:
        dept = Department.objects.filter(club=club, pk=payload.department_id).first()
        if dept is None:
            raise HttpError(400, "Departamento inválido.")
    valid_users = set(StaffMembership.objects.filter(club=club, user_id__in=payload.responsable_ids)
                      .values_list("user_id", flat=True))
    if set(payload.responsable_ids) - valid_users:
        raise HttpError(400, "Algún responsable no pertenece al club.")
    # Toda área activa tiene dueño: sin responsable, sus tareas no le aparecen
    # a nadie en «Mi día».
    if payload.is_active and not valid_users:
        raise HttpError(400, "Asigna al menos un responsable: toda área activa necesita uno.")
    with transaction.atomic():
        if area is None:
            from django.db.models import Max
            order = (KineArea.objects.filter(club=club).aggregate(m=Max("sort_order"))["m"] or 0) + 1
            area = KineArea.objects.create(club=club, name=name, color=payload.color, department=dept,
                                           is_active=payload.is_active, sort_order=order)
        else:
            area.name, area.color, area.department, area.is_active = name, payload.color, dept, payload.is_active
            area.save()
        area.responsables.set(list(valid_users))
    return area


@router.post("/areas")
def create_area(request, payload: AreaIn, club_id: UUID | None = None):
    club = _club(request, club_id)
    _require_coord(request)
    return _area_out(_save_area(club, None, payload))


@router.patch("/areas/{uuid:area_id}")
def update_area(request, area_id: UUID, payload: AreaIn, club_id: UUID | None = None):
    club = _club(request, club_id)
    _require_coord(request)
    area = KineArea.objects.filter(club=club, pk=area_id).first()
    if area is None:
        raise HttpError(404, "Área no encontrada.")
    return _area_out(_save_area(club, area, payload))


@router.get("/departments")
def departments(request, club_id: UUID | None = None):
    from core.models import Department

    club = _club(request, club_id)
    return {"departments": [{"id": str(d.id), "name": d.name}
                            for d in Department.objects.filter(club=club).order_by("name")]}


# ── protocolos ──────────────────────────────────────────────────────────────

class ProtocolItemIn(Schema):
    activity_id: UUID
    sets: int | None = None
    reps: str = ""
    duration_min: Decimal | None = None
    load: Decimal | None = None
    load_unit: str = ""
    rest_sec: int | None = None
    instructions: str = ""
    load_text: str = ""
    block: str = ""


class ProtocolIn(Schema):
    name: str
    area_id: UUID
    objective: str = ""
    when: str = ""
    audience: str = ""
    progression: str = ""
    is_active: bool = True
    items: list[ProtocolItemIn] = []


def _item_out(it) -> dict:
    a = it.activity
    return {
        "id": str(it.id), "activity_id": str(a.id), "activity_name": a.name, "kind": a.kind,
        "activity_active": a.is_active, "order": it.order,
        "sets": it.sets, "reps": it.reps,
        "duration_min": float(it.duration_min) if it.duration_min is not None else None,
        "load": float(it.load) if it.load is not None else None, "load_unit": it.load_unit,
        "rest_sec": it.rest_sec, "instructions": it.instructions,
        "load_text": it.load_text, "block": it.block,
    }


def protocol_out(p) -> dict:
    return {
        "id": str(p.id), "name": p.name, "objective": p.objective, "when": p.when, "audience": p.audience,
        "progression": p.progression, "is_active": p.is_active,
        "area": {"id": str(p.area_id), "name": p.area.name, "color": p.area.color},
        "items": [_item_out(it) for it in p.items.select_related("activity").all()],
    }


def _can_edit_area(request, club, area_id) -> None:
    if area_id not in editable_area_ids(request.user, club):
        raise HttpError(403, "No puedes editar protocolos de esa área.")


def _save_protocol(request, club, proto, payload: ProtocolIn):
    from .models import KineProtocol, KineProtocolItem

    name = payload.name.strip()
    if not name:
        raise HttpError(400, "El nombre es obligatorio.")
    area = KineArea.objects.filter(club=club, pk=payload.area_id).first()
    if area is None:
        raise HttpError(400, "Área inválida.")
    _can_edit_area(request, club, area.id)
    if proto is not None:
        _can_edit_area(request, club, proto.area_id)
    clash = KineProtocol.objects.filter(club=club, name__iexact=name)
    if proto is not None:
        clash = clash.exclude(pk=proto.pk)
    if clash.exists():
        raise HttpError(400, "Ya existe un protocolo con ese nombre.")
    if not payload.items:
        raise HttpError(400, "Agrega al menos un ejercicio.")
    acts = {a.id: a for a in KineActivity.objects.filter(club=club, pk__in=[i.activity_id for i in payload.items])}
    if len(acts) != len({i.activity_id for i in payload.items}):
        raise HttpError(400, "Algún ejercicio no existe en el maestro.")
    fields = dict(name=name[:120], area=area, objective=payload.objective, when=payload.when,
                  audience=payload.audience, progression=payload.progression, is_active=payload.is_active)
    with transaction.atomic():
        if proto is None:
            proto = KineProtocol.objects.create(club=club, **fields)
        else:
            for k, v in fields.items():
                setattr(proto, k, v)
            proto.save()
            proto.items.all().delete()
        for n, it in enumerate(payload.items):
            KineProtocolItem.objects.create(
                protocol=proto, activity=acts[it.activity_id], order=n,
                **it.dict(exclude={"activity_id"}))
    return proto


@router.get("/protocols")
def list_protocols(request, club_id: UUID | None = None, area: UUID | None = None,
                   include_inactive: bool = False):
    from .models import KineProtocol

    club = _club(request, club_id)
    qs = KineProtocol.objects.filter(club=club).select_related("area")
    if not include_inactive:
        qs = qs.filter(is_active=True)
    if area:
        qs = qs.filter(area_id=area)
    return {"protocols": [protocol_out(p) for p in qs.order_by("area__sort_order", "name")]}


@router.post("/protocols")
def create_protocol(request, payload: ProtocolIn, club_id: UUID | None = None):
    club = _club(request, club_id)
    return protocol_out(_save_protocol(request, club, None, payload))


@router.patch("/protocols/{uuid:protocol_id}")
def update_protocol(request, protocol_id: UUID, payload: ProtocolIn, club_id: UUID | None = None):
    from .models import KineProtocol

    club = _club(request, club_id)
    proto = KineProtocol.objects.filter(club=club, pk=protocol_id).first()
    if proto is None:
        raise HttpError(404, "Protocolo no encontrado.")
    return protocol_out(_save_protocol(request, club, proto, payload))


# ── semana y tareas ─────────────────────────────────────────────────────────

class TaskItemIn(ProtocolItemIn):
    pass


class TaskCreateIn(Schema):
    """Crea UNA tarea por cada (jugador × día): sirve para una tarea suelta y
    para "aplicar protocolo a varios"."""
    category_id: UUID
    player_ids: list[UUID]
    dates: list[str]
    area_id: UUID
    objective: str = ""
    protocol_id: UUID | None = None
    responsable_id: int | None = None
    items: list[TaskItemIn] = []


class TaskUpdateIn(Schema):
    objective: str = ""
    responsable_id: int | None = None
    items: list[TaskItemIn]


class WeekObjectiveIn(Schema):
    category_id: UUID
    start: str
    text: str = ""


class WeekCopyIn(Schema):
    category_id: UUID
    from_start: str
    to_start: str


def _category(request, club, category_id):
    from api.scoping import scope_categories
    from core.models import Category

    cat = scope_categories(Category.objects.filter(club=club), get_membership(request.user)).filter(
        pk=category_id).first()
    if cat is None:
        raise HttpError(404, "Categoría no encontrada.")
    return cat


def _parse_day(s: str):
    from datetime import date as _date
    try:
        return _date.fromisoformat((s or "")[:10])
    except ValueError:
        raise HttpError(400, f"Fecha inválida: {s!r}.")


def visible_area_ids(user, club) -> set:
    """La coordinación ve todas las áreas; el resto, las que planifica."""
    if is_coordinator(user):
        return set(KineArea.objects.filter(club=club).values_list("id", flat=True))
    return editable_area_ids(user, club)


def stage_label(area_name: str, stage: str) -> str:
    """El nombre de la etapa como lo usa el club: "Clínica (Pre-Sesión)"."""
    if stage == "pre":
        return f"{area_name} (Pre-Sesión)"
    if stage == "post":
        return f"{area_name} (Post-Sesión)"
    return area_name


def task_out(t) -> dict:
    from .progress import task_progress

    return {
        "id": str(t.id), "date": t.date.isoformat(), "player_id": str(t.player_id),
        "area": {"id": str(t.area_id), "name": t.area.name, "color": t.area.color},
        "objective": t.objective, "status": t.status, "reason": t.reason, "comment": t.comment,
        "stage": t.stage, "stage_label": stage_label(t.area.name, t.stage),
        "session_id": str(t.session_id) if t.session_id else None,
        "protocol": {"id": str(t.protocol_id), "name": t.protocol.name} if t.protocol_id else None,
        "responsable": ({"id": t.responsable_id, "name": t.responsable.get_full_name() or t.responsable.username}
                        if t.responsable_id else None),
        "items": [{**_item_out(it),
                   "done_reps": it.done_reps, "done": it.done,
                   "done_load": float(it.done_load) if it.done_load is not None else None,
                   "done_duration_min": float(it.done_duration_min) if it.done_duration_min is not None else None,
                   "done_comment": it.done_comment}
                  for it in t.items.select_related("activity").all()],
        "progress": task_progress(t),
    }


def _week(category, start, user=None):
    from .models import KineWeek

    week, _ = KineWeek.objects.get_or_create(category=category, start_date=start,
                                             defaults={"created_by": user})
    return week


_SEV_RANK = {"critical": 3, "warning": 2, "info": 1}


def player_flags(player_ids) -> dict:
    """Alertas activas y estado médico por jugador — lo que el kine debe ver
    al planificar (quién está lesionado, a quién le saltó una alerta)."""
    from core.models import Player
    from goals.models import Alert, AlertStatus

    out: dict = {}
    for pid, sev, msg in (Alert.objects.filter(player_id__in=list(player_ids), status=AlertStatus.ACTIVE)
                          .order_by("-last_fired_at").values_list("player_id", "severity", "message")):
        f = out.setdefault(str(pid), {"alerts": 0, "severity": None, "messages": []})
        f["alerts"] += 1
        if _SEV_RANK.get(sev, 0) > _SEV_RANK.get(f["severity"] or "", 0):
            f["severity"] = sev
        if len(f["messages"]) < 4:
            f["messages"].append(str(msg)[:140])
    labels = dict(Player.STATUS_CHOICES)
    for pid, st in Player.objects.filter(pk__in=list(player_ids)).values_list("pk", "status"):
        if st != Player.STATUS_AVAILABLE:
            f = out.setdefault(str(pid), {"alerts": 0, "severity": None, "messages": []})
            f["status"] = st
            f["status_label"] = labels.get(st, st)
    # La lesión abierta: qué es, en qué etapa, cuántos días lleva y cuándo
    # se espera el retorno — lo que el kine necesita para planificar.
    from exams.episode_lifecycle import latest_result, stage_label
    from exams.injury_metrics import metrics_for
    from exams.models import Episode

    eps = list(Episode.objects.filter(player_id__in=list(player_ids), status=Episode.STATUS_OPEN,
                                      template__slug="lesiones")
               .select_related("template", "player").order_by("started_at"))
    calc = metrics_for(eps)
    from exams.injury_metrics import last_updates, staleness
    updated = last_updates([e.id for e in eps])
    for ep in eps:
        data = (latest_result(ep).result_data if latest_result(ep) else {}) or {}
        f = out.setdefault(str(ep.player_id), {"alerts": 0, "severity": None, "messages": []})
        m = calc.get(ep.pk, {})
        f.setdefault("injuries", []).append({
            "title": ep.title or "Lesión",
            "stage": stage_label(ep.template, ep.stage) if ep.stage else "",
            "since": m["inicio"].isoformat() if m.get("inicio") else None,
            "days": m.get("dias_perdidos"),
            "expected_return": str(data.get("expected_return_date") or "")[:10] or None,
            "severity": m.get("severidad"),
            "stale_days": staleness(updated.get(ep.id)),
        })
    return out


@router.get("/week")
def get_week(request, category_id: UUID, start: str = "", club_id: UUID | None = None):
    from django.utils import timezone

    from api.scoping import players_in_category, scope_players

    from .models import KineTask
    from .week import monday_of, week_days

    club = _club(request, club_id)
    cat = _category(request, club, category_id)
    start_d = monday_of(_parse_day(start) if start else timezone.localdate())
    players = scope_players(players_in_category(cat), get_membership(request.user)).filter(is_active=True)
    plist = sorted(players, key=lambda p: (p.last_name, p.first_name))
    visible = visible_area_ids(request.user, club)
    tasks = (KineTask.objects.filter(week__category=cat, week__start_date=start_d, area_id__in=visible)
             .select_related("area", "protocol", "responsable").order_by("date", "area__sort_order", "created_at"))
    from .models import KineCycle, KineWeek
    wk = KineWeek.objects.filter(category=cat, start_date=start_d).first()
    # El plan de la semana de cada jugador = su microciclo que cae en la semana
    # (el más reciente si hay más de uno), con su plan por día.
    from datetime import timedelta
    end_d = start_d + timedelta(days=6)
    cycles, cycle_days = {}, {}
    for c in (KineCycle.objects.filter(player__in=plist, start_date__lte=end_d, end_date__gte=start_d)
              .prefetch_related("days").order_by("start_date")):
        pid = str(c.player_id)
        cycles[pid] = {"id": str(c.id), "title": c.title, "start_date": c.start_date.isoformat(),
                       "end_date": c.end_date.isoformat(), "central_objective": c.central_objective,
                       "phase": c.phase}
        for d in c.days.all():
            if start_d <= d.date <= end_d:
                cycle_days.setdefault(pid, {})[d.date.isoformat()] = {
                    "label": d.label, "load_level": d.load_level, "objective": d.objective,
                    "location": d.location, "target_rpe": d.target_rpe}
    return {
        "objective": wk.notes if wk else "",
        "cycles": cycles,
        "cycle_days": cycle_days,
        "category": {"id": str(cat.id), "name": cat.name},
        "start": start_d.isoformat(),
        "days": week_days(cat, start_d),
        "players": [{"id": str(p.id), "name": f"{p.first_name} {p.last_name}".strip(),
                     "position": getattr(p.position, "name", "") if p.position_id else "",
                     "status": p.status, "call_up": p.category_id != cat.id} for p in plist],
        "flags": player_flags([p.id for p in plist]),
        "tasks": [task_out(t) for t in tasks],
        "editable_area_ids": [str(i) for i in editable_area_ids(request.user, club)],
    }


def _check_items(club, items):
    acts = {a.id: a for a in KineActivity.objects.filter(club=club, pk__in=[i.activity_id for i in items])}
    if len(acts) != len({i.activity_id for i in items}):
        raise HttpError(400, "Algún ejercicio no existe en el maestro.")
    return acts


def _responsable(club, user_id):
    from core.models import StaffMembership

    if user_id is None:
        return None
    m = StaffMembership.objects.filter(club=club, user_id=user_id).select_related("user").first()
    if m is None:
        raise HttpError(400, "El responsable no pertenece al club.")
    return m.user


@router.post("/tasks")
def create_tasks(request, payload: TaskCreateIn, club_id: UUID | None = None):
    from api.scoping import players_in_category

    from .models import KineProtocol, KineTask, KineTaskItem
    from .week import monday_of

    club = _club(request, club_id)
    cat = _category(request, club, payload.category_id)
    area = KineArea.objects.filter(club=club, pk=payload.area_id).first()
    if area is None or area.id not in editable_area_ids(request.user, club):
        raise HttpError(403, "No puedes planificar esa área.")
    if not payload.player_ids or not payload.dates:
        raise HttpError(400, "Elige al menos un jugador y un día.")
    valid = {p.id: p for p in players_in_category(cat).filter(pk__in=payload.player_ids)}
    if len(valid) != len(set(payload.player_ids)):
        raise HttpError(400, "Algún jugador no pertenece a la categoría.")
    days = sorted({_parse_day(d) for d in payload.dates})
    protocol = None
    items = list(payload.items)
    if payload.protocol_id:
        protocol = KineProtocol.objects.filter(club=club, pk=payload.protocol_id).first()
        if protocol is None:
            raise HttpError(400, "Protocolo no encontrado.")
        if not items:  # sin ítems propios: los del protocolo
            items = [TaskItemIn(activity_id=it.activity_id, sets=it.sets, reps=it.reps,
                                duration_min=it.duration_min, load=it.load, load_unit=it.load_unit,
                                rest_sec=it.rest_sec, instructions=it.instructions,
                                load_text=it.load_text, block=it.block)
                     for it in protocol.items.all()]
    if not items:
        raise HttpError(400, "Agrega al menos un ejercicio o elige un protocolo.")
    acts = _check_items(club, items)
    resp = _responsable(club, payload.responsable_id) if payload.responsable_id else request.user
    created = []
    with transaction.atomic():
        for d in days:
            week = _week(cat, monday_of(d), request.user)
            for pid in payload.player_ids:
                t = KineTask.objects.create(week=week, date=d, player=valid[pid], area=area,
                                            objective=payload.objective, protocol=protocol,
                                            responsable=resp, created_by=request.user)
                for n, it in enumerate(items):
                    KineTaskItem.objects.create(task=t, activity=acts[it.activity_id], order=n,
                                                **it.dict(exclude={"activity_id"}))
                created.append(t)
    return {"created": len(created)}


def _editable_task(request, club, task_id):
    from .models import KineTask

    t = (KineTask.objects.filter(pk=task_id, area__club=club)
         .select_related("area", "protocol", "responsable", "week__category").first())
    if t is None:
        raise HttpError(404, "Tarea no encontrada.")
    if t.area_id not in editable_area_ids(request.user, club):
        raise HttpError(403, "No puedes editar tareas de esa área.")
    return t


@router.patch("/tasks/{uuid:task_id}")
def update_task(request, task_id: UUID, payload: TaskUpdateIn, club_id: UUID | None = None):
    """Cambia la planificación (objetivo, responsable, ejercicios). Los ítems
    se reemplazan; lo ya registrado como realizado se conserva en los ítems
    cuyo ejercicio sigue en la tarea."""
    from .models import KineTaskItem

    club = _club(request, club_id)
    t = _editable_task(request, club, task_id)
    if not payload.items:
        raise HttpError(400, "La tarea necesita al menos un ejercicio (o elimínala).")
    acts = _check_items(club, payload.items)
    done = {it.activity_id: it for it in t.items.all()}
    with transaction.atomic():
        t.objective = payload.objective
        if payload.responsable_id is not None:
            t.responsable = _responsable(club, payload.responsable_id)
        t.save()
        t.items.all().delete()
        for n, it in enumerate(payload.items):
            prev = done.get(it.activity_id)
            KineTaskItem.objects.create(
                task=t, activity=acts[it.activity_id], order=n, **it.dict(exclude={"activity_id"}),
                done_reps=prev.done_reps if prev else None, done=prev.done if prev else None,
                done_load=prev.done_load if prev else None,
                done_duration_min=prev.done_duration_min if prev else None,
                done_comment=prev.done_comment if prev else "")
    t.refresh_from_db()
    return task_out(t)


@router.delete("/tasks/{uuid:task_id}")
def delete_task(request, task_id: UUID, club_id: UUID | None = None):
    club = _club(request, club_id)
    t = _editable_task(request, club, task_id)
    t.delete()
    return {"deleted": True}


@router.put("/week/objective")
def set_week_objective(request, payload: WeekObjectiveIn, club_id: UUID | None = None):
    """Objetivo de la semana de la categoría. Lo edita quien planifica alguna
    área. Texto vacío = borrar. (El de cada jugador es su microciclo.)"""
    from .models import KineWeek
    from .week import monday_of

    club = _club(request, club_id)
    cat = _category(request, club, payload.category_id)
    if not editable_area_ids(request.user, club):
        raise HttpError(403, "Solo quien planifica un área puede escribir el objetivo de la semana.")
    start = monday_of(_parse_day(payload.start))
    text = payload.text.strip()[:500]
    wk = _week(cat, start, request.user)
    wk.notes = text
    wk.save(update_fields=["notes", "updated_at"])
    return {"objective": wk.notes}


@router.post("/week/copy")
def copy_week(request, payload: WeekCopyIn, club_id: UUID | None = None):
    """Copia las tareas de una semana a otra (mismo día de la semana), SIN lo
    realizado. Sólo las áreas que el usuario planifica. No duplica: una tarea
    con el mismo jugador, día, área y protocolo ya en destino se salta."""
    from .models import KineTask, KineTaskItem
    from .week import monday_of

    club = _club(request, club_id)
    cat = _category(request, club, payload.category_id)
    src, dst = monday_of(_parse_day(payload.from_start)), monday_of(_parse_day(payload.to_start))
    if src == dst:
        raise HttpError(400, "La semana de origen y la de destino son la misma.")
    areas = editable_area_ids(request.user, club)
    shift = dst - src
    source = (KineTask.objects.filter(week__category=cat, week__start_date=src, area_id__in=areas)
              .prefetch_related("items"))
    existing = set(KineTask.objects.filter(week__category=cat, week__start_date=dst)
                   .values_list("player_id", "date", "area_id", "protocol_id"))
    created = skipped = 0
    with transaction.atomic():
        week = _week(cat, dst, request.user)
        for t in source:
            key = (t.player_id, t.date + shift, t.area_id, t.protocol_id)
            if key in existing:
                skipped += 1
                continue
            nt = KineTask.objects.create(week=week, date=t.date + shift, player_id=t.player_id, area_id=t.area_id,
                                         objective=t.objective, protocol_id=t.protocol_id, stage=t.stage,
                                         responsable_id=t.responsable_id, created_by=request.user)
            for it in t.items.all():
                KineTaskItem.objects.create(task=nt, activity_id=it.activity_id, order=it.order, sets=it.sets,
                                            reps=it.reps, duration_min=it.duration_min, load=it.load,
                                            load_unit=it.load_unit, rest_sec=it.rest_sec,
                                            instructions=it.instructions, load_text=it.load_text,
                                            block=it.block)
            created += 1
    return {"created": created, "skipped": skipped}


# ── ejecución (registrar lo realizado) ──────────────────────────────────────

class ItemRecordIn(Schema):
    id: UUID
    done_reps: list[int] | None = None
    done: bool | None = None
    done_load: Decimal | None = None
    done_duration_min: Decimal | None = None
    done_comment: str = ""


class TaskRecordIn(Schema):
    """`action`:
      * "record"   → guarda lo de `items`; el estado se calcula solo.
      * "complete" → todo como estaba prescrito (el caso normal, un toque).
      * "not_done" → no se hizo, con `reason`.
      * "reset"    → vuelve a planificada y borra lo registrado.
    """
    action: str = "record"
    items: list[ItemRecordIn] = []
    reason: str = ""
    comment: str = ""


def _full_reps(it) -> list[int] | None:
    from .progress import _reps_target

    per = _reps_target(it.reps)
    sets = it.sets or 0
    if not sets:
        return None
    return [per if per is not None else 1] * sets


def _derive_status(t) -> str:
    from .progress import item_progress

    vals = [item_progress(it) for it in t.items.select_related("activity").all()]
    if all(v is None for v in vals):
        return t.STATUS_PLANNED
    if all(v is not None and v >= 0.999 for v in vals):
        return t.STATUS_DONE
    return t.STATUS_PARTIAL


@router.post("/tasks/{uuid:task_id}/record")
def record_task(request, task_id: UUID, payload: TaskRecordIn, club_id: UUID | None = None):
    from django.utils import timezone

    from .models import KineTask

    club = _club(request, club_id)
    t = _editable_task(request, club, task_id)
    items = {it.id: it for it in t.items.select_related("activity").all()}
    with transaction.atomic():
        if payload.action == "complete":
            for it in items.values():
                kind = it.activity.kind
                it.done = True
                it.done_reps = _full_reps(it) if kind == "series" else None
                it.done_duration_min = it.duration_min if kind == "tiempo" else None
                it.done_load = it.load if kind == "series" else None
                it.save()
        elif payload.action == "reset":
            for it in items.values():
                it.done = it.done_reps = it.done_load = it.done_duration_min = None
                it.done_comment = ""
                it.save()
        elif payload.action == "not_done":
            if not payload.reason.strip():
                raise HttpError(400, "Indica el motivo.")
        elif payload.action == "record":
            for rec in payload.items:
                it = items.get(rec.id)
                if it is None:
                    raise HttpError(400, "Algún ejercicio no pertenece a la tarea.")
                if rec.done_reps is not None and any(r < 0 for r in rec.done_reps):
                    raise HttpError(400, "Las repeticiones no pueden ser negativas.")
                it.done_reps = rec.done_reps
                it.done = rec.done
                it.done_load = rec.done_load
                it.done_duration_min = rec.done_duration_min
                it.done_comment = rec.done_comment[:300]
                it.save()
        else:
            raise HttpError(400, "Acción inválida.")

        if payload.action == "not_done":
            t.status, t.reason = KineTask.STATUS_NOT_DONE, payload.reason.strip()[:60]
        else:
            t.status, t.reason = _derive_status(t), ""
        t.comment = payload.comment[:2000] if payload.comment else (t.comment if payload.action != "reset" else "")
        if t.status == KineTask.STATUS_PLANNED:
            t.recorded_by, t.recorded_at = None, None
        else:
            t.recorded_by, t.recorded_at = request.user, timezone.now()
        t.save()
    t.refresh_from_db()
    return task_out(t)


@router.get("/day")
def day_tasks(request, category_id: UUID, date: str = "", mine: bool = True, club_id: UUID | None = None):
    """«Mi día»: lo que le toca al usuario ese día. `mine` (por defecto): las
    tareas de las que es responsable y las sin responsable de las áreas a su
    cargo. Sin `mine`: todo lo de las áreas que marca (la coordinación, todas)."""
    from django.db.models import Q
    from django.utils import timezone

    from .models import KineTask

    club = _club(request, club_id)
    cat = _category(request, club, category_id)
    d = _parse_day(date) if date else timezone.localdate()
    areas = editable_area_ids(request.user, club)
    tasks = KineTask.objects.filter(week__category=cat, date=d, area_id__in=areas)
    if mine:
        own = KineArea.objects.filter(club=club, responsables=request.user)
        tasks = tasks.filter(Q(responsable=request.user) | Q(responsable__isnull=True, area__in=own))
    tasks = (tasks
             .select_related("area", "protocol", "responsable", "player")
             .order_by("player__last_name", "player__first_name", "area__sort_order"))
    tasks = list(tasks)
    return {
        "date": d.isoformat(),
        "mine": mine,
        "flags": player_flags({t.player_id for t in tasks}),
        "reasons": KineTask.REASONS,
        "tasks": [{**task_out(t), "player_name": f"{t.player.first_name} {t.player.last_name}".strip()}
                  for t in tasks],
    }



@router.get("/daily")
def daily_plan(request, category_id: UUID, date: str = "", club_id: UUID | None = None):
    """Sección "Plan kinésico" del Daily: AYER (planificado y hecho) y HOY
    (editable). Muestra las áreas que el usuario ve (la coordinación, todas);
    `editable_area_ids` dice cuáles puede tocar."""
    from datetime import timedelta

    from django.utils import timezone

    from api.scoping import players_in_category, scope_players

    from .models import KineTask

    club = _club(request, club_id)
    cat = _category(request, club, category_id)
    d = _parse_day(date) if date else timezone.localdate()
    y = d - timedelta(days=1)
    visible = visible_area_ids(request.user, club)
    qs = (KineTask.objects.filter(week__category=cat, date__in=[y, d], area_id__in=visible)
          .select_related("area", "protocol", "responsable", "player")
          .order_by("player__last_name", "player__first_name", "area__sort_order"))
    tasks = list(qs)
    players = sorted(scope_players(players_in_category(cat), get_membership(request.user)).filter(is_active=True),
                     key=lambda p: (p.last_name, p.first_name))

    def rows(day):
        return [{**task_out(t), "player_name": f"{t.player.first_name} {t.player.last_name}".strip()}
                for t in tasks if t.date == day]

    return {
        "today": {"date": d.isoformat(), "tasks": rows(d)},
        "yesterday": {"date": y.isoformat(), "tasks": rows(y)},
        "players": [{"id": str(p.id), "name": f"{p.first_name} {p.last_name}".strip()} for p in players],
        "flags": player_flags({t.player_id for t in tasks}),
        "editable_area_ids": [str(i) for i in editable_area_ids(request.user, club)],
    }


@router.get("/player/{uuid:player_id}")
def player_plan(request, player_id: UUID, weeks: int = 4, club_id: UUID | None = None):
    """Su semana actual (tareas por día) y el cumplimiento de las últimas
    `weeks` semanas por área. Para el perfil del jugador."""
    from datetime import timedelta

    from django.utils import timezone

    from api.scoping import scope_players
    from core.models import Player

    from .models import KineTask
    from .week import monday_of

    club = _club(request, club_id)
    player = scope_players(Player.objects.filter(category__club=club), get_membership(request.user)).filter(
        pk=player_id).first()
    if player is None:
        raise HttpError(404, "Jugador no encontrado.")
    weeks = max(1, min(weeks, 12))
    this_monday = monday_of(timezone.localdate())
    since = this_monday - timedelta(weeks=weeks - 1)
    visible = visible_area_ids(request.user, club)
    tasks = list(KineTask.objects.filter(player=player, date__gte=since, date__lt=this_monday + timedelta(days=7),
                                         area_id__in=visible)
                 .select_related("area", "protocol", "responsable").order_by("date", "area__sort_order"))
    out_weeks = []
    for i in range(weeks):
        start = since + timedelta(weeks=i)
        ts = [t for t in tasks if start <= t.date < start + timedelta(days=7)]
        by_area: dict = {}
        for t in ts:
            a = by_area.setdefault(t.area_id, {"area": {"id": str(t.area_id), "name": t.area.name, "color": t.area.color},
                                               "planned": 0, "done": 0, "partial": 0, "not_done": 0, "_prog": []})
            a[t.status] += 1
            p = task_out(t)["progress"]
            if p is not None:
                a["_prog"].append(p)
        areas = []
        for a in by_area.values():
            prog = a.pop("_prog")
            a["compliance"] = round(sum(prog) / len(prog), 3) if prog else None
            a["total"] = a["planned"] + a["done"] + a["partial"] + a["not_done"]
            areas.append(a)
        out_weeks.append({"start": start.isoformat(), "areas": areas, "total": len(ts)})
    current = [task_out(t) for t in tasks if t.date >= this_monday]
    return {"player": {"id": str(player.id), "name": f"{player.first_name} {player.last_name}".strip(),
                       "category_id": str(player.category_id)},
            "this_week": {"start": this_monday.isoformat(), "tasks": current},
            "weeks": list(reversed(out_weeks))}


@router.get("/compliance")
def compliance(request, category_id: UUID, desde: str = "", hasta: str = "", area: UUID | None = None,
               club_id: UUID | None = None):
    """Cumplimiento de lo planificado en un período (PLAN §7.5).

    * `registro`: de las tareas ya vencidas (fecha ≤ hoy), cuántas tienen
      registro — sin registro no es 0 %, pero sí es trabajo pendiente.
    * `cumplimiento`: promedio del progreso de las tareas registradas
      (no realizada = 0 %).
    Por área, por profesional (responsable), por jugador, motivos de no
    realizada y actividades más planificadas."""
    from collections import Counter, defaultdict
    from datetime import timedelta

    from django.utils import timezone

    from .models import KineTask, KineTaskItem
    from .progress import task_progress

    club = _club(request, club_id)
    cat = _category(request, club, category_id)
    today = timezone.localdate()
    hasta_d = _parse_day(hasta) if hasta else today
    desde_d = _parse_day(desde) if desde else hasta_d - timedelta(days=27)
    if desde_d > hasta_d:
        raise HttpError(400, "«Desde» no puede ser posterior a «Hasta».")
    visible = visible_area_ids(request.user, club)
    qs = (KineTask.objects.filter(week__category=cat, date__gte=desde_d, date__lte=hasta_d, area_id__in=visible)
          .select_related("area", "responsable", "player").prefetch_related("items__activity"))
    if area:
        qs = qs.filter(area_id=area)
    tasks = list(qs)

    from .progress import bucket, bucket_add, bucket_close as close

    def add(b, t, prog):
        bucket_add(b, t, prog, today)

    total = bucket()
    by_area: dict = defaultdict(bucket)
    by_resp: dict = defaultdict(bucket)
    by_player: dict = defaultdict(bucket)
    by_week: dict = defaultdict(bucket)
    meta_area, meta_resp, meta_player = {}, {}, {}
    reasons = Counter()
    for t in tasks:
        prog = task_progress(t)
        add(total, t, prog)
        add(by_area[t.area_id], t, prog)
        meta_area[t.area_id] = {"id": str(t.area_id), "name": t.area.name, "color": t.area.color}
        rk = t.responsable_id or 0
        add(by_resp[rk], t, prog)
        meta_resp[rk] = (t.responsable.get_full_name() or t.responsable.username) if t.responsable_id else "Sin responsable"
        add(by_player[t.player_id], t, prog)
        meta_player[t.player_id] = f"{t.player.first_name} {t.player.last_name}".strip()
        wk = t.date - timedelta(days=t.date.weekday())
        add(by_week[wk], t, prog)
        if t.status == KineTask.STATUS_NOT_DONE:
            reasons[t.reason or "Sin motivo"] += 1
    acts = Counter()
    for it in KineTaskItem.objects.filter(task__in=tasks).select_related("activity"):
        acts[it.activity.name] += 1

    # Detalle por jugador: cada tarea con lo prescrito y lo hecho (para ver
    # QUÉ se hizo, qué no y qué se hizo distinto, no sólo el porcentaje).
    detail: dict = defaultdict(list)
    for t in sorted(tasks, key=lambda x: (x.date, x.area.sort_order)):
        detail[t.player_id].append(task_out(t))
    players = sorted(({"player_id": str(k), "name": meta_player[k], **close(v), "tasks": detail[k]}
                      for k, v in by_player.items()),
                     key=lambda r: (r["compliance"] if r["compliance"] is not None else 2, -r["not_done"], r["name"]))
    return {
        "desde": desde_d.isoformat(), "hasta": hasta_d.isoformat(),
        "total": close(total),
        "areas": sorted(({"area": meta_area[k], **close(v)} for k, v in by_area.items()),
                        key=lambda r: -r["total"]),
        "responsables": sorted(({"name": meta_resp[k], **close(v)} for k, v in by_resp.items()),
                               key=lambda r: -r["total"]),
        "players": players,
        "weeks": [{"start": k.isoformat(), **close(v)} for k, v in sorted(by_week.items())],
        "reasons": [{"reason": r, "count": n} for r, n in reasons.most_common()],
        "activities": [{"name": n, "count": c} for n, c in acts.most_common(10)],
    }


# Sesiones y microciclos por jugador (hoja de sesión, microciclo, bitácora).
from . import api_sessions  # noqa: E402

router.add_router("", api_sessions.router)
