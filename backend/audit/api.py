"""Configuraciones › Registro: the club's change log, access log and backups.

Same audience as Usuarios (`auth.view_user`: the club's Administrador and
superusers). A club manager sees only his club; a superuser picks one.
"""
from __future__ import annotations

import csv
import io
from datetime import date, datetime, time, timedelta

from django.http import HttpResponse
from django.utils import timezone
from ninja import Router, Schema
from ninja.errors import HttpError

from api.scoping import get_membership

from .access import KIND_LABEL
from .models import AccessEvent, BackupRun, ChangeEvent

router = Router(tags=["registro"])
PAGE = 100

MODEL_LABEL = {
    "exams.ExamResult": "Evaluación", "exams.Episode": "Lesión", "exams.EpisodeNote": "Bitácora de lesión",
    "core.Player": "Jugador", "core.DailyNote": "Nota diaria", "core.KineDailyEntry": "Plan kinésico",
    "core.PlayerCallUp": "Convocatoria", "core.Contract": "Contrato", "attachments.Attachment": "Adjunto",
    "core.StaffMembership": "Accesos de usuario", "auth.User": "Usuario", "core.Club": "Club",
    "kine_plan.KineTask": "Planificación kinésica", "kine_plan.KineTaskItem": "Ejercicio planificado",
    "kine_plan.KineActivity": "Maestro de ejercicios", "kine_plan.KineProtocol": "Protocolo kinésico",
    "kine_plan.KineArea": "Área kinésica", "kine_plan.KineSession": "Sesión kinésica",
    "kine_plan.KineCycle": "Microciclo kinésico", "kine_plan.KineCycleDay": "Microciclo kinésico",
    "kine_plan.KineWeek": "Objetivo semana kinésica",
}
ACTION_LABEL = dict(ChangeEvent.ACTIONS)


def _club(request, club_id: str | None) -> str:
    u = request.user
    if not (u.is_superuser or u.has_perm("auth.view_user")):
        raise HttpError(403, "Solo los administradores del club ven el registro.")
    m = get_membership(u)
    if m is not None:
        return str(m.club_id)
    if not club_id:
        raise HttpError(400, "Elige un club.")
    return club_id


# "Usuario" picker: everyone, only people (hides the automatic syncs, alerts
# and AI calls logged as Sistema), only Sistema, or one person's email.
PERSONAS, SISTEMA = "personas", "sistema"


def _by_actor(qs, quien: str):
    if not quien:
        return qs
    if quien == PERSONAS:
        return qs.exclude(actor_email="")
    if quien == SISTEMA:
        return qs.filter(actor_email="")
    return qs.filter(actor_email__iexact=quien)


def _filtered(qs, club, desde, hasta, usuario, jugador, quien=""):
    qs = _by_actor(qs.filter(club_id=club), quien)
    tz = timezone.get_current_timezone()
    if desde:
        qs = qs.filter(at__gte=timezone.make_aware(datetime.combine(desde, time.min), tz))
    if hasta:
        qs = qs.filter(at__lt=timezone.make_aware(datetime.combine(hasta + timedelta(days=1), time.min), tz))
    if usuario:
        qs = qs.filter(actor_email__icontains=usuario)
    if jugador:
        qs = qs.filter(player_name__icontains=jugador) if len(jugador) != 36 else qs.filter(player_id=jugador)
    return qs


def _change_row(e: ChangeEvent) -> dict:
    return {
        "id": e.id, "at": e.at.isoformat(), "action": e.action, "action_label": ACTION_LABEL.get(e.action, e.action),
        "model": e.model, "model_label": MODEL_LABEL.get(e.model, e.model), "object_id": e.object_id,
        "object_label": e.object_label, "player_id": e.player_id, "player_name": e.player_name,
        "actor": e.actor_email or ("Sistema" if e.source == "sistema" else e.source),
        "source": e.source, "ip": e.ip, "changes": e.changes,
    }


def _access_row(e: AccessEvent) -> dict:
    return {
        "id": e.id, "at": e.at.isoformat(), "kind": e.kind, "kind_label": KIND_LABEL.get(e.kind, e.kind),
        "player_id": e.player_id, "player_name": e.player_name, "actor": e.actor_email or "Sistema",
        "ip": e.ip, "path": e.path, "detail": e.detail,
    }


def _page(qs, before: int | None):
    if before:
        qs = qs.filter(id__lt=before)
    rows = list(qs.order_by("-id")[:PAGE + 1])
    return rows[:PAGE], len(rows) > PAGE


@router.get("/changes")
def changes(request, club_id: str | None = None, desde: date | None = None, hasta: date | None = None,
            usuario: str = "", jugador: str = "", accion: str = "", quien: str = "",
            before: int | None = None):
    club = _club(request, club_id)
    qs = _filtered(ChangeEvent.objects.all(), club, desde, hasta, usuario, jugador, quien)
    if accion in ACTION_LABEL:
        qs = qs.filter(action=accion)
    rows, more = _page(qs, before)
    return {"rows": [_change_row(e) for e in rows], "more": more}


@router.get("/access")
def access(request, club_id: str | None = None, desde: date | None = None, hasta: date | None = None,
           usuario: str = "", jugador: str = "", tipo: str = "", quien: str = "",
           before: int | None = None):
    club = _club(request, club_id)
    qs = _filtered(AccessEvent.objects.all(), club, desde, hasta, usuario, jugador, quien)
    if tipo:
        qs = qs.filter(kind=tipo)
    rows, more = _page(qs, before)
    return {"rows": [_access_row(e) for e in rows], "more": more,
            "kinds": [{"id": k, "label": v} for k, v in KIND_LABEL.items()]}


def _names(emails) -> dict[str, str]:
    from django.contrib.auth import get_user_model

    out = {}
    for u in get_user_model().objects.filter(email__in=list(emails)):
        full = f"{u.first_name} {u.last_name}".strip()
        out[u.email.lower()] = full or u.email
    return out


@router.get("/actors")
def actors(request, club_id: str | None = None):
    """Everyone who appears in this club's logs, for the "Usuario" picker."""
    club = _club(request, club_id)
    emails = {e.lower() for e in ChangeEvent.objects.filter(club_id=club).exclude(actor_email="")
              .values_list("actor_email", flat=True).distinct()}
    emails |= {e.lower() for e in AccessEvent.objects.filter(club_id=club).exclude(actor_email="")
               .values_list("actor_email", flat=True).distinct()}
    names = _names(emails)
    rows = [{"email": e, "name": names.get(e, e)} for e in emails]
    return sorted(rows, key=lambda r: (r["name"].lower(), r["email"]))


# Not "using the platform": signing in, and the AI calls a screen makes.
TOP_IGNORED_KINDS = ("ingreso", "ia")
TOP_DEFAULT_DAYS = 30


@router.get("/top")
def top_users(request, club_id: str | None = None, desde: date | None = None,
              hasta: date | None = None, limit: int = 3):
    """The people who used the platform most in the period: records they
    created/edited/deleted plus player records and reports they opened.
    Sistema (syncs, alerts, AI) is left out. No dates = the last 30 days."""
    from django.db.models import Count

    club = _club(request, club_id)
    default_period = not desde and not hasta
    if default_period:
        desde = timezone.localdate() - timedelta(days=TOP_DEFAULT_DAYS - 1)
    changes = (_filtered(ChangeEvent.objects.all(), club, desde, hasta, "", "", PERSONAS)
               .values("actor_email").annotate(n=Count("id")))
    views = (_filtered(AccessEvent.objects.exclude(kind__in=TOP_IGNORED_KINDS), club, desde, hasta,
                       "", "", PERSONAS)
             .values("actor_email").annotate(n=Count("id")))
    tally: dict[str, dict] = {}
    for r in changes:
        tally.setdefault(r["actor_email"].lower(), {"changes": 0, "views": 0})["changes"] += r["n"]
    for r in views:
        tally.setdefault(r["actor_email"].lower(), {"changes": 0, "views": 0})["views"] += r["n"]
    ranked = sorted(tally.items(), key=lambda kv: (-(kv[1]["changes"] + kv[1]["views"]), kv[0]))
    ranked = ranked[:max(1, min(limit, 10))]
    names = _names(e for e, _ in ranked)
    return {
        "desde": desde.isoformat() if desde else None,
        "hasta": hasta.isoformat() if hasta else None,
        "default_period": default_period,
        "rows": [{"email": e, "name": names.get(e, e), **c, "total": c["changes"] + c["views"]}
                 for e, c in ranked],
    }


def _csv(name: str, header: list[str], rows) -> HttpResponse:
    buf = io.StringIO()
    buf.write("﻿")  # Excel opens UTF-8 with accents correctly
    w = csv.writer(buf, delimiter=";")
    w.writerow(header)
    w.writerows(rows)
    resp = HttpResponse(buf.getvalue(), content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="{name}"'
    return resp


def _local(dt_) -> str:
    return timezone.localtime(dt_).strftime("%Y-%m-%d %H:%M:%S")


@router.get("/changes.csv")
def changes_csv(request, club_id: str | None = None, desde: date | None = None, hasta: date | None = None,
                usuario: str = "", jugador: str = "", accion: str = "", quien: str = ""):
    club = _club(request, club_id)
    qs = _filtered(ChangeEvent.objects.all(), club, desde, hasta, usuario, jugador, quien)
    if accion in ACTION_LABEL:
        qs = qs.filter(action=accion)
    rows = ([_local(e.at), e.actor_email or e.source, ACTION_LABEL.get(e.action, e.action),
             MODEL_LABEL.get(e.model, e.model), e.object_label, e.player_name, e.object_id,
             _changes_text(e), e.ip] for e in qs.order_by("-id").iterator())
    return _csv("registro-cambios.csv",
                ["Fecha", "Usuario", "Acción", "Tipo", "Registro", "Jugador", "ID registro", "Cambios", "IP"], rows)


@router.get("/access.csv")
def access_csv(request, club_id: str | None = None, desde: date | None = None, hasta: date | None = None,
               usuario: str = "", jugador: str = "", tipo: str = "", quien: str = ""):
    club = _club(request, club_id)
    qs = _filtered(AccessEvent.objects.all(), club, desde, hasta, usuario, jugador, quien)
    if tipo:
        qs = qs.filter(kind=tipo)
    rows = ([_local(e.at), e.actor_email or "Sistema", KIND_LABEL.get(e.kind, e.kind), e.player_name,
             e.detail or e.path, e.ip] for e in qs.order_by("-id").iterator())
    return _csv("registro-accesos.csv", ["Fecha", "Usuario", "Acción", "Jugador", "Detalle", "IP"], rows)


def _changes_text(e: ChangeEvent) -> str:
    if e.action != ChangeEvent.UPDATE:
        return "" if e.action == ChangeEvent.CREATE else "Contenido al borrar: " + _short(e.changes)
    return " | ".join(f"{k}: {_short(v[0])} → {_short(v[1])}" for k, v in e.changes.items()
                      if isinstance(v, list) and len(v) == 2)


def _short(v) -> str:
    s = "—" if v in (None, "") else str(v)
    return s if len(s) <= 300 else s[:297] + "…"


@router.get("/backups")
def backups(request, club_id: str | None = None):
    _club(request, club_id)
    runs = list(BackupRun.objects.all()[:14])
    last_ok = BackupRun.objects.filter(status=BackupRun.OK).first()
    return {
        "last_ok": _backup_row(last_ok) if last_ok else None,
        "runs": [_backup_row(r) for r in runs],
        "retention": {"daily_days": 35, "monthly_months": 13},
    }


def _backup_row(r: BackupRun) -> dict:
    return {"started_at": r.started_at.isoformat(), "finished_at": r.finished_at.isoformat() if r.finished_at else None,
            "status": r.status, "size_bytes": r.size_bytes, "tables": r.tables,
            "error": r.error[:300] if r.status != BackupRun.OK else ""}


# ── Administración › Privacidad e IA ─────────────────────────────────────

class AiSettingsIn(Schema):
    ai_enabled: bool


def _ai_settings(club_id: str) -> dict:
    from collections import Counter

    from core.models import Club
    from dashboards import ai_privacy

    club = Club.objects.get(pk=club_id)
    since = timezone.now() - timedelta(days=30)
    details = AccessEvent.objects.filter(club_id=club_id, kind="ia", at__gte=since).values_list("detail", flat=True)
    by_feature = Counter(d.split(" · ")[0] for d in details)
    return {
        "club_id": str(club.pk), "club_name": club.name, "ai_enabled": club.ai_enabled,
        "pseudonymized": ai_privacy.enabled(),
        "sends_30d": sum(by_feature.values()),
        "by_feature": [{"feature": f, "count": n} for f, n in by_feature.most_common()],
    }


@router.get("/ai-settings")
def ai_settings(request, club_id: str | None = None):
    return _ai_settings(_club(request, club_id))


@router.put("/ai-settings")
def set_ai_settings(request, payload: AiSettingsIn, club_id: str | None = None):
    from core.models import Club

    club = _club(request, club_id)
    u = request.user
    if not (u.is_superuser or u.has_perm("auth.change_user")):
        raise HttpError(403, "Solo los administradores del club pueden cambiar esta opción.")
    c = Club.objects.get(pk=club)
    if c.ai_enabled != payload.ai_enabled:
        c.ai_enabled = payload.ai_enabled
        c.save(update_fields=["ai_enabled"])  # audited: core.Club is a tracked model
    return _ai_settings(club)
