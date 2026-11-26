"""`team_boxplot`: una caja por jugador con su historia del período y su
último valor encima.

La pregunta (cuerpo médico de U. de Chile, sobre la CK): "¿el valor de hoy es
alto PARA ESTE JUGADOR?". La variación es lo que importa, no el número suelto:
600 U/L puede ser rutina para uno y una alarma para otro. La caja es lo
habitual del jugador en el período elegido (el del reporte o el propio del
gráfico) y el punto destacado es su última toma.

Por jugador, con sus valores del período:
  * mediana y cuartiles (Q1, Q3) — interpolación lineal, como numpy/Excel;
  * bigotes de Tukey: el valor más extremo dentro de 1,5 × IQR de la caja;
  * atípicos: lo que queda fuera de los bigotes;
  * último valor con su fecha.

`display_config`:
    {"sort": "name" | "last_desc" | "median_desc"}   // default "name"
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from typing import Any, Sequence
from uuid import UUID

from core.models import Category
from exams.models import ExamResult

from .models import ChartType, TeamReportWidget

CT = ChartType.TEAM_BOXPLOT.value


def quantile(sorted_vals: Sequence[float], q: float) -> float:
    """Cuantil con interpolación lineal (tipo 7 de Hyndman-Fan)."""
    n = len(sorted_vals)
    if n == 1:
        return sorted_vals[0]
    pos = (n - 1) * q
    lo = int(pos)
    hi = min(lo + 1, n - 1)
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (pos - lo)


def box_stats(values: Sequence[float]) -> dict[str, Any]:
    s = sorted(values)
    q1, med, q3 = quantile(s, 0.25), quantile(s, 0.5), quantile(s, 0.75)
    iqr = q3 - q1
    lo_fence, hi_fence = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    inside = [v for v in s if lo_fence <= v <= hi_fence]
    return {
        "n": len(s),
        "min": s[0], "max": s[-1],
        "q1": q1, "median": med, "q3": q3,
        "whisker_low": inside[0] if inside else s[0],
        "whisker_high": inside[-1] if inside else s[-1],
        "outliers": [v for v in s if v < lo_fence or v > hi_fence],
    }


def resolve_team_boxplot(
    widget: TeamReportWidget,
    category: Category,
    *,
    position_id: UUID | None = None,
    player_ids: Sequence[UUID] | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    event_id: UUID | None = None,
    event_ids: Sequence[UUID] | None = None,
) -> dict[str, Any]:
    from .team_aggregation import _apply_date_window, _empty, _field_meta, _roster_query, _safe_float

    source = widget.data_sources.select_related("template").first()
    if source is None or not (source.field_keys or []):
        return _empty(widget, CT, error=(
            "Configura una Data Source en este widget: la plantilla y el campo numérico."))
    template = source.template
    field_key = source.field_keys[0]
    meta = _field_meta(template, field_key)
    field = {"key": field_key, "label": meta["label"], "unit": meta["unit"]}

    players = list(_roster_query(category, position_id, player_ids))
    names = {p.id: f"{p.first_name} {p.last_name}".strip() for p in players}
    if not names:
        return _empty(widget, CT) | {"field": field, "players": []}

    rows = (_apply_date_window(
        ExamResult.objects.filter(template__family_id=template.family_id, player_id__in=list(names)),
        date_from, date_to, event_id, event_ids=event_ids,
    ).order_by("recorded_at").values_list("player_id", "recorded_at", "result_data"))

    series: dict = defaultdict(list)
    for pid, at, data in rows:
        v = _safe_float((data or {}).get(field_key))
        if v is not None:
            series[pid].append((at, v))

    out = []
    for pid, pts in series.items():
        stats = box_stats([v for _, v in pts])
        last_at, last_v = pts[-1]
        out.append({
            "player_id": str(pid), "name": names[pid], **stats,
            "last": {"value": last_v, "recorded_at": last_at.isoformat()},
        })

    sort = (widget.display_config or {}).get("sort") or "name"
    if sort == "last_desc":
        out.sort(key=lambda r: -r["last"]["value"])
    elif sort == "median_desc":
        out.sort(key=lambda r: -r["median"])
    else:
        out.sort(key=lambda r: r["name"])

    return {
        "chart_type": CT,
        "title": widget.title,
        "field": field,
        "players": out,
        "roster_size": len(names),
        "without_data": len(names) - len(out),
        "empty": not out,
    }
