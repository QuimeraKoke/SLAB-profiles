"""Inventario: cuánto se entregó en un período (hoy, medicinas).

Pedido del cuerpo médico de U. de Chile (2026-11): ya se registra cuánto
recibe cada jugador, así que se puede saber cuánto salió del botiquín. Es un
inventario de CONSUMO, no de stock: no hay compras ni saldo.

Fuente: la plantilla "medicacion" (campos `cantidad` + `presentacion`, desde el
tablero de 2026-11). Un registro cuenta en el período por su fecha de inicio
(o, sin ella, por cuándo se registró). Los anteriores a los campos nuevos no
tienen cantidad: se cuentan como prescripciones "sin cantidad", no como cero.

Suplementos queda para cuando Nutrición comparta su planilla.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from uuid import UUID

from django.utils import timezone
from ninja import Router
from ninja.errors import HttpError

from api.scoping import get_membership, scope_categories, scope_players, scope_templates
from core.models import Category, Player
from exams.models import ExamResult, ExamTemplate

router = Router(tags=["inventario"])

SLUG = "medicacion"


def _as_date(v) -> date | None:
    if isinstance(v, str) and len(v) >= 10:
        try:
            return date.fromisoformat(v[:10])
        except ValueError:
            return None
    return None


def _num(v) -> float | None:
    try:
        n = float(v)
    except (TypeError, ValueError):
        return None
    return n if n >= 0 else None


@router.get("/medicinas")
def medicinas(request, category_id: UUID, desde: date | None = None, hasta: date | None = None,
              jugador: UUID | None = None):
    u = request.user
    if not (u.is_superuser or u.has_perm("exams.add_examresult")):
        raise HttpError(403, "No tienes permiso para ver el inventario.")
    membership = get_membership(u)
    category = scope_categories(Category.objects.all(), membership).filter(id=category_id).first()
    if category is None:
        raise HttpError(404, "Categoría no encontrada.")
    templates = scope_templates(ExamTemplate.objects.filter(slug=SLUG), membership).filter(
        department__club=category.club)
    if not templates.exists():
        raise HttpError(403, "No tienes acceso a Medicación.")

    hasta = hasta or timezone.localdate()
    desde = desde or (hasta - timedelta(days=29))
    if desde > hasta:
        raise HttpError(400, "«Desde» no puede ser posterior a «Hasta».")

    players = scope_players(Player.objects.all(), membership).filter(category=category)
    if jugador:
        players = players.filter(id=jugador)
    names = {p.id: f"{p.first_name} {p.last_name}".strip() for p in players}

    active = templates.filter(is_active_version=True).first() or templates.first()
    med_field = next((f for f in (active.config_schema or {}).get("fields", []) if f.get("key") == "medicamento"), {})
    risk = med_field.get("option_risk") or {}
    labels = med_field.get("option_labels") or {}

    # Margen de un año hacia atrás por `recorded_at`: el filtro fino es por la
    # fecha de inicio, que vive en el JSON.
    qs = (ExamResult.objects
          .filter(template__in=templates, player_id__in=list(names))
          .filter(recorded_at__date__gte=desde - timedelta(days=366),
                  recorded_at__date__lte=hasta + timedelta(days=1))
          .values_list("player_id", "recorded_at", "result_data"))

    rows: dict = {}
    por_jugador: dict = defaultdict(lambda: {"prescripciones": 0, "unidades": 0.0})
    total = {"prescripciones": 0, "con_cantidad": 0, "sin_cantidad": 0}
    for pid, rec, data in qs:
        data = data or {}
        d = _as_date(data.get("fecha_inicio")) or timezone.localtime(rec).date()
        if not (desde <= d <= hasta):
            continue
        med = str(data.get("medicamento") or "").strip()
        if not med:
            continue
        pres = str(data.get("presentacion") or "").strip()
        qty = _num(data.get("cantidad"))
        key = (med, pres if qty is not None else "")
        r = rows.setdefault(key, {
            "medicamento": labels.get(med, med), "presentacion": key[1],
            "wada": (risk.get(med) or "").upper() or None,
            "cantidad": 0.0, "prescripciones": 0, "sin_cantidad": 0, "jugadores": set(),
        })
        r["prescripciones"] += 1
        r["jugadores"].add(pid)
        total["prescripciones"] += 1
        if qty is None:
            r["sin_cantidad"] += 1
            total["sin_cantidad"] += 1
        else:
            r["cantidad"] += qty
            total["con_cantidad"] += 1
            por_jugador[pid]["unidades"] += qty
        por_jugador[pid]["prescripciones"] += 1

    items = sorted(
        ({**r, "jugadores": len(r["jugadores"]),
          "cantidad": round(r["cantidad"], 2) if r["prescripciones"] > r["sin_cantidad"] else None}
         for r in rows.values()),
        key=lambda r: (-(r["cantidad"] or 0), -r["prescripciones"], r["medicamento"]))
    return {
        "desde": desde.isoformat(), "hasta": hasta.isoformat(),
        "items": items,
        "por_jugador": sorted(
            ({"player_id": str(pid), "nombre": names.get(pid, ""), **v,
              "unidades": round(v["unidades"], 2)} for pid, v in por_jugador.items()),
            key=lambda r: (-r["prescripciones"], r["nombre"])),
        "total": total,
        "jugadores": [{"id": str(pid), "nombre": n} for pid, n in sorted(names.items(), key=lambda x: x[1])],
    }
