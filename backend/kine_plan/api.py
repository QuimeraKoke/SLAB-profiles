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

from . import excel
from .models import KineActivity, KineArea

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
        "reasons": [],
        "can_coordinate": is_coordinator(request.user),
        "editable_area_ids": [str(i) for i in editable_area_ids(request.user, club)],
    }


# ── maestro de ejercicios ───────────────────────────────────────────────────

class ActivityIn(Schema):
    name: str
    area_ids: list[UUID]
    kind: str = KineActivity.KIND_SERIES
    region: str = ""
    tags: list[str] = []
    sets: int | None = None
    reps: str = ""
    duration_min: Decimal | None = None
    load: Decimal | None = None
    load_unit: str = ""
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
        "region": a.region, "tags": a.tags or [], "sets": a.sets, "reps": a.reps,
        "duration_min": float(a.duration_min) if a.duration_min is not None else None,
        "load": float(a.load) if a.load is not None else None, "load_unit": a.load_unit,
        "rest_sec": a.rest_sec, "equipment": a.equipment, "instructions": a.instructions,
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
    data["tags"] = [t.strip() for t in payload.tags if t.strip()]
    url = (payload.media_url or "").strip()
    if url and not url.lower().startswith(("http://", "https://")):
        url = "https://" + url
    data["media_url"] = url
    return {"data": data, "areas": areas}


@router.get("/activities")
def list_activities(request, club_id: UUID | None = None, q: str = "", area: UUID | None = None,
                    kind: str = "", include_inactive: bool = False):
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
