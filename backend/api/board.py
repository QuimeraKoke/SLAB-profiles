"""Modo tablero: los registros VIGENTES de cada jugador, editables en bloque.

Nació para Medicación. El médico no receta desde cero: mira qué toma cada
jugador, agrega, corrige o retira, y guarda todo junto. Por eso la pantalla
carga lo vigente y el guardado es un diff (crear / editar / borrar) que se
aplica en UNA transacción: o queda todo o no queda nada.

Qué es "vigente" lo dice la plantilla en `input_config["board"]`:

    {"start_field": "fecha_inicio", "end_field": "fecha_fin",
     "open_ended_days": 14,
     "title_field": "medicamento", "detail_fields": ["cantidad", "presentacion"],
     "risk_field": "medicamento"}

  - con fecha de fin: vigente hasta ese día inclusive;
  - sin fecha de fin: vigente `open_ended_days` desde su inicio (o desde que se
    registró, si tampoco tiene inicio). Sin este tope, una indicación a la que
    nadie le puso fin quedaría en el tablero para siempre.

Las alertas WADA se mantienen al día también al EDITAR y BORRAR: el signal sólo
mira las creaciones, y un tablero donde se puede cambiar el medicamento de una
receta dejaría una alerta "Pro Bextra: PROHIBIDO" sobre algo que ya es
paracetamol (o al revés, un prohibido sin alerta).
"""
from __future__ import annotations

from datetime import date
from uuid import UUID

from django.db import transaction
from django.utils import timezone
from ninja import Router, Schema
from ninja.errors import HttpError

from api.scoping import get_membership, scope_categories, scope_players, scope_templates
from core.models import Category, Player
from exams.calculations import compute_result_data
from exams.models import ExamResult, ExamTemplate

router = Router(tags=["tablero"])

DEFAULT_OPEN_ENDED_DAYS = 14


def _require(request, *codenames: str) -> None:
    user = request.user
    if not user or not user.is_authenticated:
        raise HttpError(401, "No autenticado.")
    if user.is_superuser:
        return
    for codename in codenames:
        if not user.has_perm(codename):
            raise HttpError(403, f"No tienes permiso para esta acción ({codename}).")


def _context(request, template_id: UUID, category_id: UUID):
    """Plantilla + categoría visibles para el usuario, con el tablero habilitado."""
    membership = get_membership(request.user)
    template = scope_templates(ExamTemplate.objects.all(), membership).filter(id=template_id).first()
    if template is None:
        raise HttpError(404, "Plantilla no encontrada.")
    if ExamTemplate.MODE_BOARD not in ((template.input_config or {}).get("input_modes") or []):
        raise HttpError(400, "Esta plantilla no habilita el tablero.")
    if template.is_episodic:
        raise HttpError(400, "Las plantillas por episodio no usan el tablero.")
    category = scope_categories(Category.objects.all(), membership).filter(id=category_id).first()
    if category is None:
        raise HttpError(404, "Categoría no encontrada.")
    if not template.applicable_categories.filter(pk=category.id).exists():
        raise HttpError(400, "La plantilla no aplica a esta categoría.")
    players = scope_players(Player.objects.all(), membership).filter(category=category, is_active=True)
    return template, category, players


def _board_cfg(template: ExamTemplate) -> dict:
    return (template.input_config or {}).get("board") or {}


def _as_date(v) -> date | None:
    if isinstance(v, date):
        return v
    if isinstance(v, str) and len(v) >= 10:
        try:
            return date.fromisoformat(v[:10])
        except ValueError:
            return None
    return None


def is_current(result: ExamResult, cfg: dict, today: date) -> bool:
    data = result.result_data or {}
    end = _as_date(data.get(cfg.get("end_field") or "fecha_fin"))
    if end is not None:
        return end >= today
    start = _as_date(data.get(cfg.get("start_field") or "fecha_inicio"))
    if start is None:
        start = timezone.localtime(result.recorded_at).date()
    days = int(cfg.get("open_ended_days") or DEFAULT_OPEN_ENDED_DAYS)
    return start <= today and (today - start).days < days


def _row(r: ExamResult) -> dict:
    return {"id": str(r.id), "player_id": str(r.player_id),
            "recorded_at": r.recorded_at.isoformat(), "result_data": r.result_data or {}}


@router.get("")
def board(request, template_id: UUID, category_id: UUID):
    # Es una pantalla para recetar: la ve quien puede cargar registros.
    _require(request, "exams.add_examresult")
    template, _category, players = _context(request, template_id, category_id)
    cfg = _board_cfg(template)
    today = timezone.localdate()
    plist = list(players.order_by("last_name", "first_name"))
    results = (ExamResult.objects
               .filter(template__family_id=template.family_id, player__in=plist)
               .order_by("recorded_at"))
    return {
        "players": [{"id": str(p.id), "first_name": p.first_name, "last_name": p.last_name}
                    for p in plist],
        "records": [_row(r) for r in results if is_current(r, cfg, today)],
        "open_ended_days": int(cfg.get("open_ended_days") or DEFAULT_OPEN_ENDED_DAYS),
    }


class BoardCreate(Schema):
    player_id: UUID
    result_data: dict


class BoardUpdate(Schema):
    id: UUID
    result_data: dict


class BoardSaveIn(Schema):
    template_id: UUID
    category_id: UUID
    create: list[BoardCreate] = []
    update: list[BoardUpdate] = []
    delete: list[UUID] = []


def _check_required(template: ExamTemplate, data: dict) -> None:
    for f in (template.config_schema or {}).get("fields", []) or []:
        if not isinstance(f, dict) or not f.get("required") or f.get("type") in ("calculated", "file"):
            continue
        if data.get(f["key"]) in (None, "", []):
            raise HttpError(400, f"Falta «{f.get('label') or f['key']}».")


def sync_medication_alert(result: ExamResult) -> bool:
    """Deja la alerta WADA de este registro igual a lo que dice ahora.

    Devuelve True si el registro queda con alerta activa."""
    from exams.signals import medication_alert_payload
    from goals.evaluator import _upsert_alert
    from goals.models import Alert, AlertSource, AlertStatus

    payload = medication_alert_payload(result.template, result.result_data, result.recorded_at)
    if payload is None:
        Alert.objects.filter(source_type=AlertSource.MEDICATION, source_id=result.id,
                             status=AlertStatus.ACTIVE).update(status=AlertStatus.RESOLVED)
        return False
    severity, message = payload
    _upsert_alert(player=result.player, source_type=AlertSource.MEDICATION, source_id=result.id,
                  severity=severity, message=message, source_recorded_at=result.recorded_at)
    return True


@router.post("")
def save_board(request, payload: BoardSaveIn):
    perms = []
    if payload.create:
        perms.append("exams.add_examresult")
    if payload.update:
        perms.append("exams.change_examresult")
    if payload.delete:
        perms.append("exams.delete_examresult")
    _require(request, *perms)
    if not (payload.create or payload.update or payload.delete):
        return {"created": 0, "updated": 0, "deleted": 0, "wada_alerts": 0}

    template, _category, players = _context(request, payload.template_id, payload.category_id)
    valid = {p.id: p for p in players}

    touched_ids = [u.id for u in payload.update] + list(payload.delete)
    if len(set(touched_ids)) != len(touched_ids):
        raise HttpError(400, "Un mismo registro viene dos veces.")
    existing = {r.id: r for r in ExamResult.objects.filter(
        id__in=touched_ids, template__family_id=template.family_id, player_id__in=valid.keys(),
    ).select_related("template", "player")}
    if len(existing) != len(touched_ids):
        raise HttpError(400, "Algún registro no existe o no pertenece a esta categoría.")
    for c in payload.create:
        if c.player_id not in valid:
            raise HttpError(400, "Algún jugador no pertenece a esta categoría.")
    for item in [*payload.create, *payload.update]:
        _check_required(template, item.result_data)

    from attachments.models import Attachment, AttachmentSource
    from goals.models import Alert, AlertSource, AlertStatus

    now = timezone.now()
    wada = 0
    with transaction.atomic():
        for c in payload.create:
            data, snap = compute_result_data(template, c.result_data, player=valid[c.player_id])
            # El signal de post_save levanta la alerta WADA de las creaciones.
            r = ExamResult.objects.create(player=valid[c.player_id], template=template,
                                          recorded_at=now, result_data=data, inputs_snapshot=snap)
            if Alert.objects.filter(source_type=AlertSource.MEDICATION, source_id=r.id,
                                    status=AlertStatus.ACTIVE).exists():
                wada += 1
        for u in payload.update:
            r = existing[u.id]
            data, snap = compute_result_data(r.template, u.result_data, player=r.player)
            r.result_data, r.inputs_snapshot = data, snap
            r.save(update_fields=["result_data", "inputs_snapshot"])
            wada += sync_medication_alert(r)
        for rid in payload.delete:
            r = existing[rid]
            for att in Attachment.objects.filter(source_type=AttachmentSource.EXAM_FIELD, source_id=r.id):
                att.file.delete(save=False)
                att.delete()
            Alert.objects.filter(source_type=AlertSource.MEDICATION, source_id=r.id,
                                 status=AlertStatus.ACTIVE).update(status=AlertStatus.RESOLVED)
            r.delete()
        if payload.create and not template.is_locked:
            template.is_locked = True
            template.save(update_fields=["is_locked"])

    return {"created": len(payload.create), "updated": len(payload.update),
            "deleted": len(payload.delete), "wada_alerts": wada}
