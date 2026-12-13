"""La semana kinésica: días con su etiqueta MD, jugadores y tareas.

Las etiquetas salen de los PARTIDOS de la categoría (Event tipo partido), con
la misma regla que Control de carga (`load_control.labels.label_days`: el
partido más cercano dentro de una semana). No depende de los microciclos de
carga — el Primer Equipo no tiene —.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta

from django.utils import timezone

from core.localtime import local_date, local_tz
from load_control.labels import label_days


def monday_of(d: date) -> date:
    return d - timedelta(days=d.weekday())


def week_days(category, start: date) -> list[dict]:
    """Los 7 días (lunes–domingo) con etiqueta MD y el partido del día."""
    from events.models import Event

    lo, hi = start - timedelta(days=7), start + timedelta(days=14)
    tz = local_tz()
    matches: dict[date, list[str]] = {}
    for at, title in (Event.objects.filter(
            event_type=Event.TYPE_MATCH, category=category,
            starts_at__gte=datetime.combine(lo, time.min, tz), starts_at__lt=datetime.combine(hi, time.min, tz))
            .values_list("starts_at", "title")):
        matches.setdefault(local_date(at), []).append(title)
    days = [start + timedelta(days=i) for i in range(7)]
    labels = label_days([(d, d in matches) for d in days],
                        outside_matches=[d for d in matches if d < start or d > days[-1]])
    today = timezone.localdate()
    return [{
        "date": d.isoformat(),
        "md": (labels.get(d) or ("", ""))[0],
        "match": " · ".join(matches.get(d, [])) or None,
        "is_today": d == today,
    } for d in days]


def md_labels(category, days: list[date]) -> dict[date, dict]:
    """{día: {"md": "MD-3", "match": "U. de Chile vs …"}} para cualquier rango
    de días (un microciclo de jugador no es lunes–domingo)."""
    from events.models import Event

    if not days:
        return {}
    lo, hi = min(days) - timedelta(days=7), max(days) + timedelta(days=8)
    tz = local_tz()
    matches: dict[date, list[str]] = {}
    for at, title in (Event.objects.filter(
            event_type=Event.TYPE_MATCH, category=category,
            starts_at__gte=datetime.combine(lo, time.min, tz), starts_at__lt=datetime.combine(hi, time.min, tz))
            .values_list("starts_at", "title")):
        matches.setdefault(local_date(at), []).append(title)
    span = set(days)
    labels = label_days([(d, d in matches) for d in days],
                        outside_matches=[d for d in matches if d not in span])
    return {d: {"md": (labels.get(d) or ("", ""))[0], "match": " · ".join(matches.get(d, [])) or None}
            for d in days}
