"""Cumplimiento de lo planificado (PLAN_PLANIFICACION_KINE.md §4).

* series: Σ reps realizadas ÷ Σ reps prescritas (reps "8-10" → se usa el mínimo;
  reps no numéricas, como "30″", cuentan por serie hecha).
* tiempo: minutos realizados ÷ prescritos.
* tarea: 0 o 100 %.
* Sin registro NO es 0 %: devuelve None.
"""
from __future__ import annotations

import re


def _reps_target(reps: str) -> int | None:
    m = re.match(r"\s*(\d+)", reps or "")
    return int(m.group(1)) if m and "″" not in reps and "'" not in reps and '"' not in reps else None


def item_progress(it) -> float | None:
    kind = it.activity.kind
    if kind == "tarea":
        return None if it.done is None else (1.0 if it.done else 0.0)
    if kind == "tiempo":
        if it.done_duration_min is None:
            return None if it.done is None else (1.0 if it.done else 0.0)
        target = float(it.duration_min or 0)
        return min(1.0, float(it.done_duration_min) / target) if target else 1.0
    # series
    if it.done_reps is None:
        return None if it.done is None else (1.0 if it.done else 0.0)
    sets = it.sets or len(it.done_reps) or 1
    per = _reps_target(it.reps)
    done = [x for x in it.done_reps if isinstance(x, (int, float))]
    if per is None:  # isométricos / tiempo por serie: cuenta series hechas
        return min(1.0, sum(1 for x in done if x > 0) / sets)
    return min(1.0, sum(done) / (sets * per)) if sets * per else 1.0


def task_progress(t) -> float | None:
    vals = [item_progress(it) for it in t.items.select_related("activity").all()]
    vals = [v for v in vals if v is not None]
    if t.status == "not_done":
        return 0.0
    return round(sum(vals) / len(vals), 3) if vals else None


# ── Cumplimiento agregado (Cumplimiento y vista del jugador) ─────────────────
# * registro: de las tareas vencidas (fecha ≤ hoy), cuántas tienen registro.
# * cumplimiento: promedio del progreso de las registradas (no realizada = 0 %).

def bucket() -> dict:
    return {"total": 0, "due": 0, "recorded": 0, "done": 0, "partial": 0, "not_done": 0, "_prog": []}


def bucket_add(b: dict, t, prog: float | None, today) -> None:
    b["total"] += 1
    if t.date <= today:
        b["due"] += 1
        if t.status != "planned":
            b["recorded"] += 1
    if t.status in ("done", "partial", "not_done"):
        b[t.status] += 1
    if prog is not None:
        b["_prog"].append(prog)


def bucket_close(b: dict) -> dict:
    prog = b.pop("_prog")
    b["compliance"] = round(sum(prog) / len(prog), 3) if prog else None
    b["record_rate"] = round(b["recorded"] / b["due"], 3) if b["due"] else None
    b["pending"] = b["due"] - b["recorded"]
    return b
