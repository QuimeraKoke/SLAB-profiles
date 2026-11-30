"""Las cifras de una lesión, calculadas desde sus fechas — una sola definición.

Antes "días perdidos", "partidos perdidos" y la severidad se escribían a mano en
el formulario, y cada pantalla medía distinto: el Daily y Disponibilidad desde
`diagnosed_at`, los informes desde `started_at`, algunos hasta el alta y otros
hasta "disponible para citar". Ahora todas leen esto:

* **Inicio** = `Episode.started_at` (el día de la lesión; editable).
* **RTT** = primer registro en etapa RTT o posterior (vuelta al entrenamiento).
* **RTP** = "disponible para citar" (`available_at`) o, sin ella, el primer
  registro en etapa RTP o posterior.
* **Alta** = `Episode.ended_at` (cierre médico; editable).
* **Días perdidos** (Fuller et al. 2006) = de Inicio a la vuelta a la
  disponibilidad completa: RTP, o el alta si no hay RTP, o hoy si sigue fuera.
* **Partidos perdidos** = partidos de su categoría jugados en ese tramo.
* **Severidad** = bandas de Fuller sobre los días perdidos. Mientras la lesión
  sigue en curso es PROVISORIA: crece con los días.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any, Iterable

from django.utils import timezone

from core.localtime import local_date
from exams.models import Episode, ExamResult


def fuller(dias: int | None) -> str | None:
    """Bandas de tiempo perdido de Fuller et al. (2006)."""
    if dias is None:
        return None
    if dias <= 0:
        return "Sin tiempo perdido"
    return ("Minima" if dias <= 3 else "Leve" if dias <= 7
            else "Moderada" if dias <= 28 else "Severa")


FULLER_LABEL = {"Minima": "Mínima"}


def _d(dt: datetime | None) -> date | None:
    return timezone.localtime(dt).date() if dt else None


# Etapas con el nombre antiguo (antes de las 6 etapas clínicas). Siguen en
# registros de prod (U. de Chile: ~80) y en la demo.
LEGACY_STAGE = {"injured": "aguda", "recovery": "intermedia", "reintegration": "rtt"}


def _stage_order(template) -> list[str]:
    cfg = template.episode_config or {}
    field = next((f for f in (template.config_schema or {}).get("fields", [])
                  if f.get("key") == cfg.get("stage_field")), None)
    return [o for o in ((field or {}).get("options") or []) if o != cfg.get("closed_stage")]


def _first_at_or_after(results: list[tuple[datetime, str]], order: list[str], stage: str) -> date | None:
    """Fecha del primer registro en `stage` o en una etapa clínica posterior.

    El alta NO cuenta: una lesión que pasó de "aguda" directo al alta no tuvo
    un RTT registrado, y mostrar el alta como RTT sería inventar la fecha."""
    if stage not in order:
        return None
    desde = order.index(stage)
    for at, st in results:
        st = LEGACY_STAGE.get(st, st)
        if st in order and order.index(st) >= desde:
            return _d(at)
    return None


def metrics_for(episodes: Iterable[Episode], today: date | None = None) -> dict[Any, dict]:
    """{episode.pk: cifras}, con dos consultas para cualquier cantidad."""
    from events.models import Event

    eps = list(episodes)
    if not eps:
        return {}
    today = today or timezone.localdate()

    stages: dict = defaultdict(list)
    for eid, at, data in (ExamResult.objects.filter(episode__in=eps)
                          .order_by("recorded_at", "created_at")
                          .values_list("episode_id", "recorded_at", "result_data")):
        stages[eid].append((at, data or {}))

    base: dict = {}
    for ep in eps:
        stage_field = (ep.template.episode_config or {}).get("stage_field") or "stage"
        order = _stage_order(ep.template)
        rs = [(at, str(d.get(stage_field) or "")) for at, d in stages.get(ep.pk, [])]
        inicio = _d(ep.started_at)
        rtt = _first_at_or_after(rs, order, "rtt")
        rtp = _d(ep.available_at) or _first_at_or_after(rs, order, "rtp")
        alta = _d(ep.ended_at) if ep.status == Episode.STATUS_CLOSED else None
        retorno = rtp or alta
        en_curso = retorno is None
        fin = retorno or today
        dias = max(0, (fin - inicio).days)
        base[ep.pk] = {
            "inicio": inicio, "rtt": rtt, "rtp": rtp, "alta": alta,
            "dias_rtt": (rtt - inicio).days if rtt else None,
            "dias_rtp": (rtp - inicio).days if rtp else None,
            "dias_alta": (alta - inicio).days if alta else None,
            "dias_perdidos": dias,
            "en_curso": en_curso,
            "severidad": fuller(dias),
            "partidos_perdidos": 0,
            "_cat": ep.player.category_id, "_fin": fin,
        }

    # Partidos: los de la categoría del jugador, ya jugados, en [inicio, retorno).
    cats = {m["_cat"] for m in base.values() if m["_cat"]}
    if cats:
        lo = min(m["inicio"] for m in base.values())
        hi = max(m["_fin"] for m in base.values())
        tz = timezone.get_current_timezone()
        partidos: dict = defaultdict(list)
        for cat, at in (Event.objects.filter(
                event_type=Event.TYPE_MATCH, category_id__in=cats,
                starts_at__gte=timezone.make_aware(datetime.combine(lo, datetime.min.time()), tz),
                starts_at__lt=timezone.make_aware(datetime.combine(hi + timedelta(days=1), datetime.min.time()), tz),
                starts_at__lte=timezone.now())
                .values_list("category_id", "starts_at")):
            # Día del partido en hora del club: uno de las 21:30 ya es mañana en UTC.
            partidos[cat].append(local_date(at))
        for m in base.values():
            m["partidos_perdidos"] = sum(1 for d in partidos.get(m["_cat"], []) if m["inicio"] <= d < m["_fin"]
                                         or (m["en_curso"] and d == m["_fin"]))
    for m in base.values():
        m.pop("_cat"), m.pop("_fin")
    return base


def metrics(episode: Episode, today: date | None = None) -> dict:
    return metrics_for([episode], today)[episode.pk]


def as_json(m: dict) -> dict:
    return {k: (v.isoformat() if isinstance(v, date) else v) for k, v in m.items()}


# ── Lesiones abiertas sin actualizar ───────────────────────────────────────
#
# Una lesión abierta que nadie toca hace semanas suele ser una lesión que se
# olvidó cerrar (2026-11: 17 en formativo, cargadas sin fecha de alta, dejaban
# a jugadores que ya jugaban como "Lesionado"). Se avisa — "¿sigue
# lesionado?" — en el Daily, Disponibilidad, la ficha y el planificador.
# Configurable con INJURY_STALE_DAYS (por defecto 30).

def stale_days_threshold() -> int:
    from django.conf import settings
    return int(getattr(settings, "INJURY_STALE_DAYS", 30) or 30)


def last_updates(episode_ids) -> dict:
    """{episode_id: fecha de la última actualización} = el registro más
    reciente o la última entrada de bitácora, lo que sea posterior."""
    from django.db.models import Max

    from exams.models import EpisodeNote

    ids = list(episode_ids)
    out: dict = {}
    for eid, at in (ExamResult.objects.filter(episode_id__in=ids).values("episode_id")
                    .annotate(m=Max("recorded_at")).values_list("episode_id", "m")):
        out[eid] = _d(at)
    for eid, d in (EpisodeNote.objects.filter(episode_id__in=ids).values("episode")
                   .annotate(m=Max("entry_date")).values_list("episode", "m")):
        if d and (eid not in out or d > out[eid]):
            out[eid] = d
    return out


def staleness(last_update: date | None, today: date | None = None) -> int | None:
    """Días sin actualizar si superan el umbral; None si está al día."""
    if last_update is None:
        return None
    today = today or timezone.localdate()
    days = (today - last_update).days
    return days if days > stale_days_threshold() else None
