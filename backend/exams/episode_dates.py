"""Corregir el inicio y el alta de una lesión.

**Inicio** (`started_at`) se guarda tal cual: no se deriva de nada después de
creado el episodio.

**Alta** (`ended_at`) SÍ se deriva: `refresh_episode_from_results` la pone en la
fecha del registro que cerró la lesión, y la recalcula cada vez que se toca un
registro. Si sólo se escribiera `ended_at`, el próximo refresh la pisaría. Por
eso se mueve la fecha del registro de cierre —el alta queda en un solo lugar—
y se exige que siga siendo el último registro: un alta anterior a la última
actualización dejaría de ser "el estado actual" y reabriría la lesión.

Los episodios cerrados a la fuerza (PATCH status=closed, sin registro de
cierre) no tienen de dónde derivarse: ahí se escribe `ended_at` directo.

"Disponible para citar" se mueve junto con el alta sólo cuando era la misma
fecha (la puso "Dar de alta"); una disponibilidad registrada aparte se respeta.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_date

from exams.models import Episode, ExamResult


def _parse(value: str, label: str) -> date:
    d = parse_date((value or "").strip()[:10])
    if d is None:
        raise ValueError(f"{label} inválida (formato AAAA-MM-DD).")
    if d > timezone.localdate():
        raise ValueError(f"{label} no puede ser futura.")
    return d


def _noon(d: date) -> datetime:
    return timezone.make_aware(datetime.combine(d, datetime.min.time().replace(hour=12)),
                               timezone.get_current_timezone())


def _local(dt: datetime) -> date:
    return timezone.localtime(dt).date()


@transaction.atomic
def set_dates(episode: Episode, *, started: str | None = None, ended: str | None = None) -> None:
    from exams.episode_lifecycle import latest_result, refresh_episode_from_results

    new_start = _parse(started, "La fecha de inicio") if started else None
    new_end = _parse(ended, "La fecha de alta") if ended else None

    if new_end is not None and episode.status != Episode.STATUS_CLOSED:
        raise ValueError("La lesión sigue abierta: el alta se registra con «Dar de alta».")

    start = new_start or _local(episode.started_at)
    end = new_end or (_local(episode.ended_at) if episode.status == Episode.STATUS_CLOSED and episode.ended_at else None)
    if end is not None and start > end:
        raise ValueError("El inicio no puede ser posterior al alta.")
    if new_start is not None and episode.available_at and new_start > _local(episode.available_at):
        raise ValueError("El inicio no puede ser posterior a «disponible para citar».")

    if new_start is not None and new_start != _local(episode.started_at):
        episode.started_at = _noon(new_start)
        episode.save(update_fields=["started_at", "updated_at"])

    if new_end is None or new_end == _local(episode.ended_at):
        return

    old_end = episode.ended_at
    cfg = episode.template.episode_config or {}
    closing = latest_result(episode)
    stage_field, closed_stage = cfg.get("stage_field"), cfg.get("closed_stage")
    is_closing = bool(closing and stage_field and closed_stage
                      and str((closing.result_data or {}).get(stage_field) or "") == closed_stage)

    if is_closing:
        previous = (ExamResult.objects.filter(episode=episode).exclude(pk=closing.pk)
                    .order_by("-recorded_at", "-created_at").first())
        if previous and new_end < _local(previous.recorded_at):
            raise ValueError(
                f"El alta no puede ser anterior a la última actualización de la lesión "
                f"({_local(previous.recorded_at):%d/%m/%Y}).")
        at = _noon(new_end)
        if previous and at <= previous.recorded_at:
            at = previous.recorded_at + timedelta(seconds=1)
        closing.recorded_at = at
        closing.save(update_fields=["recorded_at"])
        refresh_episode_from_results(episode)
        episode.refresh_from_db()
    else:
        episode.ended_at = _noon(new_end)
        episode.save(update_fields=["ended_at", "updated_at"])

    if old_end and episode.available_at and _local(episode.available_at) == _local(old_end):
        episode.available_at = episode.ended_at
        episode.save(update_fields=["available_at", "updated_at"])


def sync_start_from_data(episode: Episode, result_data: dict) -> bool:
    """Si un registro nuevo de la lesión trae una fecha de lesión distinta del
    inicio actual, el inicio pasa a esa fecha. Devuelve True si cambió."""
    raw = (result_data or {}).get("diagnosed_at")
    d = parse_date(str(raw)[:10]) if raw else None
    if d is None or d == _local(episode.started_at):
        return False
    set_dates(episode, started=d.isoformat())
    episode.refresh_from_db()
    return True
